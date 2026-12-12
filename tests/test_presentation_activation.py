"""Window state, explicit activation permissions and process-command guards."""
import ast
import os
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QWindowStateChangeEvent
    from PySide6.QtWidgets import QApplication, QMainWindow
    from chi_rho_studio import presentation_activation as activation
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(HAVE_QT, "PySide6 is required")
class ActivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        tree = ast.parse((ROOT / "chi_rho_studio/presentation_process.py").read_text())
        window = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                      and n.name == "PresentationWindow")
        scope = dict(QMainWindow=QMainWindow, QEvent=QEvent, Qt=Qt)
        cls.state_change = next(n for n in window.body if isinstance(n, ast.FunctionDef)
                                and n.name == "changeEvent")
        # Execute the real event handler on a lightweight real Qt window.
        body = ast.ClassDef(name="PresentationWindow", bases=[ast.Name(id="QMainWindow", ctx=ast.Load())],
            keywords=[], decorator_list=[], body=[cls.state_change])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[body], type_ignores=[])),
                     "presentation_process.py", "exec"), scope)
        cls.Window = scope["PresentationWindow"]

    def window(self):
        window = self.Window()
        window.client = SimpleNamespace(set_status=Mock())
        window._restore_state = Qt.WindowState.WindowNoState
        window.resize(640, 360)
        window.show()
        self.app.processEvents()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        return window

    def test_restore_preserves_normal_maximized_and_fullscreen(self):
        for state in (Qt.WindowState.WindowNoState, Qt.WindowState.WindowMaximized,
                      Qt.WindowState.WindowFullScreen):
            with self.subTest(state=state):
                window = self.window()
                window.setWindowState(state)
                self.app.processEvents()
                geometry = window.normalGeometry()
                window.showMinimized()
                self.app.processEvents()
                self.assertTrue(window.isMinimized())
                activation.restore_and_activate(window)
                self.app.processEvents()
                self.assertFalse(window.isMinimized())
                self.assertEqual(window.windowState() & ~Qt.WindowState.WindowActive, state)
                self.assertEqual(window.normalGeometry(), geometry)

    def test_minimized_state_omitting_fullscreen_remembers_previous_state(self):
        window = self.window()
        window.setWindowState(Qt.WindowState.WindowMinimized)
        # Model a compositor reporting minimization without its fullscreen bit.
        window.changeEvent(QWindowStateChangeEvent(Qt.WindowState.WindowFullScreen))
        self.assertEqual(window._restore_state, Qt.WindowState.WindowFullScreen)
        activation.restore_and_activate(window)
        self.assertTrue(window.isFullScreen())

    def test_visible_fullscreen_is_not_normalized(self):
        window = self.window()
        window.showFullScreen()
        activation.restore_and_activate(window)
        self.assertTrue(window.isFullScreen())

    def test_windows_grants_child_permission_before_sending(self):
        events = []
        api = SimpleNamespace(AllowSetForegroundWindow=lambda pid: events.append(("grant", pid)))
        adapter = activation.PresentationActivation()
        self.addCleanup(adapter.close)
        with patch.object(activation.sys, "platform", "win32"), \
                patch.object(activation, "_windows_api", return_value=api):
            adapter.request(1234, lambda token: events.append(("send", token)))
        self.assertEqual(events, [("grant", 1234), ("send", "")])

    def test_windows_child_requests_foreground_for_existing_handle(self):
        window = self.window()
        api = SimpleNamespace(SetForegroundWindow=Mock())
        with patch.object(activation.sys, "platform", "win32"), \
                patch.object(activation, "_windows_api", return_value=api):
            activation.restore_and_activate(window)
        api.SetForegroundWindow.assert_called_once_with(int(window.winId()))

    def test_wayland_token_exists_only_during_native_activation(self):
        handle = SimpleNamespace(requestActivate=Mock(side_effect=lambda:
            self.assertEqual(os.environ.get("XDG_ACTIVATION_TOKEN"), "fresh-token")))
        window = SimpleNamespace(isMinimized=lambda: False, raise_=Mock(), windowHandle=lambda: handle)
        for prior in (None, "previous-token"):
            with self.subTest(prior=prior), patch.dict(os.environ, {}, clear=False), \
                    patch.object(activation.QGuiApplication, "platformName", return_value="wayland"):
                if prior is None:
                    os.environ.pop("XDG_ACTIVATION_TOKEN", None)
                else:
                    os.environ["XDG_ACTIVATION_TOKEN"] = prior
                activation.restore_and_activate(window, "fresh-token")
                self.assertEqual(os.environ.get("XDG_ACTIVATION_TOKEN"), prior)

    def test_controller_delegates_and_ignores_late_token_after_close(self):
        tree = ast.parse((ROOT / "chi_rho_studio/presentation_controller.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        methods = [n for n in node.body if isinstance(n, ast.FunctionDef)
                   and n.name in {"activate", "_send_activation"}]
        scope = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])),
                     "presentation_controller.py", "exec"), scope)
        send = Mock()
        h = SimpleNamespace(_closing=False, _closed=False, activation=SimpleNamespace(request=Mock()),
            process=SimpleNamespace(processId=lambda: 123), bridge=SimpleNamespace(command=send))
        h._send_activation = lambda token: scope["_send_activation"](h, token)
        scope["activate"](h)
        h.activation.request.assert_called_once_with(123, h._send_activation)
        h._send_activation("token")
        send.assert_called_once_with("activate", token="token")
        h._closing = True
        h._send_activation("late")
        scope["activate"](h)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(h.activation.request.call_count, 1)

    def test_activation_token_crosses_existing_process_link_once(self):
        from chi_rho_studio.audio_ingress import AudioIngress
        from chi_rho_studio.presentation_link import PresentationBridge, PresentationClient
        bridge = PresentationBridge(SimpleNamespace(snapshot=lambda: {}), AudioIngress())
        client = PresentationClient(bridge.port, bridge.token)
        try:
            bridge.start()
            client.start()
            self.assertTrue(bridge.connected.wait(2))
            serial = bridge.command("activate", token="one-use-token")
            commands = []
            deadline = time.monotonic() + 2
            while not commands and time.monotonic() < deadline:
                _, commands = client.take()
                time.sleep(0.01)
            self.assertEqual(commands, [dict(action="activate", token="one-use-token", serial=serial)])
            self.assertEqual(client.take()[1], [])
        finally:
            client.close()
            bridge.close()
            client.thread.join(2)
            bridge.thread.join(2)


if __name__ == "__main__":
    unittest.main()
