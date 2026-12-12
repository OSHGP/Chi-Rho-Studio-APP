"""Qt-free checks of the production startup/transport methods, not decoder tests."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio' / 'native_video.py'
TREE = ast.parse(SOURCE.read_text())
CLS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'NativeVideoOutput')
NAMES = {'_set_source', '_target_position', 'sync_now', '_allow_native_position_correction',
         '_presentation_startup_frame_ready', '_video_frame_changed'}
STATES = SimpleNamespace(PlayingState=1, PausedState=2)
NS = {'time': SimpleNamespace(time=lambda: 100., monotonic=lambda: 100.),
      'QMediaPlayer': SimpleNamespace(PlaybackState=STATES),
      'QUrl': SimpleNamespace(fromLocalFile=lambda p: p)}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='Methods', bases=[], keywords=[], body=[n for n in CLS.body if isinstance(n, ast.FunctionDef) and n.name in NAMES], decorator_list=[])], type_ignores=[])), str(SOURCE), 'exec'), NS)

class Harness(NS['Methods']):
    def __init__(self):
        self.snapshot = dict(content_type='announcement', media_kind='video', video_url='video.mp4',
            announcement_duration=30., announcement_playback_position=5.,
            announcement_playback_updated_at=100., announcement_playback_state='playing',
            announcement_playback_revision=7)
        self.state = SimpleNamespace(snapshot=lambda: self.snapshot)
        self.role = 'presentation'
        self._source_url = 'video.mp4'
        self._source_path = Path('video.mp4')
        self._active = True
        self._startup_source_loading = False
        self._presentation_initial_seek_pending = True
        self._presentation_initial_frame_pending = True
        self._source_swap_video_hidden = True
        self._startup_cover_armed = True
        self._startup_cover_can_release = True
        self._source_autoplay_delay_pending = True
        self._source_autoplay_delay_timer = Mock()
        self._source_autoplay_delay_timer.isActive.return_value = False
        self._last_playback_revision = -1
        self._pcm_output = None
        self._paused_frame_overlay = Mock()
        self._audio_receiver = None
        self.report_transport = False
        self._native_recovery_until = 200.
        self._last_preview_seek_at = 100.
        self._preview_drift_since = None
        self.video_widget = Mock()
        self.player = Mock()
        self.player.duration.return_value = 30000
        self.player.position.return_value = 0
        self.player.playbackState.return_value = STATES.PausedState
        self.player.setPosition.side_effect = lambda p: setattr(self.player.position, 'return_value', p)
        for name in ('_note_native_sync_tick', '_trace_preview_tick', '_enforce_preview_silence',
                     'set_fullscreen_media', '_set_active', '_apply_fit', '_apply_loop',
                     '_report_duration_if_available', '_show_end_frame_overlay',
                     '_hide_end_frame_overlay', '_prepare_audio_seek', 'trace_preview_event',
                     '_release_startup_frame'):
            setattr(self, name, Mock())
        self._sync_paused_frame = Mock()
        self._update_paused_frame = Mock()
    def frame(self, milliseconds):
        return SimpleNamespace(isValid=lambda: True, startTime=lambda: milliseconds * 1000)

class StartupTests(unittest.TestCase):
    def test_loading_does_not_consume_revision_or_seek(self):
        h = Harness()
        h._startup_source_loading = True
        h.sync_now()
        h.sync_now()
        self.assertEqual(h._last_playback_revision, -1)
        self.assertTrue(h._presentation_initial_seek_pending)
        h.player.setPosition.assert_not_called()
        h.player.play.assert_not_called()
        self.assertTrue(h._startup_source_loading)

    def test_loaded_seek_precedes_autoplay_and_bypasses_recovery(self):
        h = Harness()
        h.sync_now()
        h.player.setPosition.assert_called_once_with(5000)
        h.player.play.assert_not_called()
        h._source_autoplay_delay_timer.start.assert_called_once()
        self.assertEqual(h._last_playback_revision, 7)
        self.assertFalse(h._presentation_initial_seek_pending)
        h._source_autoplay_delay_pending = False
        h.sync_now()
        h.player.play.assert_called_once()
        self.assertEqual(h.player.setPosition.call_count, 1)

    def test_repeated_source_keeps_presentation_loading_and_delay(self):
        h = Harness()
        h._startup_source_loading = True
        self.assertTrue(h._set_source('video.mp4'))
        self.assertTrue(h._startup_source_loading)
        self.assertTrue(h._source_autoplay_delay_pending)
        h._source_autoplay_delay_timer.stop.assert_not_called()

    def test_preview_same_source_does_not_fake_load_completion(self):
        h = Harness()
        h.role = 'preview'
        h._startup_source_loading = True
        h._set_source('video.mp4')
        self.assertTrue(h._startup_source_loading)
        self.assertTrue(h._source_autoplay_delay_pending)
        h._source_autoplay_delay_timer.stop.assert_not_called()

    def test_source_change_rearms_gate_and_hides_surface(self):
        h = Harness()
        h._presentation_initial_seek_pending = False
        h._presentation_initial_frame_pending = False
        h._local_path_for_url = lambda _: Path('next.mp4')
        self.assertTrue(h._set_source('next.mp4'))
        self.assertTrue(h._presentation_initial_seek_pending)
        self.assertTrue(h._presentation_initial_frame_pending)
        self.assertTrue(h._startup_source_loading)
        h.video_widget.hide.assert_called_once()
        h.player.setSource.assert_called_once_with('next.mp4')

    def test_zero_frame_cannot_reveal_then_aligned_frame_reveals(self):
        h = Harness()
        h.sync_now()
        h.player.playbackState.return_value = STATES.PlayingState
        h._video_frame_changed(h.frame(0))
        h.video_widget.show.assert_not_called()
        h._release_startup_frame.assert_not_called()
        h._video_frame_changed(h.frame(5000))
        h.video_widget.show.assert_called_once()
        h._release_startup_frame.assert_called_once_with(clear=True)
        self.assertFalse(h._presentation_initial_frame_pending)

    def test_loading_and_unissued_seek_block_frame(self):
        h = Harness()
        self.assertFalse(h._presentation_startup_frame_ready(h.frame(5000)))
        h._presentation_initial_seek_pending = False
        h._startup_source_loading = True
        self.assertFalse(h._presentation_startup_frame_ready(h.frame(5000)))

    def test_paused_join_reveals_without_playing(self):
        h = Harness()
        h.snapshot['announcement_playback_state'] = 'paused'
        h.sync_now()
        h._video_frame_changed(h.frame(5000))
        h.video_widget.show.assert_called_once()
        h.player.play.assert_not_called()

    def test_playing_join_waits_for_playback_state(self):
        h = Harness()
        h.sync_now()
        self.assertFalse(h._presentation_startup_frame_ready(h.frame(5000)))
        h.player.playbackState.return_value = STATES.PlayingState
        self.assertTrue(h._presentation_startup_frame_ready(h.frame(5000)))

    def test_ended_join_seeks_before_eof(self):
        h = Harness()
        h.snapshot.update(announcement_playback_state='ended', announcement_playback_position=30.)
        h.sync_now()
        h.player.setPosition.assert_called_once_with(29950)
        self.assertTrue(h._presentation_startup_frame_ready(h.frame(29950)))
        h.player.play.assert_not_called()

    def test_loop_boundary_and_timestamp_fallback(self):
        h = Harness()
        h.sync_now()
        h.player.playbackState.return_value = STATES.PlayingState
        h.snapshot.update(video_loop=True, announcement_playback_position=0.02)
        self.assertTrue(h._presentation_startup_frame_ready(h.frame(29980)))
        h._presentation_initial_frame_pending = True
        h.snapshot['announcement_playback_position'] = 5.
        self.assertTrue(h._presentation_startup_frame_ready(h.frame(-0.001)))

    def test_gate_does_not_filter_steady_state_frames(self):
        h = Harness()
        h._presentation_initial_frame_pending = False
        self.assertTrue(h._presentation_startup_frame_ready(h.frame(0)))

    def test_source_mismatch_cannot_release_gate(self):
        h = Harness()
        h.sync_now()
        h.snapshot['video_url'] = 'other.mp4'
        self.assertFalse(h._presentation_startup_frame_ready(h.frame(5000)))

if __name__ == '__main__':
    unittest.main()
