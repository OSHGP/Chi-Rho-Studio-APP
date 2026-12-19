"""Listener deadline, late cleanup and fail-silent CEF startup contracts."""
import ast
import os
from pathlib import Path
from threading import Event, Thread, current_thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_presentation_audio_routing import Facade, NS, Ingress

ROOT = Path(__file__).resolve().parents[1]
from chi_rho_studio.audio_ingress import CaptureRequest


class RequestTests(unittest.TestCase):
    def test_success_hands_off_only_its_endpoint(self):
        request = CaptureRequest("html")
        worker = Mock()
        worker.capture.return_value = (12345, "owned-token")
        request.run(worker)
        self.assertEqual(request.wait(0), (12345, "owned-token"))
        worker.capture.assert_called_once_with("html")
        worker.release_capture.assert_not_called()

    def test_cancel_before_worker_runs_does_not_create_listener(self):
        request = CaptureRequest("scene")
        worker = Mock()
        with self.assertRaisesRegex(TimeoutError, "startup timed out"):
            request.wait(0)
        request.run(worker)
        worker.capture.assert_not_called()
        worker.release_capture.assert_not_called()

    def test_inflight_timeout_releases_on_worker_thread(self):
        request = CaptureRequest("html")
        entered, unblock = Event(), Event()
        calls = []

        def capture(source):
            entered.set()
            if not unblock.wait(5):
                raise RuntimeError("Test timed out")
            return 23456, "late-token"

        def release(token):
            calls.append((token, current_thread()))

        worker = SimpleNamespace(capture=capture, release_capture=release)
        thread = Thread(target=request.run, args=(worker,))
        thread.start()
        try:
            self.assertTrue(entered.wait(2))
            with self.assertRaises(TimeoutError):
                request.wait(0)
        finally:
            unblock.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(calls, [("late-token", thread)])

    def test_worker_error_is_returned_without_a_listener(self):
        request = CaptureRequest("html")
        worker = Mock()
        worker.capture.side_effect = RuntimeError("listen failed")
        request.run(worker)
        with self.assertRaisesRegex(RuntimeError, "listen failed"):
            request.wait(0)
        worker.release_capture.assert_not_called()


class Env(dict):
    @staticmethod
    def systemEnvironment():
        return Env(CRS_AUDIO_PORT="9999", CRS_AUDIO_TOKEN="stale", PATH="existing")

    def insert(self, name, value):
        self[name] = value

    def remove(self, name):
        self.pop(name, None)


class CaptureFacadeTests(unittest.TestCase):
    def setUp(self):
        self.old = {key: NS.get(key) for key in
                    ("CaptureRequest", "QProcessEnvironment", "CAPTURE_STARTUP_TIMEOUT")}
        NS.update(CaptureRequest=CaptureRequest, QProcessEnvironment=Env,
                  CAPTURE_STARTUP_TIMEOUT=0)
        self.facade = object.__new__(Facade)
        self.facade.ingress = Ingress()
        self.facade.capture_failed = False
        self.facade.errorMessage = Mock()
        self.facade.deviceStatusChanged = Mock()
        self.session = SimpleNamespace(process=Mock(), set_audio_muted=Mock())

    def tearDown(self):
        for key, value in self.old.items():
            if value is None:
                NS.pop(key, None)
            else:
                NS[key] = value

    def test_success_preserves_authenticated_muted_policy(self):
        worker = Mock()
        worker.capture.return_value = (23456, "fresh-token")
        self.facade.ingress.job = lambda callback, done, result: callback(worker)
        self.assertTrue(self.facade.capture(self.session, "html"))
        self.assertTrue(self.session._pcm_capture)
        self.assertFalse(self.session._pcm_capture_failed)
        self.assertFalse(self.facade.capture_failed)
        self.assertEqual(self.session._pcm_endpoint_token, "fresh-token")
        self.session.set_audio_muted.assert_called_once_with(True)
        env = self.session.process.setProcessEnvironment.call_args.args[0]
        self.assertEqual(env["CRS_AUDIO_PORT"], "23456")
        self.assertEqual(env["CRS_AUDIO_TOKEN"], "fresh-token")
        self.assertEqual(env["PATH"], "existing")
        self.facade.errorMessage.emit.assert_not_called()

    def test_timeout_is_nonfatal_fail_silent_and_cancels_queued_job(self):
        self.assertFalse(self.facade.capture(self.session, "scene"))
        self.assertTrue(self.session._pcm_capture)
        self.assertTrue(self.session._pcm_capture_failed)
        self.assertTrue(self.facade.capture_failed)
        self.assertEqual(self.session._pcm_endpoint_token, "")
        self.session.set_audio_muted.assert_called_once_with(True)
        env = self.session.process.setProcessEnvironment.call_args.args[0]
        self.assertNotIn("CRS_AUDIO_PORT", env)
        self.assertNotIn("CRS_AUDIO_TOKEN", env)
        self.facade.deviceStatusChanged.emit.assert_called_once()
        self.assertIn("restart CRS", self.facade.errorMessage.emit.call_args.args[0])
        _, _, jobs = self.facade.ingress.take()
        worker = Mock()
        jobs[0][0](worker)
        worker.capture.assert_not_called()

    def test_listener_exception_does_not_escape_and_warning_survives_device_status(self):
        worker = Mock()
        worker.capture.side_effect = RuntimeError("listen failed")
        self.facade.ingress.job = lambda callback, done, result: callback(worker)
        self.assertFalse(self.facade.capture(self.session, "html"))
        self.facade.output_device_id = ""
        self.facade._receive_device_status("", "")
        self.assertTrue(self.facade.capture_failed)
        self.assertEqual(self.facade.device_status, "")
        self.assertTrue(self.session._pcm_capture_failed)

    def test_closed_ingress_is_nonfatal(self):
        self.facade.ingress.close()
        self.assertFalse(self.facade.capture(self.session, "html"))
        self.assertTrue(self.session._pcm_capture_failed)


def methods(path, class_name, names):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    return [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]


class CefFallbackTests(unittest.TestCase):
    def test_failed_capture_disables_physical_audio_at_launch_and_stays_muted(self):
        names = {"_start", "set_audio_muted"}
        ns = {}
        code = ast.Module(body=methods("chi_rho_studio/cef_custom_html.py",
                                       "CefCustomHtmlSession", names), type_ignores=[])
        exec(compile(code, "<cef startup>", "exec"), ns)
        for failed in (False, True):
            with self.subTest(failed=failed):
                session = SimpleNamespace(
                    _pcm_capture=True, _pcm_capture_failed=failed, _audio_muted=True,
                    session_name="presentation-scene-warm", process=Mock(),
                    _prepare_framebuffer=Mock(), _frame_path=Path("frame.bin"),
                    width=1280, height=720, fps=60, cache_root=Path("cache"),
                    package_only=False, helper_path=Path("/helper"),
                    frameCleared=Mock(), send_command=Mock(),
                )
                ns["QImage"] = Mock()
                ns["_start"](session, "about:blank")
                ns["set_audio_muted"](session, False)
                args = session.process.setArguments.call_args.args[0]
                self.assertEqual("--disable-audio-output" in args, failed)
                self.assertTrue(session._audio_muted)
                session.send_command.assert_not_called()

    def test_capture_failure_warning_takes_precedence_over_ready_device(self):
        ns = {}
        code = ast.Module(body=methods("chi_rho_studio/presentation_audio_routing.py",
                                       "PresentationAudioWarning", {"refresh"}), type_ignores=[])
        exec(compile(code, "<audio warning>", "exec"), ns)
        warning = SimpleNamespace(
            output=SimpleNamespace(capture_failed=True, device_status=""),
            translator=SimpleNamespace(tr=lambda key, fallback: fallback),
            setText=Mock(), show=Mock(), hide=Mock(), preview=False,
        )
        ns["refresh"](warning)
        self.assertIn("Restart Chi Rho Studio", warning.setText.call_args.args[0])
        warning.show.assert_called_once()
        warning.hide.assert_not_called()


try:
    from PySide6.QtCore import QProcess
    from PySide6.QtWidgets import QApplication
except ImportError:
    QProcess = None


@unittest.skipIf(QProcess is None, "PySide6 is unavailable")
class QtCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def worker_job(self, output, callback):
        done, result = Event(), []
        output.ingress.job(callback, done, result)
        self.assertTrue(done.wait(10), "Audio worker did not respond")
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    def test_real_worker_timeout_and_next_session_capture(self):
        from chi_rho_studio import presentation_audio as module

        output = module.PresentationAudio()
        blocked, unblock = Event(), Event()

        def hold(worker):
            blocked.set()
            if not unblock.wait(10):
                raise RuntimeError("Test worker gate timed out")

        def session():
            return SimpleNamespace(process=QProcess(), set_audio_muted=Mock())

        try:
            # Queue a gate ahead of capture so timeout is deterministic,
            # independent of machine speed or audio hardware.
            output.ingress.job(hold, Event(), [])
            self.assertTrue(blocked.wait(10))
            failed = session()
            with patch.object(module, "CAPTURE_STARTUP_TIMEOUT", 0.05):
                self.assertFalse(output.capture(failed, "html"))
            self.assertTrue(failed._pcm_capture_failed)
            self.assertTrue(output.capture_failed)
            unblock.set()
            self.assertEqual(self.worker_job(output, lambda worker: len(worker.endpoints)), 0)

            # A later independent helper can still get a normal private
            # endpoint. The first session's warning remains persistent.
            good = session()
            self.assertTrue(output.capture(good, "scene"))
            self.assertFalse(good._pcm_capture_failed)
            env = good.process.processEnvironment()
            self.assertGreater(int(env.value("CRS_AUDIO_PORT")), 0)
            self.assertEqual(len(env.value("CRS_AUDIO_TOKEN")), 32)
            self.assertEqual(self.worker_job(output, lambda worker: len(worker.endpoints)), 1)
            output.release_capture(good)
            self.assertEqual(self.worker_job(output, lambda worker: len(worker.endpoints)), 0)
            self.assertTrue(output.capture_failed)
        finally:
            unblock.set()
            output.close()
        self.assertFalse(output.thread.isRunning())


if __name__ == "__main__":
    unittest.main()
