"""Exercise production scrub cancellation with real Qt slider mouse events."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt, QPoint, QEvent
    from PySide6.QtGui import QIcon, QMouseEvent
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSlider
    from PySide6.QtTest import QTest
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 is required")
class ScrubCancellationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        path = Path(__file__).resolve().parents[1] / "chi_rho_studio/main_window.py"
        main = next(n for n in ast.parse(path.read_text()).body
                    if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        methods = {"_announcement_seek_started", "_announcement_seek_finished",
                   "_cancel_announcement_seek", "_refresh_announcement_controls"}
        scope = {"_operator_icon": lambda name: QIcon(), "QApplication": QApplication,
                 "QMouseEvent": QMouseEvent, "QEvent": QEvent, "Qt": Qt}
        tree = ast.Module(body=[ast.ClassDef(name="Harness", bases=[], keywords=[],
            decorator_list=[], body=[n for n in main.body
                if isinstance(n, ast.FunctionDef) and n.name in methods])], type_ignores=[])
        exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), scope)
        cls.Harness = scope["Harness"]

    def setUp(self):
        self.value = dict(content_type="announcement", media_kind="video", video_url="a.mp4",
            content_revision=1, announcement_duration=100., announcement_playback_position=50.,
            announcement_playback_state="paused")
        self.h = h = self.Harness()
        h.state = SimpleNamespace(snapshot=lambda: dict(self.value), announcement_seek=Mock())
        h.i18n = SimpleNamespace(tr=lambda key, fallback: fallback)
        h._format_media_time = lambda value: str(value)
        h._refresh_active_verse_label = Mock()
        h._announcement_seek_dragging = False
        h._announcement_seek_origin = None
        h.announcement_time_label = QLabel()
        for name in ("restart", "play_pause", "stop"):
            setattr(h, f"announcement_{name}_button", QPushButton())
        h.announcement_seek_slider = self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.resize(400, 30)
        self.slider.sliderPressed.connect(h._announcement_seek_started)
        self.slider.sliderReleased.connect(h._announcement_seek_finished)
        h._refresh_announcement_controls()
        self.slider.show()
        self.app.processEvents()
        for widget in (self.slider, h.announcement_time_label, h.announcement_restart_button,
                       h.announcement_play_pause_button, h.announcement_stop_button):
            self.addCleanup(widget.deleteLater)
            self.addCleanup(widget.close)

    def press(self):
        QTest.mousePress(self.slider, Qt.MouseButton.LeftButton, pos=QPoint(200, 15))
        self.assertTrue(self.slider.isSliderDown())
        self.assertTrue(self.h._announcement_seek_dragging)

    def finish_old_gesture(self):
        QTest.mouseMove(self.slider, QPoint(370, 15))
        QTest.mouseRelease(self.slider, Qt.MouseButton.LeftButton, pos=QPoint(370, 15))
        self.h.state.announcement_seek.assert_not_called()

    def test_new_take_cancels_mouse_drag_and_accepts_fresh_drag(self):
        self.press()
        self.value.update(content_revision=2, video_url="short.webm",
                          announcement_duration=2., announcement_playback_position=1.)
        self.h._refresh_announcement_controls()
        self.assertFalse(self.slider.isSliderDown())
        self.assertFalse(self.h._announcement_seek_dragging)
        self.assertIsNone(self.h._announcement_seek_origin)
        self.assertIsNot(self.slider.mouseGrabber(), self.slider)
        self.assertTrue(self.slider.isEnabled())
        self.finish_old_gesture()
        self.assertEqual(self.slider.value(), 500)
        self.press()
        QTest.mouseRelease(self.slider, Qt.MouseButton.LeftButton, pos=QPoint(200, 15))
        self.h.state.announcement_seek.assert_called_once_with(1.)

    def test_same_url_new_occurrence_also_cancels(self):
        self.press()
        self.value.update(content_revision=2)
        self.h._refresh_announcement_controls()
        self.assertFalse(self.slider.isSliderDown())
        self.finish_old_gesture()

    def test_unseekable_or_hidden_source_cancels_and_stays_disabled(self):
        for update in (dict(announcement_duration=0), dict(idle=True),
                       dict(transparent_blank=True), dict(media_kind="html")):
            with self.subTest(update=update):
                original = dict(self.value)
                self.press()
                self.value.update(update)
                self.h._refresh_announcement_controls()
                self.assertFalse(self.slider.isSliderDown())
                self.assertFalse(self.slider.isEnabled())
                self.finish_old_gesture()
                self.value.clear()
                self.value.update(original)
                self.h._refresh_announcement_controls()

    def test_same_take_refresh_preserves_drag_and_commit(self):
        self.press()
        self.slider.setValue(800)
        self.h._refresh_announcement_controls()
        self.assertTrue(self.slider.isSliderDown())
        self.assertEqual(self.slider.value(), 800)
        QTest.mouseRelease(self.slider, Qt.MouseButton.LeftButton, pos=QPoint(200, 15))
        self.h.state.announcement_seek.assert_called_once_with(80.)


if __name__ == "__main__":
    unittest.main()
