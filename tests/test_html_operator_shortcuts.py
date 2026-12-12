"""Keyboard events in the actual modeless Controls window share CRS bindings."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from types import SimpleNamespace
import unittest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from chi_rho_studio.main_window import MainWindow, DEFAULT_KEYBOARD_SHORTCUTS
from chi_rho_studio.html_operator_controls import HtmlOperatorWindow
from chi_rho_studio.i18n import TranslationManager

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class Controller(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.identity = ("map", 1)
        self.document = 10
        self.menu = {
            "revision": "v1",
            "title": "Map",
            "items": [{"id": "harbor", "label": "Harbor", "enabled": True}],
            "current": "harbor",
        }
        self.status, self.busy, self.activations = "ready", False, []

    def tick(self):
        pass

    def activate(self, *args):
        self.activations.append(args)


class Host(MainWindow):
    def __init__(self):
        # Exercise the real shortcut installation/dispatch without starting CEF,
        # an output server or a user's workspace.
        QMainWindow.__init__(self)
        self.events = []
        self.keyboard_shortcuts = dict(DEFAULT_KEYBOARD_SHORTCUTS)
        self._operator_shortcuts = []
        self._html_operator_window = None
        self.i18n = TranslationManager(ROOT / "locales", "en-US")
        self._html_operator_controller = Controller()
        self.state = SimpleNamespace(snapshot=lambda: {"content_type": "hymn"})
        self.preview_stack = QWidget()
        self.preview_stack.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout = QVBoxLayout(self.preview_stack)
        self.reference_search = QLineEdit()
        self.queue_list = QListWidget()
        self.queue_list.addItems(["First", "Second"])
        self.selection_tabs = QTabWidget()
        self.selection_tabs.addTab(QWidget(), "Bible")
        self.selection_tabs.addTab(QWidget(), "Hymns")
        for widget in (self.selection_tabs, self.reference_search, self.queue_list):
            layout.addWidget(widget)
        self.setCentralWidget(self.preview_stack)
        self.output_navigation_indicator = QLabel()
        for name in (
            "take_next",
            "show_selected_queue_item",
            "quick_live",
            "remove_queue_item",
            "_refresh_pending_output_settings",
        ):
            setattr(self, name, lambda n=name: self.events.append(n))
        self._activate_quick_output_slot = lambda n: self.events.append(("slot", n))
        self.navigate_output = lambda n: self.events.append(("output", n))
        self.select_queue_item = lambda n: self.events.append(("queue", n))
        self.navigate_to_top = lambda: self.events.append("home")
        menu = self.menuBar().addMenu("File")
        self.save_action = QAction("Save", self)
        self.save_action.setShortcut(QKeySequence("Ctrl+S"))
        self.save_action.triggered.connect(lambda: self.events.append("save"))
        menu.addAction(self.save_action)
        self.open_presentation_action = QAction("Presentation", self)
        self.open_presentation_action.triggered.connect(
            lambda: self.events.append("presentation")
        )
        menu.addAction(self.open_presentation_action)
        self.presentation_fullscreen_action = QAction("Fullscreen", self)
        self.presentation_fullscreen_action.triggered.connect(
            lambda: self.events.append("fullscreen")
        )
        menu.addAction(self.presentation_fullscreen_action)
        self.open_settings_action = QAction("Settings", self)
        self.open_settings_action.setShortcutContext(
            Qt.ShortcutContext.ApplicationShortcut
        )
        self.open_settings_action.triggered.connect(
            lambda: self.events.append("settings")
        )
        menu.addAction(self.open_settings_action)
        self._install_operator_shortcuts()

    def closeEvent(self, event):
        event.accept()


class RemoteShortcutTests(unittest.TestCase):
    def setUp(self):
        self.host = Host()
        self.host.show()
        self.host.activateWindow()
        self.host.preview_stack.setFocus()
        APP.processEvents()
        self.host._open_html_operator_controls()
        APP.processEvents()
        self.remote = self.host._html_operator_window
        self.focus(self.remote.buttons["harbor"])
        self.addCleanup(self.cleanup)

    def cleanup(self):
        APP.focusChanged.disconnect(self.host._refresh_operator_shortcuts)
        self.remote.close()
        self.host.close()
        self.host.deleteLater()
        APP.processEvents()

    def focus(self, widget):
        widget.window().activateWindow()
        widget.setFocus()
        APP.processEvents()
        self.assertIs(APP.activeWindow(), widget.window())
        self.assertIs(APP.focusWidget(), widget)

    def key(self, key, modifiers=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(APP.focusWidget(), key, modifiers)
        APP.processEvents()

    def test_all_function_keys_use_main_dispatch_once_without_moving_focus(self):
        button = self.remote.buttons["harbor"]
        for index in range(12):
            with self.subTest(index=index):
                self.key(Qt.Key(Qt.Key.Key_F1 + index))
                self.assertEqual(
                    self.host.events, [("slot", n) for n in range(index + 1)]
                )
                self.assertIs(APP.focusWidget(), button)
        self.assertEqual(self.host._html_operator_controller.activations, [])

    def test_space_takes_next_instead_of_clicking_remote_or_close_button(self):
        close = self.remote.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Close
        )
        for widget in (self.remote.buttons["harbor"], close, self.remote.scroll):
            self.focus(widget)
            self.key(Qt.Key.Key_Space)
        self.assertEqual(self.host.events, ["take_next"] * 3)
        self.assertEqual(self.host._html_operator_controller.activations, [])
        self.assertTrue(self.remote.isVisible())

    def test_output_and_queue_navigation_and_both_enter_keys(self):
        ctrl = Qt.KeyboardModifier.ControlModifier
        for key, modifiers in (
            (Qt.Key.Key_Up, 0),
            (Qt.Key.Key_Down, 0),
            (Qt.Key.Key_PageUp, 0),
            (Qt.Key.Key_PageDown, 0),
            (Qt.Key.Key_Home, 0),
            (Qt.Key.Key_Up, ctrl),
            (Qt.Key.Key_Down, ctrl),
            (Qt.Key.Key_Return, ctrl),
            (Qt.Key.Key_Enter, ctrl),
        ):
            self.key(key, Qt.KeyboardModifier(modifiers))
        self.assertEqual(
            self.host.events,
            [
                ("output", -1),
                ("output", 1),
                ("output", -1),
                ("output", 1),
                "home",
                ("queue", -1),
                ("queue", 1),
                "show_selected_queue_item",
                "show_selected_queue_item",
            ],
        )

    def test_custom_bindings_and_cleared_bindings_update_open_remote(self):
        self.host.keyboard_shortcuts["quick_output_1"] = "Ctrl+Alt+J"
        self.host.keyboard_shortcuts["take_next"] = ""
        self.host._rebuild_operator_shortcuts()
        self.key(Qt.Key.Key_F1)
        self.assertEqual(self.host.events, [])
        self.key(
            Qt.Key.Key_J,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
        )
        self.assertEqual(self.host.events, [("slot", 0)])
        self.key(Qt.Key.Key_Space)
        self.assertEqual(self.host.events, [("slot", 0)])
        self.assertEqual(len(self.host._html_operator_controller.activations), 1)

    def test_reopen_and_rebuild_do_not_duplicate_main_or_remote_shortcuts(self):
        for _ in range(3):
            self.remote.close()
            self.host._rebuild_operator_shortcuts()
            self.host._open_html_operator_controls()
            self.focus(self.remote.buttons["harbor"])
            self.key(Qt.Key.Key_F1)
            self.focus(self.host.preview_stack)
            self.key(Qt.Key.Key_F1)
        self.assertEqual(self.host.events, [("slot", 0)] * 6)

    def test_other_dialog_does_not_dispatch_operator_keys(self):
        for modal in (False, True):
            dialog = QDialog(self.host)
            dialog.setModal(modal)
            button = QPushButton("Other", dialog)
            layout = QVBoxLayout(dialog)
            layout.addWidget(button)
            dialog.show()
            self.focus(button)
            for key in (Qt.Key.Key_F1, Qt.Key.Key_Space, Qt.Key.Key_Down):
                self.key(key)
            self.assertEqual(self.host.events, [])
            dialog.close()
            dialog.deleteLater()
            APP.processEvents()

    def test_typing_and_queue_focus_keep_existing_guards(self):
        self.focus(self.host.reference_search)
        self.key(Qt.Key.Key_Space)
        self.key(Qt.Key.Key_F1)
        self.assertEqual(self.host.reference_search.text(), " ")
        self.assertEqual(self.host.events, [])
        self.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.host.events, ["quick_live"])
        self.focus(self.host.queue_list)
        self.key(Qt.Key.Key_Down)
        self.assertEqual(self.host.events, ["quick_live"])
        self.key(Qt.Key.Key_Delete)
        self.assertEqual(self.host.events, ["quick_live", "remove_queue_item"])
        self.focus(self.remote.buttons["harbor"])
        self.key(Qt.Key.Key_Delete)
        self.assertEqual(self.host.events, ["quick_live", "remove_queue_item"])

    def test_menu_actions_share_state_and_application_action_is_not_duplicated(self):
        ctrl = Qt.KeyboardModifier.ControlModifier
        self.key(Qt.Key.Key_P, ctrl)
        self.key(Qt.Key.Key_F, ctrl | Qt.KeyboardModifier.ShiftModifier)
        self.key(Qt.Key.Key_S, ctrl)
        self.key(Qt.Key.Key_Comma, ctrl)
        self.assertEqual(
            self.host.events, ["presentation", "fullscreen", "save", "settings"]
        )
        self.host.save_action.setEnabled(False)
        self.key(Qt.Key.Key_S, ctrl)
        self.assertEqual(
            self.host.events, ["presentation", "fullscreen", "save", "settings"]
        )

    def test_shortcuts_still_work_when_live_content_has_no_package_controls(self):
        self.host._html_operator_controller.menu = None
        self.host._html_operator_controller.status = "unavailable"
        self.host._html_operator_controller.changed.emit()
        APP.processEvents()
        self.focus(
            self.remote.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Close
            )
        )
        self.key(Qt.Key.Key_F2)
        self.key(Qt.Key.Key_Space)
        self.key(Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(
            self.host.events,
            [("slot", 1), "take_next", "_refresh_pending_output_settings"],
        )

    def test_navigation_indicator_includes_remote_focus(self):
        self.host._refresh_operator_shortcuts(None, APP.focusWidget())
        self.assertIn(
            "palette(highlight)", self.host.output_navigation_indicator.styleSheet()
        )
        self.focus(self.host.reference_search)
        self.assertNotIn(
            "palette(highlight)", self.host.output_navigation_indicator.styleSheet()
        )

    def test_focus_escape_has_one_registration_and_returns_to_preview(self):
        self.assertNotIn(
            "focus_output_preview",
            [key for key, _ in self.host._html_operator_shortcuts],
        )
        self.key(
            Qt.Key.Key_P,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )
        self.assertIs(APP.focusWidget(), self.host.preview_stack)

    def test_bible_focus_shortcut_activates_main_window_from_remote(self):
        self.host.selection_tabs.setCurrentIndex(1)
        self.key(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.assertIs(APP.activeWindow(), self.host)
        self.assertIs(APP.focusWidget(), self.host.reference_search)
        self.assertEqual(self.host.selection_tabs.currentIndex(), 0)

    def test_space_auto_repeat_stays_disabled_and_escape_still_closes_remote(self):
        space = [
            s for key, s in self.host._html_operator_shortcuts if key == "take_next"
        ]
        self.assertEqual(len(space), 1)
        self.assertFalse(space[0].autoRepeat())
        self.key(Qt.Key.Key_Escape)
        self.assertFalse(self.remote.isVisible())


if __name__ == "__main__":
    unittest.main()
