"""Presentation shortcuts through the production controller, bridge and Qt window."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QProcess, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton

from chi_rho_studio.audio_ingress import AudioIngress
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.presentation_link import PresentationClient
from chi_rho_studio.presentation_process import PresentationWindow


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SHORTCUT = "Ctrl+Shift+F"
CUSTOM_SHORTCUT = "Ctrl+Alt+G"


class Host(QMainWindow):
    _action = MainWindow._action
    _refresh_application_action_shortcuts = MainWindow._refresh_application_action_shortcuts
    _refresh_presentation_fullscreen_button = MainWindow._refresh_presentation_fullscreen_button
    _toggle_presentation_fullscreen = MainWindow._toggle_presentation_fullscreen
    open_presentation = MainWindow.open_presentation
    _remove_presentation_window = MainWindow._remove_presentation_window

    def __init__(self, root):
        super().__init__()
        self.presentation_windows = []
        self.i18n = TranslationManager(ROOT / "locales", "en-US")
        self.keyboard_shortcuts = {"presentation_fullscreen": DEFAULT_SHORTCUT}
        self.user_assets_dir = root
        self.state = SimpleNamespace(snapshot=lambda: {"content_type": "bible"})
        self.preview_native_video = SimpleNamespace(end_frame_pixmap=lambda: None)
        self._focus_output_preview = self.setFocus
        self.cef_custom_html = SimpleNamespace(
            workspace_root=root,
            output_server=None,
            presentation_audio=SimpleNamespace(ingress=AudioIngress()),
            presentation_descriptor=dict,
            attach_external_presentation=lambda _window: None,
            detach_external_presentation=lambda _window: None,
            sync_presentation_audio_policy=lambda: None,
        )
        self.presentation_fullscreen_action = self._action(
            "Toggle Presentation fullscreen", self._toggle_presentation_fullscreen
        )
        self.presentation_fullscreen_action.setEnabled(False)
        self.addAction(self.presentation_fullscreen_action)
        self.presentation_fullscreen_button = QPushButton(self)
        self.presentation_fullscreen_button.clicked.connect(self._toggle_presentation_fullscreen)
        self._refresh_application_action_shortcuts()


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / ".cef_runtime").mkdir()
        self.host = Host(root)
        self.addCleanup(self.delete_window, self.host)
        self.addCleanup(self.host.cef_custom_html.presentation_audio.ingress.close)
        self.host.show()

    def delete_window(self, window):
        try:
            window.close()
        finally:
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def wait_until(self, predicate, description, timeout=5):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            if predicate():
                return
            QTest.qWait(10)
        self.assertTrue(predicate(), f"Timed out waiting for {description}")

    def stop_bridge(self, endpoint):
        try:
            endpoint.close()
        finally:
            if endpoint.thread.ident is not None:
                endpoint.thread.join(2)
                self.assertFalse(endpoint.thread.is_alive(), "Presentation bridge worker still running")

    def stop_controller(self, controller):
        try:
            if not controller._closed:
                self.assertTrue(controller.shutdown(), "Presentation child still running")
        finally:
            self.stop_bridge(controller.bridge)

    def open_controller(self, *, launch_process):
        # QTest can send keys to the real child widget hosted in this Qt loop.
        # The closure test also exercises the unmodified QProcess launch path.
        try:
            if launch_process:
                self.host.open_presentation()
            else:
                with patch.object(QProcess, "start"):
                    self.host.open_presentation()
        finally:
            for controller in self.host.presentation_windows:
                self.addCleanup(self.stop_controller, controller)
        self.controller, = self.host.presentation_windows

    def open_test_window(self):
        self.open_controller(launch_process=False)
        bridge = self.controller.bridge
        client = PresentationClient(bridge.port, bridge.token)
        self.addCleanup(self.stop_bridge, client)
        client.start()

        message = None

        def receive_state():
            nonlocal message
            message, _commands = client.take()
            return message is not None

        self.wait_until(receive_state, "child's initial state")
        self.window = PresentationWindow(client, message)
        self.addCleanup(self.delete_window, self.window)
        self.window.show()
        self.wait_until(lambda: bridge.read_status().get("ready"), "child readiness")
        self.wait_for_fullscreen(False)

    def wait_for_fullscreen(self, expected):
        def reported():
            status = self.controller.bridge.read_status()
            return (status.get("fullscreen") is expected
                    and self.controller.isFullScreen() == expected)

        self.wait_until(reported, f"operator receipt of fullscreen={expected}")
        self.assertEqual(self.window.isFullScreen(), expected)

    def send_key(self, window, key, modifiers=Qt.KeyboardModifier.NoModifier):
        window.activateWindow()
        self.wait_until(window.isActiveWindow, "active shortcut window")
        QTest.keyClick(window, key, modifiers)

    def set_shortcut(self, value):
        self.host.keyboard_shortcuts["presentation_fullscreen"] = value
        self.host._refresh_application_action_shortcuts()
        sequence = QKeySequence(value)
        self.wait_until(lambda: self.window.fullscreen_action.shortcut() == sequence,
                        "configured shortcut in child")
        self.assertEqual(self.host.presentation_fullscreen_action.shortcut(), sequence)
        return sequence.toString(QKeySequence.SequenceFormat.NativeText)

    def test_open_reuses_existing_window(self):
        self.open_test_window()
        self.window.showMinimized()
        self.wait_until(lambda: self.controller.bridge.read_status().get("minimized"), "minimized child")
        self.host.open_presentation()
        self.wait_until(lambda: self.controller.bridge.read_status().get("minimized") is False,
                        "restored child")
        self.assertEqual(self.host.presentation_windows, [self.controller])
        self.assertFalse(self.window.isMinimized())

    def test_toggle_from_both_windows(self):
        self.open_test_window()
        for shortcut, key, modifiers in (
            (DEFAULT_SHORTCUT, Qt.Key.Key_F, Qt.ControlModifier | Qt.ShiftModifier),
            (CUSTOM_SHORTCUT, Qt.Key.Key_G, Qt.ControlModifier | Qt.AltModifier),
        ):
            self.set_shortcut(shortcut)
            for window in (self.host, self.window):
                with self.subTest(shortcut=shortcut, window=type(window).__name__):
                    self.send_key(window, key, modifiers)
                    self.wait_for_fullscreen(True)
                    self.send_key(window, key, modifiers)
                    self.wait_for_fullscreen(False)

    def test_escape_does_not_exit_or_close(self):
        self.open_test_window()
        self.window.showFullScreen()
        self.wait_for_fullscreen(True)
        for key in (Qt.Key.Key_Escape, Qt.Key.Key_F11):
            with self.subTest(key=key):
                self.send_key(self.window, key)
                QTest.qWait(40)
                self.assertTrue(self.window.isVisible())
                self.assertTrue(self.window.isFullScreen())
                self.assertIs(self.controller.bridge.read_status()["fullscreen"], True)

    def test_removal_disables_action(self):
        self.open_controller(launch_process=True)
        controller = self.controller
        self.wait_until(lambda: controller.bridge.read_status().get("ready"), "subprocess readiness")
        self.assertGreater(controller.process.processId(), 0)
        self.assertTrue(self.host.presentation_fullscreen_action.isEnabled())
        self.assertTrue(self.host.presentation_fullscreen_button.isEnabled())
        controller.bridge.command("close")
        self.wait_until(lambda: not self.host.presentation_windows, "Presentation closure")
        self.assertFalse(self.host.presentation_fullscreen_action.isEnabled())
        self.assertFalse(self.host.presentation_fullscreen_button.isEnabled())

    def test_restores_maximized_state(self):
        self.open_test_window()
        self.window.showMaximized()
        self.window.toggle_fullscreen()
        self.wait_for_fullscreen(True)
        self.window.toggle_fullscreen()
        self.wait_for_fullscreen(False)
        self.assertTrue(self.window.isMaximized())

    def test_maximized_state_retained_during_fullscreen_cycles(self):
        self.open_test_window()
        self.window.showMaximized()
        for _ in range(3):
            self.window.toggle_fullscreen()
            self.wait_for_fullscreen(True)
            self.assertTrue(self.window.windowState() & Qt.WindowState.WindowMaximized)
            self.window.toggle_fullscreen()
            self.wait_for_fullscreen(False)
            self.assertTrue(self.window.isMaximized())

    def test_restores_normal_state(self):
        self.open_test_window()
        self.window.showNormal()
        geometry = self.window.normalGeometry()
        self.window.toggle_fullscreen()
        self.wait_for_fullscreen(True)
        self.window.toggle_fullscreen()
        self.wait_for_fullscreen(False)
        self.assertFalse(self.window.isMaximized())
        self.assertEqual(self.window.normalGeometry(), geometry)

    def test_button_state_and_custom_shortcut(self):
        self.open_test_window()
        button = self.host.presentation_fullscreen_button
        self.assertTrue(button.isEnabled())
        self.assertEqual(button.accessibleName(), "Enter Fullscreen")
        first_icon = button.icon().cacheKey()
        button.click()
        self.wait_for_fullscreen(True)
        self.assertEqual(button.accessibleName(), "Exit Fullscreen")
        self.assertNotEqual(first_icon, button.icon().cacheKey())
        shortcut = self.set_shortcut(CUSTOM_SHORTCUT)
        self.assertEqual(button.statusTip(), f"Exit Fullscreen ({shortcut})")
        self.window.close()
        self.wait_until(lambda: not self.host.presentation_windows, "in-process Presentation closure")
        self.assertFalse(button.isEnabled())

    def test_production_bindings_and_locales(self):
        self.open_test_window()
        button = self.host.presentation_fullscreen_button
        for locale in ("en-US", "ru-RU"):
            with self.subTest(locale=locale):
                data = json.loads((ROOT / "locales" / f"{locale}.json").read_text(encoding="utf-8"))
                self.assertTrue(data["settings"]["shortcuts"]["presentation_fullscreen"])
                self.assertNotIn("F11", data["preview"]["open_tooltip"])
                self.host.i18n.set_locale(locale)
                shortcut = self.set_shortcut(CUSTOM_SHORTCUT)
                for fullscreen, key in ((True, "exit_fullscreen"), (False, "enter_fullscreen")):
                    button.click()
                    self.wait_for_fullscreen(fullscreen)
                    label = data["presentation"][key]
                    self.assertEqual(button.accessibleName(), label)
                    self.assertEqual(button.statusTip(), f"{label} ({shortcut})")
                    self.assertEqual(button.toolTip(), "")


if __name__ == "__main__":
    unittest.main()
