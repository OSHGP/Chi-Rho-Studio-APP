"""Scrub ownership and real Qt paused-frame/EOF regression checks."""
import ast
import copy
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
MAIN = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
METHODS = {"_announcement_seek_started", "_announcement_seek_finished"}
SCOPE = {}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name="ScrubMethods", bases=[], keywords=[], decorator_list=[],
    body=[n for n in MAIN.body if isinstance(n, ast.FunctionDef) and n.name in METHODS])],
    type_ignores=[])), "main_window.py", "exec"), SCOPE)


class ScrubTests(unittest.TestCase):
    def harness(self):
        value = dict(content_type="announcement", media_kind="video", video_url="old.mp4",
                     content_revision=10, announcement_duration=100.)
        h = SCOPE["ScrubMethods"]()
        h.state = SimpleNamespace(snapshot=lambda: dict(value), announcement_seek=Mock())
        h._announcement_seek_origin = None
        h.announcement_seek_slider = SimpleNamespace(value=lambda: 900)
        h._refresh_active_verse_label = Mock()
        return h, value

    def test_release_seeks_same_take_once(self):
        h, _ = self.harness()
        h._announcement_seek_started()
        h._announcement_seek_finished()
        h._announcement_seek_finished()
        h.state.announcement_seek.assert_called_once_with(90.)

    def test_take_next_before_release_cannot_seek_new_video(self):
        h, value = self.harness()
        h._announcement_seek_started()
        value.update(content_revision=11, video_url="new.webm", announcement_duration=2.67)
        h._announcement_seek_finished()
        h.state.announcement_seek.assert_not_called()
        self.assertFalse(h._announcement_seek_dragging)
        h._refresh_active_verse_label.assert_called_once()

    def test_repeated_occurrence_of_same_url_is_still_a_different_take(self):
        h, value = self.harness()
        h._announcement_seek_started()
        value.update(content_revision=11)
        h._announcement_seek_finished()
        h.state.announcement_seek.assert_not_called()

    def test_idle_or_nonvideo_cannot_receive_pending_seek(self):
        for update in [dict(idle=True), dict(transparent_blank=True), dict(media_kind="html")]:
            h, value = self.harness()
            h._announcement_seek_started()
            value.update(update)
            h._announcement_seek_finished()
            h.state.announcement_seek.assert_not_called()

    def test_next_item_shortcut_disables_keyboard_autorepeat(self):
        # Execute the production shortcut builder with inert Qt stand-ins; the
        # contract is one queue take per press, without delaying real presses.
        builder = next(n for n in MAIN.body if isinstance(n, ast.FunctionDef)
                       and n.name == "_rebuild_operator_shortcuts")
        shortcuts = []
        def create(sequence, parent):
            shortcut = Mock()
            shortcuts.append(shortcut)
            return shortcut
        scope = dict(QShortcut=create, QKeySequence=lambda value: value,
            _portable_shortcut_text=lambda value: value,
            TEXT_ENTRY_OPERATOR_SHORTCUT_IDS=["take_next"],
            Qt=SimpleNamespace(ShortcutContext=SimpleNamespace(WidgetWithChildrenShortcut=1)),
            QApplication=SimpleNamespace(focusWidget=lambda: None))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[builder], type_ignores=[])),
                     "main_window.py", "exec"), scope)
        h = SimpleNamespace(_operator_shortcuts=[], keyboard_shortcuts={"take_next": "Space"},
            _operator_shortcut_callback=lambda key: Mock(),
            _refresh_application_action_shortcuts=Mock(), _refresh_operator_shortcuts=Mock())
        scope["_rebuild_operator_shortcuts"](h)
        shortcuts[0].setAutoRepeat.assert_called_once_with(False)


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtMultimedia import QMediaPlayer
    from chi_rho_studio.audio_ingress import AudioIngress
    from chi_rho_studio.native_video import NativeVideoOutput
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


class State:
    def __init__(self, source, duration):
        self.value = dict(content_type="announcement", media_kind="video", video_url=source,
            content_revision=1, announcement_playback_revision=1,
            announcement_playback_state="paused", announcement_playback_position=0.,
            announcement_duration=duration, video_loop=False, video_mode="fullscreen")

    def snapshot(self):
        return copy.deepcopy(self.value)


@unittest.skipUnless(HAVE_QT and shutil.which("ffmpeg"), "PySide6 and ffmpeg are required")
class QtPausedSeekTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        for filename, encoder, seconds in [("long.mp4", "mpeg4", "6"),
                                           ("short.webm", "libvpx-vp9", "2.67")]:
            subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
                "testsrc2=size=160x90:rate=30", "-t", seconds, "-c:v", encoder, "-an",
                str(cls.root / filename)], check=True, timeout=30)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def wait(self, predicate, timeout=4):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return bool(predicate())

    def open(self, role):
        state = State("/user-assets/long.mp4", 6.)
        ingress = AudioIngress()
        state._presentation_pcm_output = SimpleNamespace(ingress=ingress,
            set_gain=ingress.set_gain, flush=ingress.flush)
        output = NativeVideoOutput(role, state, self.root)
        output.resize(640, 360)
        output.show()
        self.addCleanup(output.deleteLater)
        self.addCleanup(output.close)
        self.addCleanup(output.shutdown)
        self.assertTrue(self.wait(lambda: output._paused_frame_overlay.has_frame
            and not output._source_swap_video_hidden), f"{role}: initial paused frame missing")
        return output, state

    def seek(self, output, state, position):
        state.value.update(announcement_playback_position=position,
            announcement_playback_revision=state.value["announcement_playback_revision"] + 1)
        output.sync_now()

    def test_both_roles_paint_requested_paused_frame_and_hold_eof(self):
        for role in ["preview", "presentation"]:
            with self.subTest(role=role):
                output, state = self.open(role)
                before = output._paused_frame_overlay.frame_pixmap().toImage()
                self.seek(output, state, 3.)
                self.assertTrue(self.wait(lambda: output._paused_frame_overlay.has_frame
                    and output._paused_frame_matches(output._video_sink.videoFrame())
                    and output._paused_frame_overlay.frame_pixmap().toImage() != before))
                after = output._paused_frame_overlay.frame_pixmap().toImage()
                self.assertNotEqual(before, after)
                self.assertEqual(output.player.playbackState(), QMediaPlayer.PlaybackState.PausedState)
                self.seek(output, state, 6.)
                self.assertTrue(self.wait(lambda: output._paused_frame_matches(output._video_sink.videoFrame())))
                self.assertLess(output.player.position(), 6000)
                self.assertGreaterEqual(output.player.position(), 5800)
                self.assertTrue(output._paused_frame_overlay.isVisible())
                self.assertTrue(output._end_frame_overlay.has_frame)
                self.seek(output, state, 1.)
                self.assertTrue(self.wait(lambda: output._paused_frame_matches(output._video_sink.videoFrame())))
                state.value.update(announcement_playback_state="playing",
                    announcement_playback_position=1., announcement_playback_updated_at=time.time(),
                    announcement_playback_revision=state.value["announcement_playback_revision"] + 1)
                output.sync_now()
                self.assertTrue(self.wait(lambda: output.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState))
                self.assertFalse(output._paused_frame_overlay.isVisible())
                output.shutdown()
                output.close()

    def test_short_silent_webm_ended_take_replaces_previous_source_cover(self):
        for role in ["preview", "presentation"]:
            with self.subTest(role=role):
                output, state = self.open(role)
                state.value.update(video_url="/user-assets/short.webm", content_revision=2,
                    announcement_playback_revision=2, announcement_playback_state="ended",
                    announcement_playback_position=2.67, announcement_duration=2.67)
                output.sync_now()
                self.assertTrue(self.wait(lambda: not output._source_swap_video_hidden
                    and not output._startup_cover_armed and output._end_frame_overlay.has_frame, 5),
                    f"{role}: outgoing source cover did not release")
                self.assertEqual(output._source_url, "/user-assets/short.webm")
                self.assertEqual(output.player.playbackState(), QMediaPlayer.PlaybackState.PausedState)
                output.sync_now()
                self.assertTrue(output._end_frame_overlay.isVisible())
                output.shutdown()
                output.close()


if __name__ == "__main__":
    unittest.main()
