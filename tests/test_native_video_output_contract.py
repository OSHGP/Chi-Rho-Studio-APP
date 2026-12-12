"""Exercise native Video backdrop refresh and preserve playback boundaries."""
from pathlib import Path
import unittest


class NativeVideoOutputTests(unittest.TestCase):
    def test_native_video_background_refresh_regression(self):
        project_root = Path(__file__).resolve().parents[1]
        from types import SimpleNamespace
        from unittest.mock import Mock
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication, QWidget
        from chi_rho_studio.native_video import RasterVideoBackdropController

        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        image = QImage(3, 4, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        native_output = SimpleNamespace(
            fullscreen_media=False, activeChanged=Mock(),
            set_media_geometry=Mock(), set_background_pixmap=Mock(),
        )
        frame = Mock(return_value=image)
        geometry = Mock(return_value={"width": 123, "height": 45})
        controller = RasterVideoBackdropController(frame, geometry, native_output, None, None, parent)
        try:
            assert controller.refresh_timer.timerType() == Qt.TimerType.PreciseTimer
            assert controller.refresh_timer.interval() == 33
            controller.refresh()
            frame.assert_not_called()
            geometry.assert_not_called()
            native_output.set_media_geometry.assert_not_called()
            native_output.set_background_pixmap.assert_not_called()

            controller._active = True
            controller.refresh()
            frame.assert_called_once_with()
            geometry.assert_called_once_with()
            native_output.set_media_geometry.assert_called_once_with(geometry.return_value)
            native_output.set_background_pixmap.assert_called_once()
            pixmap = native_output.set_background_pixmap.call_args.args[0]
            assert pixmap.size() == image.size()
            assert pixmap.toImage().pixelColor(0, 0) == image.pixelColor(0, 0)

            native_output.fullscreen_media = True
            geometry.return_value = {"width": 1920, "height": 1080}
            controller.refresh()
            frame.assert_called_once_with()
            native_output.set_background_pixmap.assert_called_once()
            assert geometry.call_count == 2
            assert native_output.set_media_geometry.call_count == 2
            native_output.set_media_geometry.assert_called_with(geometry.return_value)
        finally:
            controller.shutdown()
            parent.close()
            app.processEvents()

        renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
        dim_layer = renderer.split(".content-announcement.announcement-framed .background-dim-layer {", 1)[1].split("}", 1)[0]
        assert "opacity: 0 !important;" in dim_layer
        assert "background: transparent !important;" in dim_layer
        assert "box-shadow: none !important;" in dim_layer

    def test_preview_native_video_audio_guard_regression(self):
        project_root = Path(__file__).resolve().parents[1]
        native = (project_root / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")
        assert 'if self.role == "presentation":' in native
        assert 'self.player.setAudioOutput(None)' in native
        assert 'def _enforce_preview_silence(self) -> None:' in native
        assert 'if self.role != "preview":' in native
        assert 'if self.player.audioOutput() is not None:' in native
        assert '[CRS VIDEO] PREVIEW_AUDIO_GUARD' in native
        sync = native.split('def sync_now(self) -> None:', 1)[1]
        assert 'self._enforce_preview_silence()' in sync

    def test_media_video_source_swap_delays_only_autoplay(self):
        project_root = Path(__file__).resolve().parents[1]
        native = (project_root / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")
        assert "self._source_autoplay_delay_timer.setInterval(60)" in native
        assert "self._source_autoplay_delay_pending = True" in native
        assert "elif self._source_autoplay_delay_pending:" in native
        assert "not self._startup_source_loading" in native
        assert "self._source_autoplay_delay_timer.start()" in native
        assert "self._source_play_not_before" not in native
        frame_handler = native.split("def _video_frame_changed(self, frame) -> None:", 1)[1].split("def end_frame_pixmap", 1)[0]
        assert "_source_autoplay_delay" not in frame_handler

    def test_media_video_source_swap_hides_native_surface_until_current_playing_frame(self):
        project_root = Path(__file__).resolve().parents[1]
        native = (project_root / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")
        assert "self._source_swap_video_hidden = False" in native
        sync_block = native.split("def sync_now(self) -> None:", 1)[1].split("def _report_duration_if_available", 1)[0]
        assert sync_block.index("self.video_widget.hide()") < sync_block.index("self._set_active(active)")
        source_block = native.split("def _set_source(self, source_url: str) -> bool:", 1)[1].split("def _finish_source_autoplay_delay", 1)[0]
        assert "self._source_swap_video_hidden = True" in source_block
        assert "self.video_widget.hide()" in source_block
        frame_handler = native.split("def _video_frame_changed(self, frame) -> None:", 1)[1].split("def end_frame_pixmap", 1)[0]
        assert "if self._source_swap_video_hidden:" in frame_handler
        assert "self._startup_source_loading" in frame_handler
        assert "QMediaPlayer.PlaybackState.PlayingState" in frame_handler
        assert "self.video_widget.show()" in frame_handler
        assert "_source_autoplay_delay" not in frame_handler


if __name__ == "__main__":
    unittest.main()
