"""Runtime mute lock, atomic Takes and real Qt quick-control behavior."""
import ast
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]


def media(kind="video", muted=False, volume=65):
    return dict(type="announcement", media_kind=kind, video_url="/clip.mp4" if kind == "video" else "",
        html_url="/scene.html" if kind == "html" else "", html_audio_allowed=kind == "html",
        video_muted=muted, video_output_volume=volume)


class MuteLockTests(unittest.TestCase):
    def setUp(self):
        self.state = OutputState()
        self.state.show(media())

    def lock(self):
        self.state.set_live_media_audio(muted=True)
        self.state.set_media_mute_locked(True)

    def test_cannot_lock_while_unmuted(self):
        before = self.state.snapshot()
        self.state.set_media_mute_locked(True)
        self.assertFalse(self.state.snapshot()["media_mute_locked"])
        self.assertEqual(self.state.snapshot()["revision"], before["revision"])

    def test_lock_mutes_every_take_without_changing_saved_settings(self):
        self.lock()
        for item in [media(), media("html"), dict(type="bible"), dict(type="hymn"),
                     dict(type="announcement", media_kind="image"), media(volume=22)]:
            with self.subTest(item=item):
                saved = copy.deepcopy(item)
                self.state.show(item)
                snapshot = self.state.snapshot()
                self.assertTrue(snapshot["video_muted"])
                self.assertTrue(snapshot["media_mute_locked"])
                self.assertEqual(item, saved)
                self.assertTrue(self.state.presentation_snapshot()["video_muted"])

    def test_padlock_unlock_leaves_current_muted_next_take_uses_saved_values(self):
        self.lock()
        self.state.set_media_mute_locked(False)
        self.assertTrue(self.state.snapshot()["video_muted"])
        self.assertFalse(self.state.snapshot()["media_mute_locked"])
        self.state.show(media(muted=False, volume=17))
        self.assertFalse(self.state.snapshot()["video_muted"])
        self.assertEqual(self.state.snapshot()["video_output_volume"], 17)
        self.state.show(media(muted=True, volume=41))
        self.assertTrue(self.state.snapshot()["video_muted"])
        self.assertEqual(self.state.snapshot()["video_output_volume"], 41)

    def test_speaker_unmutes_and_unlocks_atomically(self):
        self.lock()
        before = self.state.snapshot()
        self.state.set_live_media_audio(muted=False)
        after = self.state.snapshot()
        self.assertFalse(after["video_muted"])
        self.assertFalse(after["media_mute_locked"])
        self.assertEqual(after["revision"], before["revision"] + 1)
        self.assertEqual(after["content_revision"], before["content_revision"])
        self.assertEqual(after["announcement_playback_revision"], before["announcement_playback_revision"])

    def test_volume_change_and_repeated_mute_do_not_unlock(self):
        self.lock()
        self.state.set_live_media_audio(volume=10, muted=True)
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["video_output_volume"], 10)
        self.assertTrue(snapshot["media_mute_locked"])
        self.assertTrue(snapshot["video_muted"])

    def test_lock_and_unlock_do_not_seek_or_restart_and_are_idempotent(self):
        self.state.set_live_media_audio(muted=True)
        before = self.state.snapshot()
        self.state.set_media_mute_locked(True)
        locked = self.state.snapshot()
        self.state.set_media_mute_locked(True)
        self.assertEqual(self.state.snapshot()["revision"], locked["revision"])
        self.state.set_media_mute_locked(False)
        after = self.state.snapshot()
        for key in ("content_revision", "announcement_playback_revision",
                    "announcement_playback_position", "announcement_playback_updated_at"):
            self.assertEqual(after[key], before[key])
        self.assertEqual(after["revision"], before["revision"] + 2)

    def test_idle_transparent_and_clone_preserve_lock_restart_resets(self):
        self.lock()
        self.state.set_idle(True)
        self.state.set_idle(False)
        self.state.show(dict(type="transparent_blank"))
        self.state.show(media("html"))
        self.assertTrue(self.state.snapshot()["media_mute_locked"])
        self.assertTrue(self.state.clone().snapshot()["media_mute_locked"])
        self.assertFalse(OutputState().snapshot()["media_mute_locked"])


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt, QSize, QRect
    from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap
    from PySide6.QtWidgets import QApplication, QWidget, QPushButton, QSlider, QLabel, QHBoxLayout
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 is required")
class QuickMuteWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        tree = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
        main = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
        names = {"_toggle_quick_presentation_mute", "_toggle_quick_presentation_mute_lock",
            "_refresh_quick_mute_lock_button", "_set_quick_presentation_volume",
            "_effective_presentation_volume", "_refresh_quick_volume_controls"}
        methods = [n for n in main.body if isinstance(n, ast.FunctionDef) and n.name in names]
        panel = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == "_preview_panel")
        # Build the actual production Quick Volume controls and signal bindings.
        def assigns(node, attr):
            return isinstance(node, ast.Assign) and any(isinstance(t, ast.Attribute)
                and t.attr == attr for t in node.targets)
        start = next(i for i,n in enumerate(panel.body) if assigns(n, "quick_volume_label"))
        end = next(i for i,n in enumerate(panel.body) if assigns(n, "presentation_open_button"))
        build = ast.FunctionDef(name="build", args=ast.arguments(posonlyargs=[], args=[
            ast.arg(arg="self"), ast.arg(arg="panel"), ast.arg(arg="first_row")],
            kwonlyargs=[], kw_defaults=[], defaults=[]), body=panel.body[start:end], decorator_list=[])
        scope = dict(globals(), _operator_icon=lambda name: QIcon())
        node = ast.ClassDef(name="Harness", bases=[], keywords=[], decorator_list=[], body=methods+[build])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                     "main_window.py", "exec"), scope)
        cls.Harness = scope["Harness"]

    def harness(self, dark=False):
        h = self.Harness()
        h.state = OutputState()
        h.state.show(media())
        h.i18n = SimpleNamespace(tr=lambda key, fallback, **args: fallback.format(**args))
        panel = QWidget()
        palette = panel.palette()
        palette.setColor(QPalette.ColorRole.ButtonText, QColor("white" if dark else "black"))
        palette.setColor(QPalette.ColorRole.Window, QColor("#202020" if dark else "#f0f0f0"))
        panel.setPalette(palette)
        h.build(panel, QHBoxLayout(panel))
        h._apply_quick_presentation_audio = h._refresh_quick_volume_controls
        h._refresh_quick_volume_controls()
        panel.show()
        self.app.processEvents()
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close)
        return h

    def test_actual_buttons_follow_mute_lock_unlock_and_next_take_in_both_palettes(self):
        for dark in (False, True):
            with self.subTest(dark=dark):
                h = self.harness(dark)
                speaker, lock = h.quick_volume_mute_button, h.quick_volume_mute_lock_button
                self.assertFalse(lock.isEnabled())
                speaker.click()
                self.assertTrue(lock.isEnabled())
                lock.click()
                self.assertTrue(lock.isChecked())
                self.assertFalse(lock.icon().isNull())
                self.assertIn("Unlock and unmute", speaker.toolTip())
                h.state.show(media("html"))
                h._refresh_quick_volume_controls()
                self.assertTrue(speaker.isChecked())
                lock.click()
                self.assertTrue(speaker.isChecked())
                self.assertFalse(lock.isChecked())
                h.state.show(media())
                h._refresh_quick_volume_controls()
                self.assertFalse(speaker.isChecked())
                self.assertFalse(lock.isEnabled())
                speaker.click()
                lock.click()
                speaker.click()
                self.assertFalse(speaker.isChecked())
                self.assertFalse(lock.isChecked())
                self.assertFalse(lock.isEnabled())

    def test_lock_can_be_released_on_non_audio_item_and_after_idle(self):
        h = self.harness()
        h.quick_volume_mute_button.click()
        h.quick_volume_mute_lock_button.click()
        for item in (dict(type="bible"), dict(type="announcement", media_kind="image")):
            h.state.show(item)
            h._refresh_quick_volume_controls()
            self.assertTrue(h.quick_volume_mute_lock_button.isEnabled())
            self.assertTrue(h.quick_volume_mute_button.isEnabled())
            self.assertFalse(h.quick_volume_slider.isEnabled())
        h.state.set_idle(True)
        h._refresh_quick_volume_controls()
        h.quick_volume_mute_button.click()
        self.assertFalse(h.state.snapshot()["media_mute_locked"])
        self.assertFalse(h.quick_volume_mute_lock_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
