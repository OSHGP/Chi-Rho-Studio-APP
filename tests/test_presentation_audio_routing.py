"""Device policy/lifecycle checks; Qt UI checks run when PySide6 is available."""
import ast
from collections import deque
import importlib.util
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest
import tempfile
import os

ROOT = Path(__file__).resolve().parents[1]

def module(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

Ingress = module('chi_rho_studio/audio_ingress.py', 'routing_ingress').AudioIngress

class Device:
    def __init__(self, key, supported=True):
        self.key, self.supported = key, supported
    def id(self): return self.key
    def isNull(self): return not self.key
    def isFormatSupported(self, fmt): return self.supported

class Devices:
    outputs = []
    default = Device(b'')
    @classmethod
    def audioOutputs(cls): return cls.outputs
    @classmethod
    def defaultAudioOutput(cls): return cls.default

class Sink:
    made = []
    fail = False
    def __init__(self, device, fmt, parent):
        self.device = device
        self.deleted = False
        self.io = Mock()
        self.io.write.side_effect = len
        self.made.append(self)
    def setBufferSize(self, size): pass
    def setVolume(self, gain): self.gain = gain
    def start(self): return None if self.fail else self.io
    def reset(self): pass
    def deleteLater(self): self.deleted = True
    def bytesFree(self): return 4096

NS = dict(deque=deque, Event=Event, Path=Path,
    Slot=lambda *args: lambda f: f, QMediaDevices=Devices,
    QAudioSink=Sink, QAudioFormat=lambda: SimpleNamespace(
        setSampleRate=lambda _: None, setChannelCount=lambda _: None,
        setSampleFormat=lambda _: None), ProtocolError=ValueError,
    time=SimpleNamespace(monotonic=lambda: 100.), QThread=Mock())
# QAudioFormat is a type in Qt; retain the enum on this test factory as well.
NS['QAudioFormat'].SampleFormat = SimpleNamespace(Float=1)
TREE = ast.parse((ROOT/'chi_rho_studio/presentation_audio.py').read_text())
for cls in ['_AudioWorker', 'PresentationAudio']:
    node = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == cls)
    funcs = [n for n in node.body if isinstance(n, ast.FunctionDef)]
    exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
        name=cls, bases=[], keywords=[], body=funcs, decorator_list=[])], type_ignores=[])),
        'presentation_audio.py', 'exec'), NS)
Worker = NS['_AudioWorker']
Facade = NS['PresentationAudio']

class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.front, self.back = Device(b'front\x00'), Device(b'back')
        Devices.outputs = [self.front, self.back]
        Devices.default = self.back
        Sink.made, Sink.fail = [], False
        self.ingress = Ingress()
        self.ingress.select('video', 'item')
        self.worker = Worker(self.ingress)
        self.worker.deviceStatusChanged = Mock()
        self.worker.errorMessage = Mock()
        self.worker.epoch = self.ingress.config()[0]
        self.worker.source = 'video'

    def test_specific_device_ignores_default_change(self):
        self.worker.set_device(self.front.id().hex())
        self.assertTrue(self.worker.start())
        sink = self.worker.sink
        Devices.default = self.front
        self.worker.device_changed()
        self.assertIs(self.worker.sink, sink)
        self.assertIs(sink.device, self.front)

    def test_system_default_follows_device_change(self):
        self.assertTrue(self.worker.start())
        old = self.worker.sink
        Devices.default = self.front
        self.worker.device_changed()
        self.assertTrue(old.deleted)
        self.assertTrue(self.worker.start())
        self.assertIs(self.worker.sink.device, self.front)

    def test_missing_device_stays_silent_without_fallback(self):
        self.worker.set_device(b'missing'.hex())
        for _ in range(20): self.worker.submit('video', bytes(80))
        self.assertEqual(Sink.made, [])
        self.assertFalse(self.worker.active)
        self.assertEqual(self.worker.deviceStatusChanged.emit.call_count, 1)
        self.assertEqual(self.worker._device_status[1], 'missing')

    def test_removal_clears_old_audio_return_accepts_only_new_audio(self):
        self.worker.set_device(self.front.id().hex())
        self.worker.start()
        old = self.worker.sink
        self.worker.queue.append(b'oldaudio')
        self.worker.queued_bytes = 8
        Devices.outputs = [self.back]
        self.worker.device_changed()
        self.assertTrue(old.deleted)
        self.assertFalse(self.worker.queue)
        self.assertIsNone(self.worker.output)
        self.assertFalse(self.worker.start())
        Devices.outputs = [self.front, self.back]
        self.worker.device_changed()
        self.worker.submit('video', bytes(80))
        self.assertIs(self.worker.sink.device, self.front)
        self.worker.sink.io.write.assert_called_once_with(bytes(80))

    def test_switch_drops_buffer_and_keeps_live_gain(self):
        self.worker.set_gain(0.1)
        self.worker.start()
        self.worker.queue.append(b'oldaudio')
        self.worker.queued_bytes = 8
        self.worker.set_device(self.front.id().hex())
        self.assertFalse(self.worker.queue)
        self.assertTrue(self.worker.start())
        self.assertEqual(self.worker.sink.gain, 0.1)

    def test_unsupported_device_stays_silent(self):
        self.front.supported = False
        self.worker.set_device(self.front.id().hex())
        self.assertFalse(self.worker.start())
        self.assertEqual(self.worker._device_status[1], 'unsupported')
        self.assertEqual(Sink.made, [])

    def test_failed_open_is_bounded_and_apply_can_retry(self):
        Sink.fail = True
        self.worker.set_device(self.front.id().hex())
        for _ in range(20): self.assertFalse(self.worker.start())
        self.assertEqual(len(Sink.made), 1)
        self.assertEqual(self.worker._device_status[1], 'failed')
        Sink.fail = False
        self.worker.set_device(self.front.id().hex())
        self.assertTrue(self.worker.start())
        self.assertEqual(self.worker._device_status[1], '')

    def test_same_device_apply_sends_status_again(self):
        self.worker.set_device(self.front.id().hex())
        self.worker.deviceStatusChanged.reset_mock()
        self.worker.set_device(self.front.id().hex())
        self.worker.deviceStatusChanged.emit.assert_called_once_with(self.front.id().hex(), '')

    def test_no_default_device_stays_silent(self):
        Devices.default = Device(b'')
        self.assertFalse(self.worker.start())
        self.assertEqual(self.worker._device_status[1], 'missing')

    def test_facade_applies_on_worker_and_invalidates_old_epoch(self):
        facade = object.__new__(Facade)
        facade.ingress = self.ingress
        facade._device_settings = None
        facade.outputDeviceChanged = Mock()
        facade.deviceStatusChanged = Mock()
        old_epoch = self.worker.epoch
        self.ingress.submit('video', bytes(80))
        facade.set_output_device(self.front.id().hex(), 'Front')
        self.assertFalse(self.ingress.current(old_epoch))
        self.assertFalse(Sink.made)
        config, chunks, jobs = self.ingress.take()
        self.assertFalse(chunks)
        callback, done, result = jobs[0]
        callback(self.worker)
        self.assertEqual(self.worker.device_id, self.front.id().hex())
        facade._receive_device_status('stale-id', 'missing')
        self.assertEqual(facade.device_status, 'pending')
        facade._receive_device_status(self.front.id().hex(), '')
        self.assertEqual(facade.device_status, '')

try:
    from PySide6.QtCore import QObject, QSettings, Signal
    from PySide6.QtWidgets import QApplication
except ImportError:
    QSettings = None

@unittest.skipIf(QSettings is None, 'PySide6 is unavailable')
class QtRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])
        cls.ui = module('chi_rho_studio/presentation_audio_routing.py', 'routing_ui')

    def test_preference_reloads_without_service_settings(self):
        NS['QSettings'] = QSettings
        with tempfile.TemporaryDirectory() as directory:
            def facade():
                f = object.__new__(Facade)
                f.ingress = Ingress()
                f.outputDeviceChanged = Mock()
                f.deviceStatusChanged = Mock()
                return f
            f = facade()
            f.configure_output_device(directory)
            f.set_output_device(b'front'.hex(), 'Front')
            reopened = facade()
            reopened.configure_output_device(directory)
            self.assertEqual(reopened.output_device_id, b'front'.hex())
            self.assertEqual(reopened.output_device_name, 'Front')

    def test_preview_and_presentation_preferences_remain_independent(self):
        NS['QSettings'] = QSettings
        with tempfile.TemporaryDirectory() as directory:
            def facade(filename):
                f = object.__new__(Facade)
                f.ingress = Ingress()
                f.outputDeviceChanged = Mock()
                f.deviceStatusChanged = Mock()
                f.configure_output_device(directory, filename=filename)
                return f
            preview_settings = QSettings(str(Path(directory) / 'preview_audio.ini'), QSettings.Format.IniFormat)
            preview_settings.setValue('media_preview/volume', 10)
            preview_settings.sync()
            live = facade('presentation_audio.ini')
            preview = facade('preview_audio.ini')
            live.set_output_device(b'back'.hex(), 'Back')
            preview.set_output_device(b'front'.hex(), 'Front')
            self.assertEqual(facade('presentation_audio.ini').output_device_id, b'back'.hex())
            self.assertEqual(facade('preview_audio.ini').output_device_id, b'front'.hex())
            self.assertEqual(int(preview_settings.value('media_preview/volume')), 10)

    def test_unavailable_selection_and_persistent_warning(self):
        class Output(QObject):
            outputDeviceChanged = Signal()
            deviceStatusChanged = Signal()
            output_device_id = b'gone'.hex()
            output_device_name = 'Church mixer'
            device_status = 'missing'
            def set_output_device(self, key, name):
                self.output_device_id, self.output_device_name = key, name
        class Translator:
            def tr(self, key, fallback, **kwargs): return fallback.format(**kwargs)
        output = Output()
        with patch.object(self.ui.QMediaDevices, 'audioOutputs', return_value=[]):
            widget = self.ui.PresentationAudioDeviceControls(output, Translator())
            self.assertEqual(widget.combo.currentData(), b'gone'.hex())
            warning = widget.findChild(self.ui.PresentationAudioWarning)
            self.assertIn('Church mixer', warning.text())
            self.assertFalse(warning.isHidden())
            output.device_status = ''
            output.deviceStatusChanged.emit()
            self.assertTrue(warning.isHidden())
            widget.close()

if __name__ == '__main__': unittest.main()
