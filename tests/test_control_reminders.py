"""Real Qt reminders, feedback priority and live control availability."""
import os
import ast
import inspect
import textwrap
import tempfile
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QStatusTipEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QDialog, QLabel, QMainWindow, QPushButton, QSlider, QVBoxLayout, QWidget,
)
from chi_rho_studio.control_reminders import MainWindowReminders, ReminderStatusBar, set_control_reminder
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow, _InfoToolButton
from chi_rho_studio import main_window
from chi_rho_studio.state import OutputState

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


def enter(widget):
    APP.sendEvent(widget, QEnterEvent(QPointF(1, 1), QPointF(1, 1), QPointF(1, 1)))


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.window = QMainWindow()
        self.window.setStatusBar(ReminderStatusBar(self.window))
        self.bar = self.window.statusBar()
        self.bar.set_idle_message("Ready")
        self.controller = MainWindowReminders(self.window)
        body = QWidget()
        self.window.setCentralWidget(body)
        layout = QVBoxLayout(body)
        self.button = QPushButton("Add Next")
        layout.addWidget(self.button)
        self.window.resize(480, 160)
        self.window.show()
        APP.processEvents()
        self.addCleanup(self.window.close)

    def test_hover_and_leave_do_not_become_feedback_messages(self):
        set_control_reminder(self.button, "Add Next")
        enter(self.button)
        self.assertEqual(self.button.toolTip(), "")
        self.assertEqual(self.bar.reminder_label._full_text, "Add Next")
        self.assertEqual(self.bar.currentMessage(), "")
        APP.sendEvent(self.button, QStatusTipEvent("Native hint"))
        self.assertEqual(self.bar.currentMessage(), "")
        APP.sendEvent(self.button, QEvent(QEvent.Type.Leave))
        self.assertEqual(self.bar.reminder_label._full_text, "Ready")

    def test_dual_reminder_keeps_hover_detail_and_feedback_priority(self):
        set_control_reminder(self.button, "Function Button 1 (F1)",
                             hover_text="Quick Recall: Maps")
        enter(self.button)
        self.assertEqual(self.bar.reminder_label._full_text, "Function Button 1 (F1)")
        self.assertEqual(self.button.toolTip(), "Quick Recall: Maps")
        self.assertFalse(self.controller.eventFilter(
            self.button, QEvent(QEvent.Type.ToolTip)))
        self.bar.showMessage("Connection error")
        self.assertFalse(self.bar.reminder_label.isVisible())
        self.assertEqual(self.button.toolTip(), "Quick Recall: Maps")
        self.bar.clearMessage()
        self.assertEqual(self.bar.reminder_label._full_text, "Function Button 1 (F1)")

    def test_temporary_feedback_wins_and_expiry_restores_current_hint(self):
        set_control_reminder(self.button, "Mute")
        enter(self.button)
        self.bar.showMessage("Saved", 30)
        set_control_reminder(self.button, "Unmute")
        self.assertEqual(self.bar.currentMessage(), "Saved")
        self.assertFalse(self.bar.reminder_label.isVisible())
        QTest.qWait(70)
        APP.processEvents()
        self.assertEqual(self.bar.currentMessage(), "")
        self.assertTrue(self.bar.reminder_label.isVisible())
        self.assertEqual(self.bar.reminder_label._full_text, "Unmute")

    def test_leaving_does_not_clear_indefinite_error_or_its_later_clear(self):
        set_control_reminder(self.button, "Show Presentation")
        self.bar.showMessage("Output error")
        enter(self.button)
        APP.sendEvent(self.button, QEvent(QEvent.Type.Leave))
        self.assertEqual(self.bar.currentMessage(), "Output error")
        self.bar.clearMessage()
        self.assertEqual(self.bar.reminder_label._full_text, "Ready")

    def test_dynamic_and_disabled_control_reminders(self):
        set_control_reminder(self.button, "Volume at 37%")
        enter(self.button)
        self.button.setEnabled(False)
        set_control_reminder(self.button, "Volume (not in use)")
        self.assertEqual(self.bar.reminder_label._full_text, "Volume (not in use)")
        APP.sendEvent(self.button, QEvent(QEvent.Type.Leave))
        enter(self.button)
        self.assertEqual(self.bar.reminder_label._full_text, "Volume (not in use)")

    def test_warning_info_and_dialog_widgets_are_not_enrolled(self):
        warning = QPushButton("Warning", self.window)
        warning.setToolTip("Long warning and recovery instructions")
        info = _InfoToolButton(self.window)
        info.setToolTip("Detailed info\n\nSecond section")
        for widget in (warning, info):
            enter(widget)
            self.assertIsNone(widget.property("crsControlReminder"))
            self.assertTrue(widget.toolTip())
        dialog = QDialog(self.window)
        self.addCleanup(dialog.close)
        other = QPushButton("Other", dialog)
        set_control_reminder(other, "Dialog hint")
        enter(other)
        self.assertEqual(self.bar.reminder_label._full_text, "Ready")

    def test_narrow_status_bar_elides_without_increasing_minimum_width(self):
        text = "Вставить после выбранного или активного элемента. Иначе добавить в конец."
        set_control_reminder(self.button, text)
        enter(self.button)
        self.window.resize(170, 160)
        APP.processEvents()
        label = self.bar.reminder_label
        self.assertEqual(label._full_text, text)
        self.assertNotEqual(label.text(), text)
        self.assertLessEqual(label.fontMetrics().horizontalAdvance(label.text()), label.width())
        self.assertEqual(label.toolTip(), "")
        self.window.resize(900, 160)
        APP.processEvents()
        self.assertEqual(label.text(), text)

    def test_html_like_labels_are_plain_text(self):
        set_control_reminder(self.button, "<b>Literal</b>")
        enter(self.button)
        self.assertEqual(self.bar.reminder_label.textFormat(), Qt.TextFormat.PlainText)
        self.assertEqual(self.bar.reminder_label._full_text, "<b>Literal</b>")

    def test_feedback_before_first_show_hides_ready_and_restores_after_clear(self):
        for locale, ready, feedback in (
            ("en-US", "Ready", "End of passage. Use NEXT ITEM or Space to continue."),
            ("ru-RU", "Готово", "Конец отрывка. Нажмите СЛЕДУЮЩИЙ ЭЛЕМЕНТ или Пробел."),
        ):
            for timeout in (0, 40):
                with self.subTest(locale=locale, timeout=timeout):
                    window = QMainWindow()
                    self.addCleanup(window.close)
                    bar = ReminderStatusBar(window)
                    window.setStatusBar(bar)
                    bar.set_idle_message(ready)
                    bar.showMessage(feedback, timeout)
                    # Startup can refresh Ready/reminders while feedback is
                    # already queued, before the parent becomes visible.
                    bar.set_reminder("")
                    window.resize(600, 160)
                    window.show()
                    APP.processEvents()
                    self.assertEqual(bar.currentMessage(), feedback)
                    self.assertFalse(bar.reminder_label.isVisible())
                    if timeout:
                        QTest.qWait(80)
                        APP.processEvents()
                    else:
                        bar.clearMessage()
                    self.assertEqual(bar.currentMessage(), "")
                    self.assertTrue(bar.reminder_label.isVisible())
                    self.assertEqual(bar.reminder_label._full_text, ready)
                    window.close()

    def test_new_feedback_while_hidden_does_not_overlap_on_reshow(self):
        self.window.hide()
        self.bar.showMessage("Saved while hidden")
        self.bar.set_reminder("Settings")
        self.window.show()
        self.window.resize(330, 160)
        self.window.setStyleSheet("QStatusBar { padding: 2px; }")
        APP.processEvents()
        self.assertEqual(self.bar.currentMessage(), "Saved while hidden")
        self.assertFalse(self.bar.reminder_label.isVisible())
        self.bar.clearMessage()
        self.assertTrue(self.bar.reminder_label.isVisible())
        self.assertEqual(self.bar.reminder_label._full_text, "Settings")

    def test_feedback_expiring_while_hidden_restores_ready_on_show(self):
        self.window.hide()
        self.bar.showMessage("Saved while hidden", 20)
        QTest.qWait(60)
        APP.processEvents()
        self.window.show()
        APP.processEvents()
        self.assertEqual(self.bar.currentMessage(), "")
        self.assertTrue(self.bar.reminder_label.isVisible())
        self.assertEqual(self.bar.reminder_label._full_text, "Ready")


class LiveControlReminderTests(unittest.TestCase):
    def owner(self, locale):
        owner = MainWindow.__new__(MainWindow)
        QMainWindow.__init__(owner)
        owner.closeEvent = lambda event: event.accept()
        self.addCleanup(owner.close)
        owner.i18n = TranslationManager(ROOT / "locales", locale)
        owner.state = OutputState()
        owner.presentation_windows = []
        owner.quick_volume_slider = QSlider(Qt.Orientation.Horizontal, owner)
        owner.quick_volume_slider.setRange(0, 100)
        owner.quick_volume_label = QLabel(owner)
        owner.quick_volume_percent_label = QLabel(owner)
        owner.quick_volume_mute_button = QPushButton(owner)
        owner.quick_volume_mute_button.setCheckable(True)
        owner.quick_volume_mute_lock_button = QPushButton(owner)
        owner.quick_volume_mute_lock_button.setCheckable(True)
        for name in ("restart", "play_pause", "stop"):
            setattr(owner, "announcement_" + name + "_button", QPushButton(owner))
        owner.announcement_seek_slider = QSlider(Qt.Orientation.Horizontal, owner)
        owner.announcement_seek_slider.setRange(0, 1000)
        owner.announcement_time_label = QLabel(owner)
        owner._announcement_seek_dragging = False
        return owner

    def passage_owner(self, locale="en-US"):
        owner = self.owner(locale)

        class FastFeedbackBar(ReminderStatusBar):
            def __init__(self, parent):
                super().__init__(parent)
                self.calls = []

            def showMessage(self, text, timeout=0):
                self.calls.append((text, timeout))
                # Keep a zero timeout indefinite, but accelerate finite timers
                # so the production handler's expiry is exercised quickly.
                super().showMessage(text, min(timeout, 40) if timeout else 0)

        owner.setStatusBar(FastFeedbackBar(owner))
        owner.statusBar().set_idle_message(owner.i18n.tr("main.ready", "Ready"))
        owner.active_verse_label = QLabel(owner)
        owner.passage_boundary_label = QLabel(owner)
        owner.top_button = QPushButton(owner)
        owner.up_button = QPushButton(owner)
        owner.down_button = QPushButton(owner)
        owner._refresh_obs_mapping_warning = lambda snapshot: None
        owner._refresh_queue_labels = lambda *args, **kwargs: None
        owner._next_queue_reference = lambda: "Next passage"
        owner.scroll_mode = "continuous"
        owner._last_status_revision = -1
        return owner

    def test_real_passage_feedback_expires_and_keeps_completion_label(self):
        for locale in ("en-US", "ru-RU"):
            for content in ("bible", "hymn"):
                for mode in ("continuous", "verse_by_verse"):
                    for index in (0, 1):
                        with self.subTest(locale=locale, content=content, mode=mode, index=index):
                            owner = self.passage_owner(locale)
                            owner.state.set_scroll_mode(mode)
                            owner.state.show(dict(type=content, reference="Test passage",
                                navigation_home_index=index,
                                verses=[dict(text="First", verse=1), dict(text="Last", verse=2)]))
                            owner._show_active_verse_status()
                            bar = owner.statusBar()
                            expected_timeout = 5000 if index == 1 else 3000
                            self.assertEqual(bar.calls[-1][1], expected_timeout)
                            boundary = owner.passage_boundary_label.text()
                            if mode == "verse_by_verse" and index == 1:
                                self.assertTrue(boundary)
                            for _ in range(4):
                                QTest.qWait(20)
                                owner._refresh_timed_output_status()
                            self.assertEqual(len(bar.calls), 1)
                            self.assertEqual(bar.currentMessage(), "")
                            self.assertEqual(bar.reminder_label._full_text, owner.i18n.tr("main.ready", "Ready"))
                            self.assertEqual(owner.passage_boundary_label.text(), boundary)

    def test_idle_and_transparent_state_do_not_post_stale_passage_feedback(self):
        for content in ("bible", "hymn"):
            for inactive in ("idle", "transparent"):
                with self.subTest(content=content, inactive=inactive):
                    owner = self.passage_owner()
                    owner.state.show(dict(type=content, verses=[dict(text="Stored", verse=1)]))
                    if inactive == "idle":
                        owner.state.set_idle(True)
                    else:
                        owner.state.set_transparent_blank(True)
                    bar = owner.statusBar()
                    bar.showMessage("Existing connection error")
                    calls = list(bar.calls)
                    owner._show_active_verse_status()
                    self.assertEqual(bar.calls, calls)
                    self.assertEqual(bar.currentMessage(), "Existing connection error")

    def test_real_selection_buttons_have_reminders_and_unchanged_connections(self):
        owner = self.owner("ru-RU")
        owner.queue = []
        calls = []
        owner._add_prepared_next = lambda: calls.append("next")
        for name in ("_bible_tab", "_hymn_tab", "_media_tab", "_text_tab"):
            setattr(owner, name, lambda: QWidget())
        page = owner._selection_panel()
        self.addCleanup(page.close)
        self.assertEqual(owner.selection_add_next_button.toolTip(), "")
        self.assertIn("после выбранного или активного", owner.selection_add_next_button.statusTip())
        self.assertIn("в начало", owner.selection_add_before_button.statusTip())
        owner.selection_add_next_button.click()
        self.assertEqual(calls, ["next"])

    def test_output_header_build_preserves_info_and_warning_indicator(self):
        owner = self.owner("en-US")
        owner.keyboard_shortcuts = {}
        with tempfile.TemporaryDirectory() as folder:
            owner.user_assets_dir = Path(folder)
            function = ast.parse(textwrap.dedent(inspect.getsource(MainWindow._preview_panel))).body[0]
            prefix = []
            for statement in function.body:
                if any(isinstance(node, ast.Attribute) and node.attr == "cef_custom_html"
                       for node in ast.walk(statement)):
                    break
                prefix.append(statement)
            else:
                self.fail("Output preview construction boundary was not found")
            function.body = prefix + [ast.Return(value=ast.Name(id="outer", ctx=ast.Load()))]
            module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
            namespace = dict(vars(main_window))
            exec(compile(module, "<production-output-controls>", "exec"), namespace)
            page = namespace[function.name](owner)
            self.addCleanup(page.close)
            self.assertEqual(owner.up_button.statusTip(), "Previous Step")
            self.assertEqual(owner.down_button.statusTip(), "Next Step")
            self.assertEqual(owner.presentation_open_button.statusTip(), "Show Presentation")
            self.assertTrue(owner.output_navigation_indicator.toolTip())
            self.assertIsNone(owner.output_navigation_indicator.property("crsControlReminder"))
            self.assertIsInstance(owner.package_operator_help_button, _InfoToolButton)
            self.assertIsNone(owner.package_operator_help_button.property("crsControlReminder"))

    def test_dynamic_queue_remove_and_shortcut_reminders(self):
        from unittest.mock import Mock
        from PySide6.QtGui import QKeySequence
        owner = self.owner("ru-RU")
        owner.keyboard_shortcuts = {"remove_queue_item": "Alt+Delete",
                                    "take_next": "Ctrl+Space",
                                    "take_selected": "Ctrl+Enter"}
        owner.queue_remove_button = QPushButton(owner)
        owner.queue_list = Mock()
        owner.queue_list.currentRow.return_value = 0
        owner.queue = [dict(type="bible", reference="Hebrews 11:1")]
        owner._refresh_queue_remove_reminder()
        self.assertIn("Hebrews 11:1", owner.queue_remove_button.statusTip())
        self.assertIn(QKeySequence("Alt+Delete").toString(
            QKeySequence.SequenceFormat.NativeText),
            owner.queue_remove_button.statusTip())
        owner.queue = [dict(type="divider", reference="Opening")]
        owner._refresh_queue_remove_reminder()
        self.assertIn("Opening", owner.queue_remove_button.statusTip())
        self.assertIn("разделитель", owner.queue_remove_button.statusTip())
        owner.queue_list.currentRow.return_value = -1
        owner._refresh_queue_remove_reminder()
        self.assertIn("Выберите", owner.queue_remove_button.statusTip())

    def test_bible_and_presentation_reminders_follow_shortcut_changes(self):
        from PySide6.QtGui import QKeySequence
        for locale in ('en-US', 'ru-RU'):
            with self.subTest(locale=locale):
                owner = self.owner(locale)
                owner.reference_live_button = QPushButton(owner)
                owner.presentation_open_button = QPushButton(owner)
                calls = []
                owner.reference_live_button.clicked.connect(lambda: calls.append('bible'))
                owner.presentation_open_button.clicked.connect(lambda: calls.append('presentation'))
                labels = (owner.i18n.tr('bible.live_tooltip', 'Show Now'),
                          owner.i18n.tr('preview.open_tooltip', 'Show Presentation'))
                owner.keyboard_shortcuts = {'show_bible': 'Shift+Enter',
                                            'presentation': 'Ctrl+P'}
                owner._refresh_shortcut_control_reminders()
                for button, label, key in zip(
                    (owner.reference_live_button, owner.presentation_open_button),
                    labels, ('Shift+Enter', 'Ctrl+P')
                ):
                    native = QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
                    self.assertEqual(button.statusTip(), f'{label} ({native})')
                owner.keyboard_shortcuts = {'show_bible': '', 'presentation': ''}
                owner._refresh_shortcut_control_reminders()
                self.assertEqual(owner.reference_live_button.statusTip(), labels[0])
                self.assertEqual(owner.presentation_open_button.statusTip(), labels[1])
                owner.reference_live_button.click()
                owner.presentation_open_button.click()
                self.assertEqual(calls, ['bible', 'presentation'])

    def test_function_button_keeps_hover_and_refreshes_assigned_key(self):
        from chi_rho_studio.operator_controls import OperatorControlsPanel
        panel = OperatorControlsPanel(TranslationManager(ROOT / "locales", "ru-RU"))
        self.addCleanup(panel.close)
        panel.setFunctionShortcuts(["Ctrl+F1"])
        button, icon = panel.quick_output_buttons[0], panel.quick_output_icon_buttons[0]
        self.assertIn("Ctrl+F1", button.statusTip())
        self.assertEqual(button.statusTip(), icon.statusTip())
        hover = button.toolTip()
        self.assertTrue(hover)
        panel.setFunctionShortcuts(["Alt+1"])
        self.assertIn("Alt+1", button.statusTip())
        self.assertEqual(button.toolTip(), hover)

    def test_obs_header_reminders_follow_state_and_notice_keeps_hover(self):
        for locale, status_word, connect, disconnect in (
            ("en-US", "Connection Error", "Connect to OBS", "Disconnect from OBS"),
            ("ru-RU", "Ошибка подключения", "Подключиться к OBS", "Отключиться от OBS"),
        ):
            with self.subTest(locale=locale):
                owner = self.owner(locale)
                owner.obs_header_status_label = QLabel(owner)
                owner.obs_header_button = QPushButton(owner)
                owner.obs_output_status_icon = QLabel(owner)
                owner._refresh_obs_mapping_warning = lambda: None
                owner._set_obs_connection_state("error", "Connection refused")
                label = owner.obs_header_status_label
                button = owner.obs_header_button
                notice = owner.obs_output_status_icon
                self.assertIn(status_word, label.statusTip())
                self.assertIn("OBS", label.statusTip())
                self.assertEqual(button.statusTip(), connect)
                self.assertEqual(label.toolTip(), "")
                self.assertEqual(button.toolTip(), "")
                self.assertTrue(notice.toolTip())
                self.assertIn("OBS", notice.toolTip())
                self.assertIsNone(notice.property("crsControlReminder"))
                owner._set_obs_connection_state("connected")
                self.assertEqual(button.statusTip(), disconnect)
                self.assertNotIn("Connection Error", label.statusTip())
                owner._set_obs_connection_state("connecting")
                self.assertFalse(button.isEnabled())
                self.assertIn("OBS", button.statusTip())
                owner._set_obs_connection_state("disabled")
                self.assertFalse(button.isEnabled())
                self.assertIn("OBS", label.statusTip())
                owner._set_obs_connection_state("disconnected")
                self.assertTrue(button.isEnabled())
                self.assertEqual(button.statusTip(), connect)

    def test_audio_value_mute_lock_and_disabled_item_in_both_languages(self):
        for locale in ("en-US", "ru-RU"):
            with self.subTest(locale=locale):
                owner = self.owner(locale)
                owner.state.show(dict(type="announcement", media_kind="video", video_url="/test.mp4", video_output_volume=37))
                owner._refresh_quick_volume_controls()
                self.assertEqual(owner.quick_volume_slider.statusTip(), owner.i18n.tr("preview.quick_volume_tooltip", "", volume=37))
                self.assertTrue(owner.quick_volume_slider.isEnabled())
                self.assertEqual(owner.quick_volume_mute_button.accessibleName(), owner.i18n.tr("preview.quick_volume_mute_tooltip", ""))
                owner._toggle_quick_presentation_mute(True)
                owner._toggle_quick_presentation_mute_lock(True)
                owner.state.show(dict(type="bible", verses=[]))
                owner._refresh_quick_volume_controls()
                self.assertFalse(owner.quick_volume_slider.isEnabled())
                self.assertEqual(owner.quick_volume_slider.statusTip(), owner.i18n.tr("preview.volume_not_in_use", ""))
                self.assertTrue(owner.quick_volume_mute_button.isEnabled())
                self.assertEqual(owner.quick_volume_mute_button.statusTip(), owner.i18n.tr("preview.quick_volume_unlock_unmute_tooltip", ""))
                owner._toggle_quick_presentation_mute(False)
                self.assertFalse(owner.state.snapshot()["media_mute_locked"])
                self.assertFalse(owner.quick_volume_mute_button.isEnabled())
                for widget in (owner.quick_volume_slider, owner.quick_volume_label, owner.quick_volume_percent_label, owner.quick_volume_mute_button, owner.quick_volume_mute_lock_button):
                    self.assertEqual(widget.toolTip(), "")

    def test_html_playback_and_optional_audio_are_independent(self):
        owner = self.owner("ru-RU")
        owner.state.show(dict(type="announcement", media_kind="html", html_url="/index.html", html_audio_allowed=True, video_output_volume=62))
        owner._refresh_announcement_controls()
        owner._refresh_quick_volume_controls()
        self.assertFalse(owner.announcement_play_pause_button.isEnabled())
        self.assertEqual(owner.announcement_play_pause_button.statusTip(), "Управляется HTML")
        self.assertTrue(owner.quick_volume_slider.isEnabled())
        self.assertIn("62%", owner.quick_volume_slider.statusTip())

    def test_paused_video_can_play_while_unknown_duration_only_disables_seek(self):
        owner = self.owner("en-US")
        owner.state.show(dict(type="announcement", media_kind="video", video_url="/test.mp4"))
        owner.state.announcement_pause()
        owner._refresh_announcement_controls()
        self.assertTrue(owner.announcement_play_pause_button.isEnabled())
        self.assertEqual(owner.announcement_play_pause_button.statusTip(), "Play")
        self.assertFalse(owner.announcement_seek_slider.isEnabled())
        self.assertEqual(owner.announcement_seek_slider.statusTip(), "Seek (not in use)")
        owner.state.show(dict(type="bible", verses=[]))
        owner._refresh_announcement_controls()
        self.assertEqual(owner.announcement_play_pause_button.statusTip(), "Play (not in use)")
        self.assertFalse(owner.announcement_play_pause_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
