"""Exercise the production Output controls without starting CEF or playback."""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget
from chi_rho_studio import main_window


class Translator:
    def __init__(self, long_labels=False):
        self.long_labels = long_labels

    def tr(self, key, fallback, **values):
        if self.long_labels:
            return {"preview.title": "Вывод / презентация",
                    "preview.quick_volume": "Быстрая громкость:",
                    "preview.open": "Открыть презентацию"}.get(key, fallback).format(**values)
        return fallback.format(**values)


def build_controls(host):
    source = (Path(__file__).resolve().parents[1] / "chi_rho_studio/main_window.py").read_text()
    start = source.index("        def control_group():", source.index("    def _preview_panel(self)"))
    end = source.index("        # 0.15.1gx: Preview now owns", start)
    code = "def build(self):\n    panel = self\n    layout = QVBoxLayout(self)\n"
    code += "\n".join(line[4:] for line in source[start:end].splitlines())
    env = dict(vars(main_window))
    exec(compile(code, "<production Output controls>", "exec"), env)
    env["build"](host)


class Host(QWidget):
    def __init__(self, long_labels=False):
        super().__init__()
        self.i18n = Translator(long_labels)
        self.user_assets_dir = Path(__file__).resolve().parent
        self._reminder_with_shortcut = lambda label, _shortcut: label
        for name in ("_toggle_quick_presentation_mute", "_toggle_quick_presentation_mute_lock",
                     "_set_quick_presentation_volume", "open_presentation",
                     "_toggle_presentation_fullscreen", "_refresh_presentation_fullscreen_button",
                     "_refresh_quick_volume_controls", "navigate_to_top", "navigate_output",
                     "_focus_output_preview", "_announcement_seek_started", "_announcement_seek_finished",
                     "_announcement_seek_preview"):
            setattr(self, name, lambda *args: None)
        self._announcement_restart = Mock()
        self._announcement_play_pause = Mock()
        self._announcement_stop = Mock()
        self.transport_handlers = (
            self._announcement_restart, self._announcement_play_pause, self._announcement_stop,
        )
        build_controls(self)
        self.quick_volume_percent_label.setText("100%")


class OutputLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_narrow_wide_and_sidebar_width_changes_keep_controls_inside(self):
        for long_labels in (False, True):
            for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
                host = Host(long_labels)
                host.setLayoutDirection(direction)
                host.show()
                ids = [id(w) for w in host.findChildren(QPushButton)]
                for width in (1100, 480, 350, 320, 1100, 350):
                    with self.subTest(long_labels=long_labels, direction=direction, width=width):
                        host.resize(width, 300)
                        self.app.processEvents()
                        controls = host.output_controls
                        self.assertLessEqual(host.minimumWidth(), 350)
                        self.assertEqual(host.width(), max(width, host.minimumWidth()))
                        groups = [controls.layout().itemAt(i).widget() for i in range(5)]
                        for group in groups:
                            self.assertTrue(controls.rect().contains(group.geometry()), group.geometry())
                            for child in group.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
                                self.assertTrue(group.rect().contains(child.geometry()),
                                                (child, child.geometry(), group.rect()))
                                if isinstance(child, QPushButton) and child.text():
                                    self.assertGreaterEqual(child.width(),
                                        child.fontMetrics().horizontalAdvance(child.text()) + 12)
                        for i, group in enumerate(groups):
                            for other in groups[i+1:]:
                                self.assertFalse(group.geometry().intersects(other.geometry()))
                        self.assertEqual(ids, [id(w) for w in host.findChildren(QPushButton)])
                host.close()

    def test_resize_keeps_focus_values_and_signal_connections(self):
        host = Host()
        host.show()
        host.quick_volume_slider.setValue(37)
        host.quick_volume_slider.setFocus()
        calls = []
        host.presentation_open_button.clicked.connect(lambda: calls.append(True))
        for width in (1100, 350, 480, 1100):
            host.resize(width, 300)
            self.app.processEvents()
            self.assertTrue(host.quick_volume_slider.hasFocus())
            self.assertEqual(host.quick_volume_slider.value(), 37)
            host.presentation_open_button.click()
        self.assertEqual(len(calls), 4)
        host.close()

    def test_heading_uses_available_width_in_standalone_and_shared_rows(self):
        for long_labels in (False, True):
            for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
                host = Host(long_labels)
                host.setLayoutDirection(direction)
                host.show()
                for width in (350, 480, 1100, 480, 350):
                    host.resize(width, 300)
                    self.app.processEvents()
                    controls = host.output_controls
                    group = controls.layout().itemAt(0).widget()
                    heading = group.findChild(QLabel)
                    if width == 350:
                        self.assertEqual(group.width(), controls.contentsRect().width())
                    if width == 480:
                        buttons = controls.layout().itemAt(2).widget()
                        self.assertEqual(group.y(), buttons.y())
                        left, right = sorted((group.geometry(), buttons.geometry()),
                                             key=lambda rect: rect.x())
                        self.assertLessEqual(right.left() - left.right() - 1, 12)
                    self.assertGreaterEqual(heading.width(),
                        heading.fontMetrics().horizontalAdvance(heading.text()))
                    self.assertLessEqual(heading.heightForWidth(heading.width()),
                        heading.fontMetrics().height() + 2)
                heading.setText("Output / Presentation " * 6)
                self.app.processEvents()
                self.assertGreater(heading.heightForWidth(heading.width()),
                                   heading.fontMetrics().height() * 2)
                host.close()

    def test_wide_layout_releases_vertical_space_for_preview(self):
        host = Host()
        layout = host.output_controls.layout()
        self.assertLess(layout.heightForWidth(1100), layout.heightForWidth(310))
        self.assertLess(layout.minimumSize().height(), layout.heightForWidth(310))
        host.close()

    def test_surplus_width_does_not_separate_volume_or_playback_controls(self):
        for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
            host = Host(True)
            host.setLayoutDirection(direction)
            host.show()
            for width in (320, 480, 1100, 1400):
                host.resize(width, 300)
                self.app.processEvents()
                for index in (1, 4):
                    row = host.output_controls.layout().itemAt(index).widget().layout()
                    widgets = [row.itemAt(i).widget() for i in range(row.count())]
                    for first, second in zip(widgets, widgets[1:]):
                        left, right = sorted((first.geometry(), second.geometry()), key=lambda r: r.x())
                        gap = right.left() - left.right() - 1
                        self.assertGreaterEqual(gap, 0)
                        self.assertLessEqual(gap, 12, (width, index, gap))
                self.assertLessEqual(host.quick_volume_slider.width(), 180)
                self.assertLessEqual(host.announcement_seek_slider.width(), 300)
                self.assertFalse(host.quick_volume_label.wordWrap())
                self.assertGreaterEqual(host.quick_volume_label.width(),
                    host.quick_volume_label.fontMetrics().horizontalAdvance(host.quick_volume_label.text()))
            host.close()

    def test_media_video_scrubber_uses_compact_icon_transport_row(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from chi_rho_studio import main_window

        app = QApplication.instance() or QApplication([])
        host = Host()
        widgets = (
            host.announcement_restart_button, host.announcement_play_pause_button,
            host.announcement_stop_button, host.announcement_seek_slider, host.announcement_time_label,
        )
        try:
            host.show()
            for width in (350, 1100):
                host.resize(width, 300)
                app.processEvents()
                layout = host.output_controls.layout()
                navigation, transport = (layout.itemAt(i).widget() for i in (3, 4))
                assert [transport.layout().itemAt(i).widget() for i in range(5)] == list(widgets)
                assert transport.layout().count() == 5
                assert transport.geometry().y() >= navigation.geometry().y()
                if width == 350:
                    assert transport.geometry().top() > navigation.geometry().bottom()
                else:
                    assert transport.geometry().top() == navigation.geometry().top()
                for button, name in zip(widgets[:3], ("Restart", "Play", "Stop")):
                    assert (button.width(), button.height()) == (34, 34)
                    assert not button.icon().isNull() and not button.text()
                    assert button.accessibleName() == name
                assert widgets[3].minimumWidth() <= widgets[3].width() <= 300
                assert widgets[4].width() == 105

            host._format_media_time = main_window.MainWindow._format_media_time
            state = {
                "content_type": "announcement", "media_kind": "video",
                "video_url": "/video.mp4", "announcement_duration": 80.0,
                "announcement_playback_position": 20.0,
            }
            with patch.object(main_window, "_operator_icon", wraps=main_window._operator_icon) as icon:
                for playback, glyph, name in (
                    ("playing", "standby", "Pause"), ("paused", "play", "Play"),
                ):
                    main_window.MainWindow._refresh_announcement_controls(
                        host, {**state, "announcement_playback_state": playback},
                    )
                    icon.assert_called_with(glyph)
                    assert widgets[1].accessibleName() == name
                    assert widgets[3].isEnabled() and widgets[3].value() == 250
                    assert widgets[4].text() == "00:20 / 01:20"

            for button, handler in zip(widgets[:3], host.transport_handlers):
                button.click()
                handler.assert_called_once()
            main_window.MainWindow._refresh_announcement_controls(host, {**state, "idle": True})
            assert not any(widget.isEnabled() for widget in widgets)
        finally:
            host.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
