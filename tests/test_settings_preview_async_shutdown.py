"""Run production lifecycle methods with deterministic process/timer doubles.

Real QObject ownership, signals and CEF playback still need local validation.
"""
import ast
from pathlib import Path
import types
import unittest
import sys
import tempfile
import shutil

try:
    from PySide6 import QtCore
except ImportError:
    QtCore = None

ROOT = Path(__file__).resolve().parents[1]


class Signal:
    def __init__(self):
        self.slots = []
        self.calls = 0

    def connect(self, callback):
        self.slots.append(callback)

    def disconnect(self, callback):
        self.slots.remove(callback)

    def emit(self, *args):
        self.calls += 1
        for callback in list(self.slots):
            callback(*args)


class Timer:
    def __init__(self, parent=None):
        self.timeout = Signal()
        self.active = False
        self.interval = None

    def setSingleShot(self, value):
        pass

    def start(self, interval):
        self.interval = interval
        self.active = True

    def stop(self):
        self.active = False

    def fire(self):
        if self.active:
            self.active = False
            self.timeout.emit()


class Process:
    class ProcessState:
        NotRunning, Starting, Running = range(3)

    def __init__(self, state):
        self.current = state
        self.stateChanged = Signal()
        self.errorOccurred = Signal()
        self.actions = []
        self.wait_allowed = False

    def state(self):
        return self.current

    def end(self):
        self.current = self.ProcessState.NotRunning
        self.stateChanged.emit(self.current)

    def write(self, command):
        self.actions.append(command.decode().strip())

    def terminate(self):
        self.actions.append('terminate')

    def kill(self):
        self.actions.append('kill')

    def waitForFinished(self, timeout):
        if not self.wait_allowed:
            raise AssertionError('GUI close path attempted a blocking wait')
        self.actions.append(('wait', timeout))
        self.end()
        return True


def load_methods(class_name, names, globals_, filename='cef_custom_html.py'):
    tree = ast.parse((ROOT / 'chi_rho_studio' / filename).read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(methods) == len(names)
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), *methods], type_ignores=[])
    scope = dict(globals_)
    exec(compile(ast.fix_missing_locations(module), filename, 'exec'), scope)
    return {name: scope[name] for name in names}


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.cleanup = []
        names = ['shutdown_async', '_async_shutdown_state_changed', '_terminate_async_shutdown',
                 '_kill_async_shutdown', '_finish_async_shutdown', 'shutdown', 'send_command', 'set_audio_muted']
        methods = load_methods('CefCustomHtmlSession', names, {
            'QProcess': Process, 'QTimer': Timer, 'QImage': object,
            'shutil': types.SimpleNamespace(rmtree=lambda path: self.cleanup.append(path)),
        })
        self.Session = type('Session', (), methods)

    def session(self, state=Process.ProcessState.Running):
        s = self.Session()
        s.process = Process(state)
        s._shutdown_started = False
        s._async_shutdown_pending = False
        s._async_shutdown_timers = ()
        s._audio_muted = False
        s._pcm_capture = False
        s._pending_url = 'must-not-restart'
        s.poll_timer = Timer()
        s.poll_timer.start(8)
        s._reader = types.SimpleNamespace(close=lambda: self.cleanup.append('reader'))
        s.runtime_root = 'owned-runtime'
        s.shutdownFinished = Signal()
        return s

    def test_close_nonblocking_cleanup_only_after_exit(self):
        s = self.session()
        s.shutdown_async()
        self.assertEqual(s.process.actions, ['mute 1', 'hide', 'close'])
        self.assertFalse(s.poll_timer.active)
        self.assertEqual(s._pending_url, '')
        self.assertEqual(self.cleanup, [])
        s.process.end()
        self.assertEqual(self.cleanup, [])
        s._async_shutdown_timers[0].fire()
        self.assertEqual(self.cleanup, ['reader', 'owned-runtime'])
        self.assertEqual(s.shutdownFinished.calls, 1)
        self.assertFalse(any(t.active for t in s._async_shutdown_timers))

    def test_escalation_retains_session_until_actual_exit(self):
        s = self.session()
        s.shutdown_async()
        finish, terminate, kill = s._async_shutdown_timers
        self.assertEqual((terminate.interval, kill.interval), (1200, 2000))
        terminate.fire()
        kill.fire()
        self.assertEqual(s.process.actions[-2:], ['terminate', 'kill'])
        self.assertTrue(s._async_shutdown_pending)
        self.assertEqual(self.cleanup, [])
        self.assertEqual(s.shutdownFinished.calls, 0)
        s.process.end()
        finish.fire()
        self.assertEqual(s.shutdownFinished.calls, 1)

    def test_failed_start_and_already_stopped_cleanup(self):
        for initial in (Process.ProcessState.NotRunning, Process.ProcessState.Starting):
            with self.subTest(initial=initial):
                s = self.session(initial)
                s.shutdown_async()
                if initial == Process.ProcessState.Starting:
                    s.process.end()
                    s.process.errorOccurred.emit('FailedToStart')
                s._async_shutdown_timers[0].fire()
                self.assertEqual(s.shutdownFinished.calls, 1)

    def test_repeated_close_and_late_callbacks_are_harmless(self):
        s = self.session()
        s.shutdown_async()
        timers = s._async_shutdown_timers
        s.shutdown_async()
        self.assertIs(s._async_shutdown_timers, timers)
        s.process.end()
        timers[0].fire()
        s.shutdown()
        s.shutdown_async()
        s._terminate_async_shutdown()
        s._kill_async_shutdown()
        self.assertEqual(s.shutdownFinished.calls, 1)
        self.assertNotIn('kill', s.process.actions)

    def test_application_exit_drains_pending_session(self):
        s = self.session()
        s.shutdown_async()
        s.process.wait_allowed = True
        s.shutdown()
        self.assertIn(('wait', 1200), s.process.actions)
        self.assertFalse(any(t.active for t in s._async_shutdown_timers))
        self.assertEqual(s.shutdownFinished.calls, 1)
        self.assertEqual(self.cleanup, ['reader', 'owned-runtime'])

    def test_manager_retains_old_session_independently_of_new_host(self):
        methods = load_methods('CefCustomHtmlManager', [
            'unregister_settings_preview_host', '_settings_preview_session_finished'], {})
        manager = type('Manager', (), methods)()
        manager._settings_previews_shutting_down = False
        manager._settings_preview_hosts = []
        manager._retiring_settings_sessions = []
        for index in range(2):
            s = self.session()
            s.deleted = False
            s.deleteLater = lambda s=s: setattr(s, 'deleted', True)
            host = types.SimpleNamespace(detach_session=lambda owner, s=s: s)
            manager._settings_preview_hosts.append(host)
            manager.unregister_settings_preview_host(host)
            manager.unregister_settings_preview_host(host)
        old, new = manager._retiring_settings_sessions
        manager.sender = lambda: old
        old.process.end()
        old._async_shutdown_timers[0].fire()
        self.assertEqual(manager._retiring_settings_sessions, [new])
        self.assertTrue(old.deleted)
        self.assertFalse(new.deleted)

    def test_closed_panel_cannot_execute_queued_preview_start(self):
        methods = load_methods('AppearancePreviewPanel', ['shutdown', '_ensure_preview'], {}, 'main_window.py')
        panel = type('Panel', (), methods)()
        panel._preview_url = 'preview'
        panel._preview_timer = Timer()
        panel._size_warning_timer = Timer()
        panel._typography_timer = Timer()
        panel._duration_timer = Timer()
        panel.durationFeedback = Signal()
        panel.typographyFeedback = Signal()
        panel.size_warning_label = types.SimpleNamespace(hide=lambda: None)
        panel.preview = None
        panel._preview_token = ''
        # No server/manager: attempting to recreate a helper would fail this test.
        panel.shutdown()
        panel._ensure_preview()
        self.assertEqual(panel._preview_url, '')
        self.assertIsNone(panel.preview)

    def test_detach_removes_widget_callbacks_and_reparents_session(self):
        method = load_methods('CefSettingsPreviewHost', ['detach_session', '_release_audio', 'set_audio_muted'], {})
        host = type('Host', (), method)()
        s = self.session()
        s.frameReady, s.frameCleared = Signal(), Signal()
        s.firstFrameReady, s.logMessage = Signal(), Signal()
        host.session = s
        host._audio_output = None
        host._audio_released = False
        host.firstFrameReady = Signal()
        host._set_frame = lambda image: None
        host.surface = types.SimpleNamespace(clear_image=lambda: None)
        host._load_preview_after_mute = lambda message: None
        host.hidden = False
        host.hide = lambda: setattr(host, 'hidden', True)
        s.setParent = lambda parent: setattr(s, 'owner', parent)
        for signal, slot in [(s.frameReady, host._set_frame),
                             (s.frameCleared, host.surface.clear_image),
                             (s.firstFrameReady, host.firstFrameReady.emit),
                             (s.logMessage, host._load_preview_after_mute)]:
            signal.connect(slot)
        owner = object()
        self.assertIs(host.detach_session(owner), s)
        self.assertIs(s.owner, owner)
        self.assertTrue(host.hidden)
        self.assertFalse(host._waiting_for_ready)
        self.assertTrue(s._audio_muted)
        self.assertFalse(any(signal.slots for signal in [
            s.frameReady, s.frameCleared, s.firstFrameReady, s.logMessage]))


@unittest.skipIf(QtCore is None, 'PySide6 is unavailable; run in the CRS venv')
class QtProcessTests(unittest.TestCase):
    def test_real_process_exit_keeps_event_loop_responsive(self):
        app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
        names = ['shutdown_async', '_async_shutdown_state_changed', '_terminate_async_shutdown',
                 '_kill_async_shutdown', '_finish_async_shutdown', 'shutdown', 'send_command', 'set_audio_muted']
        methods = load_methods('CefCustomHtmlSession', names, {
            'QProcess': QtCore.QProcess, 'QTimer': QtCore.QTimer,
            'QImage': object, 'shutil': shutil,
        })
        class Session(QtCore.QObject):
            shutdownFinished = QtCore.Signal()
        for name, method in methods.items():
            setattr(Session, name, method)
        with tempfile.TemporaryDirectory() as directory:
            owner = QtCore.QObject()
            s = Session(owner)
            s.process = QtCore.QProcess(s)
            s._shutdown_started = False
            s._async_shutdown_pending = False
            s._async_shutdown_timers = ()
            s._audio_muted = False
            s._pcm_capture = False
            s._pending_url = ''
            s.poll_timer = QtCore.QTimer(s)
            s._reader = types.SimpleNamespace(close=lambda: None)
            s.runtime_root = Path(directory) / 'runtime'
            s.runtime_root.mkdir()
            loop = QtCore.QEventLoop()
            done, beats = [], []
            s.shutdownFinished.connect(lambda: (done.append(True), loop.quit()))
            heartbeat = QtCore.QTimer(owner)
            heartbeat.setInterval(10)
            heartbeat.timeout.connect(lambda: beats.append(True))
            deadline = QtCore.QTimer(owner)
            deadline.setSingleShot(True)
            deadline.timeout.connect(loop.quit)
            # Stand-in helper accepts close but takes 200 ms to finish.
            code = "import sys,time\nfor line in sys.stdin:\n if line.strip() == 'close':\n  time.sleep(.2)\n  break\n"
            s.process.start(sys.executable, ['-u', '-c', code])
            try:
                self.assertTrue(s.process.waitForStarted(3000))
                heartbeat.start()
                deadline.start(5000)
                s.shutdown_async()
                self.assertTrue(s._async_shutdown_pending)
                self.assertTrue(s.runtime_root.exists())
                loop.exec()
                self.assertEqual(done, [True])
                self.assertGreaterEqual(len(beats), 3)
                self.assertFalse(s.runtime_root.exists())
                self.assertEqual(s.process.state(), QtCore.QProcess.ProcessState.NotRunning)
            finally:
                heartbeat.stop()
                deadline.stop()
                s.shutdown()
                owner.deleteLater()
                app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


if __name__ == '__main__':
    unittest.main()
