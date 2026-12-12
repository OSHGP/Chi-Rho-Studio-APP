from __future__ import annotations

import time
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import (
    QAudioBufferOutput,
    QAudioFormat,
    QMediaPlayer,
)
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QWidget

from .preview_appearance import paint_preview_checkerboard
from .presentation_audio import presentation_audio
from .video_audio_capture import VideoAudioCapture


class _VideoEndFrameOverlay(QWidget):
    """Paint a stable cached frame above QVideoWidget at EndOfMedia.

    Some multimedia backends clear or corrupt the native video surface when a
    non-looping file reaches EOF. The overlay is normally hidden and is used
    only after a local player reaches EndOfMedia, so normal playback remains on
    the proven QVideoWidget path.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap = QPixmap()
        self._aspect_mode = Qt.AspectRatioMode.KeepAspectRatio
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_frame(self, pixmap: QPixmap) -> None:
        if pixmap is None or pixmap.isNull():
            return
        self._pixmap = QPixmap(pixmap)
        self.update()

    @property
    def has_frame(self) -> bool:
        return not self._pixmap.isNull()

    def frame_pixmap(self) -> QPixmap:
        return QPixmap(self._pixmap)

    def clear_frame(self) -> None:
        self._pixmap = QPixmap()
        self.hide()

    def set_aspect_mode(self, mode: Qt.AspectRatioMode) -> None:
        self._aspect_mode = mode
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        # Keep cached/held video frames on the same high-quality Qt scaling
        # path as the fixed 1280x720 CEF framebuffer.  Fractional widget
        # scaling is otherwise noticeably rough, especially on small text.
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor("#000000"))
        if not self._pixmap.isNull() and self.width() > 0 and self.height() > 0:
            if self._aspect_mode == Qt.AspectRatioMode.IgnoreAspectRatio:
                painter.drawPixmap(self.rect(), self._pixmap)
            else:
                scaled = self._pixmap.size().scaled(self.size(), self._aspect_mode)
                x = (self.width() - scaled.width()) // 2
                y = (self.height() - scaled.height()) // 2
                painter.drawPixmap(x, y, scaled.width(), scaled.height(), self._pixmap)
        painter.end()


class NativeVideoOutput(QWidget):
    """Local Qt Multimedia video output synchronized to OutputState.

    OBS remains on the browser renderer.  Operator Preview and Presentation
    each own an independent native player and follow the same server-clock
    transport fields used by OBS.  This bypasses browser MP4 codec variability
    in the local operator path without creating a second source of playback truth.
    """

    activeChanged = Signal(bool)
    errorMessage = Signal(str)

    def __init__(
        self,
        role: str,
        state,
        media_root: Path,
        parent: QWidget | None = None,
        *,
        report_transport: bool = False,
    ) -> None:
        super().__init__(parent)
        if role not in {"preview", "presentation"}:
            raise ValueError(f"Unsupported native video role: {role}")
        self.role = role
        self._preview_trace_enabled = role == "preview" and os.environ.get("CRS_PREVIEW_VIDEO_TRACE") == "1"
        self._preview_trace_started = time.monotonic()
        self._preview_trace_ticks = {}
        self._preview_checkerboard = False
        self.state = state
        self.media_root = Path(media_root).resolve()
        self.report_transport = bool(report_transport)
        self._active = False
        self._source_url = ""
        self._source_path: Path | None = None
        self._last_playback_revision = -1
        self._presentation_initial_seek_pending = False
        self._presentation_initial_frame_pending = False
        self._last_preview_seek_at = float("-inf")
        self._preview_drift_since: float | None = None
        self._native_sync_seen_at: float | None = None
        self._native_recovery_until = 0.0
        self._last_reported_metadata: tuple[int, int] | None = None
        self._last_missing_source = ""
        self._last_error = ""

        # Keep the exact proven 0.15.1t Qt Multimedia output chain. The
        # QVideoWidget remains the player's direct video output. The native
        # page now paints a snapshot of the existing HTML renderer behind the
        # video, so browser surfaces and QVideoWidget never overlap as live widgets.
        self.setObjectName("nativeVideoPage")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._background_pixmap = QPixmap()
        self._media_rect_normalized: tuple[float, float, float, float] | None = None
        self._fullscreen_media = False
        self.video_widget = QVideoWidget(self)
        self.video_widget.setStyleSheet("background: #000;")
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_widget.show()
        QTimer.singleShot(0, self._resize_video_widget)

        self.player = QMediaPlayer(self)
        if self._preview_trace_enabled:
            self.player.playbackStateChanged.connect(
                lambda value: self.trace_preview_event("player_state", value=int(value.value))
            )
        self._pcm_output = None
        self._audio_receiver = None
        self._pcm_capture = None
        self.player.setAudioOutput(None)
        if self.role == "presentation":
            self._pcm_output = presentation_audio(state)
            fmt = QAudioFormat()
            fmt.setSampleRate(48000)
            fmt.setChannelCount(2)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
            self._pcm_capture = QAudioBufferOutput(fmt, self)
            self._audio_receiver = VideoAudioCapture(self._pcm_output.ingress, self)
            self._audio_receiver.errorMessage.connect(self._audio_capture_error, Qt.ConnectionType.QueuedConnection)
            self._pcm_capture.audioBufferReceived.connect(
                self._audio_receiver.receive, Qt.ConnectionType.DirectConnection
            )
            self.player.setAudioBufferOutput(self._pcm_capture)
            self.player.playbackStateChanged.connect(self._audio_playback_changed)
        self.player.setVideoOutput(self.video_widget)

        # QVideoWidget exposes its QVideoSink. Cache the final second or so for
        # both local roles.  Besides protecting the active output from backend
        # EOF clears, Preview can seed a Presentation window that is opened only
        # after the shared Video has already ended.
        self._end_frame_overlay = _VideoEndFrameOverlay(self)
        self._end_frame_overlay.setGeometry(self.video_widget.geometry())
        # A paused seek can deliver a decoded frame without repainting the
        # platform QVideoWidget. Paint that verified frame ourselves, including
        # paused seeks near EOF. Keep the EOF cache separate for reopen/ending.
        self._paused_frame_overlay = _VideoEndFrameOverlay(self)
        self._paused_frame_overlay.setGeometry(self.video_widget.geometry())

        # 0.15.1gi: keep the outgoing CEF raster visible while QMediaPlayer
        # opens/decodes the incoming native Video.  QVideoWidget is black until
        # its first decoded frame, which otherwise creates a one/two-frame
        # flash during the scene handoff.
        self._startup_frame_overlay = _VideoEndFrameOverlay(self)
        self._startup_frame_overlay.setGeometry(self.rect())
        self._startup_cover_armed = False
        self._startup_cover_can_release = False
        # Scene -> Video startup covers the whole local output page. A direct
        # Video -> Video source swap instead holds only the outgoing video's
        # media rectangle so the live CEF/scene backdrop remains visible around
        # framed media. This flag selects the correct geometry for the shared
        # startup overlay.
        self._startup_cover_video_rect = False
        # A source swap can make QVideoSink emit one buffered frame from the
        # previous file while QMediaPlayer is still LoadingMedia.  Do not let
        # that stale frame release the outgoing-scene startup cover.
        self._startup_source_loading = False

        # Some Qt Multimedia backends can keep the old native video surface
        # visually alive even after the replacement source has been assigned.
        # During a *different-source* swap, hide QVideoWidget itself until the
        # replacement source is loaded, autoplay is released, and a frame
        # arrives while QMediaPlayer is actually playing.  Hiding the native
        # surface is stronger than sibling-overlay z-order and prevents an old
        # decoded frame from flashing through.
        self._source_swap_video_hidden = False
        # Mixed-content exits keep the outgoing native pixels visible until the
        # destination CEF layer reports ready.  This is independent of the
        # source-swap startup cover and is released by the backdrop controller
        # only after ownership has moved to the renderer page.
        self._scene_exit_hold_armed = False

        # Different-source autoplay gets one short grace period after the
        # replacement media is loaded and the normal shared start time has
        # arrived. This delays only player.play(); it does not gate the startup
        # cover or alter source loading/CEF handoff timing.
        self._source_autoplay_delay_pending = False
        self._source_autoplay_delay_timer = QTimer(self)
        self._source_autoplay_delay_timer.setSingleShot(True)
        self._source_autoplay_delay_timer.setInterval(60)
        self._source_autoplay_delay_timer.timeout.connect(
            self._finish_source_autoplay_delay
        )

        # Watch the QVideoSink for both roles. Presentation also uses this
        # signal for EOF hold-frame caching; Preview only needs first-frame
        # readiness for the startup cover.
        self._video_sink = None
        try:
            video_sink_getter = getattr(self.video_widget, "videoSink", None)
            if callable(video_sink_getter):
                self._video_sink = video_sink_getter()
                if self._video_sink is not None:
                    self._video_sink.videoFrameChanged.connect(
                        self._video_frame_changed
                    )
        except (AttributeError, RuntimeError):
            self._video_sink = None

        self.player.durationChanged.connect(self._duration_changed)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self.player.errorOccurred.connect(self._player_error)

        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(50)
        self.sync_timer.timeout.connect(self.sync_now)
        self.sync_timer.start()

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def fullscreen_media(self) -> bool:
        return self._fullscreen_media

    def startup_visual_ready(self, source_url: str = "") -> bool:
        """Return True when the selected native source owns a real current frame.

        Cold-start reveal uses this only as a visibility signal. It does not
        change playback timing or the established startup-cover rules.
        """

        if not self._active:
            return False
        requested = str(source_url or "")
        if requested and requested != self._source_url:
            return False
        if self._startup_source_loading or self._source_swap_video_hidden:
            return False
        if self._startup_cover_armed:
            return False
        sink = self._video_sink
        if sink is None:
            return False
        try:
            getter = getattr(sink, "videoFrame", None)
            if not callable(getter):
                return False
            frame = getter()
            return bool(frame is not None and frame.isValid())
        except (AttributeError, RuntimeError):
            return False

    def set_fullscreen_media(self, fullscreen: bool) -> None:
        """Switch native Video between framed and true full-output geometry.

        Fullscreen must bypass the browser-reported framed rectangle entirely.
        The proven QVideoWidget is placed at (0, 0) and fills this native page,
        while the page behind it is solid black for Contain letterboxing.
        """

        fullscreen = bool(fullscreen)
        if self._fullscreen_media == fullscreen:
            return
        self._fullscreen_media = fullscreen
        self._resize_video_widget()
        self.update()

    @staticmethod
    def _fit_rect(container_width: int, container_height: int, ratio: float) -> tuple[int, int, int, int]:
        """Center a fixed-aspect rectangle inside the native output page."""

        width = max(1, int(container_width))
        height = max(1, int(container_height))
        if ratio <= 0:
            return (0, 0, width, height)
        if width / height > ratio:
            target_height = height
            target_width = max(1, int(round(target_height * ratio)))
        else:
            target_width = width
            target_height = max(1, int(round(target_width / ratio)))
        return (
            max(0, (width - target_width) // 2),
            max(0, (height - target_height) // 2),
            target_width,
            target_height,
        )

    def _scene_frame_geometry(self) -> tuple[int, int, int, int]:
        """Return the local 16:9 CEF/output canvas rectangle."""

        return self._fit_rect(self.width(), self.height(), 16.0 / 9.0)

    def set_preview_checkerboard(self, enabled: bool) -> None:
        self._preview_checkerboard = self.role == "preview" and bool(enabled)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        # The normal CEF host scales its stable 1280x720 raster with
        # SmoothPixmapTransform.  Media Video paints that same scene raster as
        # a QPixmap behind QVideoWidget, so use the identical scaling hint here
        # to keep CRS text/badges consistent with Bible and Hymn.
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self._fullscreen_media:
            painter.fillRect(self.rect(), QColor("#000000"))
        else:
            painter.fillRect(self.rect(), QColor("#202428"))
            if self._preview_checkerboard:
                paint_preview_checkerboard(painter, self.rect())
            if not self._background_pixmap.isNull():
                # 0.15.1gj: the CEF scene raster is always 16:9.  The native
                # page itself can be much taller/narrower depending on the
                # operator layout, so drawing directly into self.rect()
                # distorted the background whenever Video became active.
                # Paint into the same centered
                # 16:9 canvas used by the CEF scene host instead.
                x, y, width, height = self._scene_frame_geometry()
                painter.drawPixmap(x, y, width, height, self._background_pixmap)
        painter.end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._resize_video_widget()
        self._sync_startup_frame_overlay_geometry()

    def set_background_pixmap(self, pixmap: QPixmap) -> None:
        """Use a renderer snapshot as the native page background."""

        if pixmap is None or pixmap.isNull():
            return
        self._background_pixmap = QPixmap(pixmap)
        self.update()

    def set_media_geometry(self, geometry: dict) -> None:
        """Map the renderer's media rectangle into this native page.

        JavaScript reports CSS-pixel coordinates plus its viewport size. The
        normalized rectangle survives window resizing and keeps the proven
        QVideoWidget aligned with the HTML media opening without stacking the
        two live rendering surfaces.
        """

        try:
            viewport_width = float(geometry.get("viewport_width", 0.0))
            viewport_height = float(geometry.get("viewport_height", 0.0))
            x = float(geometry.get("x", 0.0))
            y = float(geometry.get("y", 0.0))
            width = float(geometry.get("width", 0.0))
            height = float(geometry.get("height", 0.0))
        except (AttributeError, TypeError, ValueError, OverflowError):
            return
        if viewport_width <= 1 or viewport_height <= 1 or width <= 1 or height <= 1:
            return
        left = max(0.0, min(1.0, x / viewport_width))
        top = max(0.0, min(1.0, y / viewport_height))
        right = max(left, min(1.0, (x + width) / viewport_width))
        bottom = max(top, min(1.0, (y + height) / viewport_height))
        if right - left <= 0.001 or bottom - top <= 0.001:
            return
        self._media_rect_normalized = (left, top, right - left, bottom - top)
        self._resize_video_widget()

    def _resize_video_widget(self) -> None:
        if self.width() <= 1 or self.height() <= 1:
            return
        if self._fullscreen_media:
            # Fullscreen means "fill the CRS output stage", not "fill any
            # arbitrary Qt rectangle the operator UI happens to provide".
            # Prefer the role-aware geometry supplied by media_target_geometry
            # (16:9 Preview, or the configured Presentation stage).  Until that
            # arrives, fall back to the fixed 16:9 CEF canvas.
            if self._media_rect_normalized is not None:
                left, top, width, height = self._media_rect_normalized
                x = int(round(left * self.width()))
                y = int(round(top * self.height()))
                target_width = max(1, int(round(width * self.width())))
                target_height = max(1, int(round(height * self.height())))
            else:
                x, y, target_width, target_height = self._scene_frame_geometry()
            self.video_widget.setGeometry(x, y, target_width, target_height)
            self._sync_end_frame_overlay_geometry()
            return
        if self._media_rect_normalized is not None:
            left, top, width, height = self._media_rect_normalized
            x = int(round(left * self.width()))
            y = int(round(top * self.height()))
            target_width = max(1, int(round(width * self.width())))
            target_height = max(1, int(round(height * self.height())))
            x = max(0, min(self.width() - 1, x))
            y = max(0, min(self.height() - 1, y))
            target_width = max(1, min(self.width() - x, target_width))
            target_height = max(1, min(self.height() - y, target_height))
            self.video_widget.setGeometry(x, y, target_width, target_height)
            self._sync_end_frame_overlay_geometry()
            return

        # Safe fallback used until the renderer reports its exact media box.
        available_width = max(1, int(self.width() * 0.86))
        available_height = max(1, int(self.height() * 0.78))
        panel_ratio = 16.0 / 9.0
        if available_width / available_height > panel_ratio:
            target_height = available_height
            target_width = max(1, int(round(target_height * panel_ratio)))
        else:
            target_width = available_width
            target_height = max(1, int(round(target_width / panel_ratio)))
        x = max(0, (self.width() - target_width) // 2)
        y = max(0, (self.height() - target_height) // 2)
        self.video_widget.setGeometry(x, y, target_width, target_height)
        self._sync_end_frame_overlay_geometry()

    def set_startup_frame(self, pixmap: QPixmap) -> None:
        """Cover scene -> Video startup with the exact outgoing local frame."""

        if pixmap is None or pixmap.isNull():
            self._startup_cover_armed = False
            self._startup_cover_can_release = False
            self._startup_cover_video_rect = False
            self._startup_frame_overlay.clear_frame()
            return
        self._startup_cover_video_rect = False
        self._startup_frame_overlay.set_aspect_mode(Qt.AspectRatioMode.KeepAspectRatio)
        self._startup_frame_overlay.set_frame(pixmap)
        self._sync_startup_frame_overlay_geometry()
        self._startup_frame_overlay.show()
        self._startup_frame_overlay.raise_()
        self._startup_cover_armed = True
        self._startup_cover_can_release = False

    def _current_video_frame_pixmap(self) -> QPixmap:
        """Return the currently displayed native frame without continuous copying.

        QVideoSink keeps the latest decoded QVideoFrame. Reading it only at the
        instant of a direct source swap avoids the cost of converting every
        playback frame while still giving the handoff overlay the true outgoing
        picture. At EOF the cached hold frame is the authoritative fallback.
        """

        if self._paused_frame_overlay.isVisible() and self._paused_frame_overlay.has_frame:
            return self._paused_frame_overlay.frame_pixmap()
        if self._end_frame_overlay.isVisible() and self._end_frame_overlay.has_frame:
            return self._end_frame_overlay.frame_pixmap()
        sink = self._video_sink
        if sink is None:
            return QPixmap()
        try:
            getter = getattr(sink, "videoFrame", None)
            if not callable(getter):
                return QPixmap()
            frame = getter()
            if frame is None or not frame.isValid():
                return QPixmap()
            image = frame.toImage()
        except (AttributeError, RuntimeError):
            return QPixmap()
        if image is None or image.isNull():
            return QPixmap()
        return QPixmap.fromImage(image)

    def hold_current_frame_for_source_swap(self) -> bool:
        """Hold the outgoing Video until the replacement has a valid frame.

        Direct Video -> Video does not emit activeChanged, so the normal
        scene-to-video CEF startup cover is not armed. Capture the current
        QVideoSink frame once, place it over the existing media rectangle, then
        let the normal loading/frame guards release it at the replacement's
        first valid playing frame.
        """

        pixmap = self._current_video_frame_pixmap()
        if pixmap.isNull():
            return False
        self._startup_cover_video_rect = True
        try:
            aspect_mode = self.video_widget.aspectRatioMode()
        except (AttributeError, RuntimeError):
            aspect_mode = Qt.AspectRatioMode.KeepAspectRatio
        self._startup_frame_overlay.set_aspect_mode(aspect_mode)
        self._startup_frame_overlay.set_frame(pixmap)
        self._sync_startup_frame_overlay_geometry()
        self._startup_frame_overlay.show()
        self._startup_frame_overlay.raise_()
        # Presentation is a separate top-level window.  On some Qt/Linux
        # compositors, hide() on QVideoWidget can become visible one or two
        # frames before the newly-shown sibling overlay reaches the window's
        # backing store.  Paint the held frame synchronously before sync_now()
        # hides the native surface, so Video -> Video never exposes the Media
        # backdrop merely because the cover's first update was still queued.
        # This is paint ordering only; it does not add a handoff/autoplay delay.
        self._startup_frame_overlay.repaint()
        self._startup_cover_armed = True
        self._startup_cover_can_release = False
        return True

    def hold_current_frame_for_scene_exit(self) -> bool:
        """Freeze the outgoing native Video while CEF prepares its destination."""

        pixmap = self._current_video_frame_pixmap()
        if pixmap.isNull():
            self._scene_exit_hold_armed = False
            return False
        self._startup_cover_video_rect = True
        try:
            aspect_mode = self.video_widget.aspectRatioMode()
        except (AttributeError, RuntimeError):
            aspect_mode = Qt.AspectRatioMode.KeepAspectRatio
        self._startup_frame_overlay.set_aspect_mode(aspect_mode)
        self._startup_frame_overlay.set_frame(pixmap)
        self._sync_startup_frame_overlay_geometry()
        self._startup_frame_overlay.show()
        self._startup_frame_overlay.raise_()
        self._startup_frame_overlay.repaint()
        self._startup_cover_armed = True
        self._startup_cover_can_release = False
        self._scene_exit_hold_armed = True
        return True

    def finish_scene_exit_hold(self) -> None:
        self._scene_exit_hold_armed = False
        self._release_startup_frame(clear=True)
        self._hide_end_frame_overlay(clear=True)
        self._paused_frame_overlay.clear_frame()

    def _release_startup_frame(self, *, clear: bool = True) -> None:
        self._startup_cover_armed = False
        self._startup_cover_can_release = False
        self._startup_cover_video_rect = False
        self._scene_exit_hold_armed = False
        if clear:
            self._startup_frame_overlay.clear_frame()
        else:
            self._startup_frame_overlay.hide()

    def _sync_startup_frame_overlay_geometry(self) -> None:
        try:
            target = self.video_widget.geometry() if self._startup_cover_video_rect else self.rect()
            self._startup_frame_overlay.setGeometry(target)
        except RuntimeError:
            pass

    def _sync_end_frame_overlay_geometry(self) -> None:
        try:
            self._end_frame_overlay.setGeometry(self.video_widget.geometry())
            self._paused_frame_overlay.setGeometry(self.video_widget.geometry())
            if self._startup_cover_armed and self._startup_cover_video_rect:
                self._startup_frame_overlay.setGeometry(self.video_widget.geometry())
        except RuntimeError:
            pass

    def _hide_end_frame_overlay(self, *, clear: bool = False) -> None:
        if clear:
            self._end_frame_overlay.clear_frame()
        else:
            self._end_frame_overlay.hide()
        # QVideoWidget is the normal playback surface. Restore it before any
        # Restart/Play/seek after an EOF hold-frame was displayed, except while
        # a different-source swap is intentionally keeping the native surface
        # hidden to suppress a stale previous-source frame.
        if not self._source_swap_video_hidden and not self._paused_frame_overlay.isVisible():
            self.video_widget.show()

    def _show_end_frame_overlay(self) -> None:
        if not self._end_frame_overlay.has_frame:
            return
        self._sync_end_frame_overlay_geometry()
        # Some platform multimedia backends use a native video surface that can
        # remain visually above sibling widgets. Hide it entirely at EOF rather
        # than relying only on z-order, then paint the cached final frame.
        self.video_widget.hide()
        self._end_frame_overlay.show()
        self._end_frame_overlay.raise_()

    def _paused_frame_matches(self, frame) -> bool:
        snapshot = self.state.snapshot()
        if (not self._active or self._startup_source_loading
                or str(snapshot.get("video_url", "")) != self._source_url
                or str(snapshot.get("announcement_playback_state", "")) not in {"paused", "stopped", "ended"}
                or self.player.mediaStatus() in {
                    QMediaPlayer.MediaStatus.NoMedia, QMediaPlayer.MediaStatus.LoadingMedia,
                    QMediaPlayer.MediaStatus.InvalidMedia,
                }):
            return False
        duration = max(float(self.player.duration()) / 1000.0,
                       float(snapshot.get("announcement_duration", 0.0)))
        target_ms = int(round(self._target_position(snapshot, time.time(), duration) * 1000))
        if duration > 0 and target_ms >= int(round(duration * 1000)):
            target_ms = max(0, int(round(duration * 1000)) - 50)
        timestamp = int(frame.startTime())
        frame_ms = timestamp / 1000.0 if timestamp >= 0 else float(self.player.position())
        return abs(frame_ms - target_ms) <= 180

    def _update_paused_frame(self, frame) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            return
        try:
            if not self._paused_frame_matches(frame):
                return
            image = frame.toImage()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        if image is None or image.isNull():
            return
        self._paused_frame_overlay.set_frame(QPixmap.fromImage(image))
        self._show_paused_frame()

    def _show_paused_frame(self) -> None:
        if not self._paused_frame_overlay.has_frame:
            return
        self._sync_end_frame_overlay_geometry()
        self.video_widget.hide()
        self._paused_frame_overlay.show()
        self._paused_frame_overlay.raise_()

    def _sync_paused_frame(self, playback_state: str) -> None:
        if playback_state in {"paused", "stopped"}:
            self._show_paused_frame()
        else:
            self._paused_frame_overlay.clear_frame()

    def _presentation_startup_frame_ready(self, frame) -> bool:
        """Keep initial zero-position frames hidden while joining shared playback."""
        if not self._presentation_initial_frame_pending:
            return True
        if self._startup_source_loading or self._presentation_initial_seek_pending:
            return False
        snapshot = self.state.snapshot()
        if not self._active or str(snapshot.get("video_url", "")) != self._source_url:
            return False
        duration = max(
            float(self.player.duration()) / 1000.0,
            float(snapshot.get("announcement_duration", 0.0)),
        )
        target_ms = int(round(self._target_position(snapshot, time.time(), duration) * 1000))
        if duration > 0 and (
            str(snapshot.get("announcement_playback_state", "")) == "ended"
            or target_ms >= int(round(duration * 1000))
        ):
            target_ms = max(0, int(round(duration * 1000)) - 50)
        try:
            timestamp_us = int(frame.startTime())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            timestamp_us = -1
        # Some backends supply no frame timestamp (-1). In that case the player
        # position is the available fallback, with weaker frame-level certainty.
        frame_ms = timestamp_us / 1000.0 if timestamp_us >= 0 else float(self.player.position())
        difference = abs(frame_ms - target_ms)
        if duration > 0 and bool(snapshot.get("video_loop", False)):
            period_ms = duration * 1000.0
            difference %= period_ms
            difference = min(difference, period_ms - difference)
        if difference > 180:
            return False
        if (
            str(snapshot.get("announcement_playback_state", "")) == "playing"
            and self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState
        ):
            return False
        self._presentation_initial_frame_pending = False
        return True

    def _video_frame_changed(self, frame) -> None:
        """Release startup cover, then cache local frames near EOF."""

        try:
            if not frame.isValid():
                return
        except (AttributeError, RuntimeError):
            return

        self._trace_preview_tick("frame", 0.25)
        presentation_join = self._presentation_initial_frame_pending
        if not self._presentation_startup_frame_ready(frame):
            return

        # A different-source swap keeps the native QVideoWidget physically
        # hidden.  Do not reveal it for frames delivered while the replacement
        # source is still loading or before QMediaPlayer has actually entered
        # the Playing state.  The requested 60 ms grace period still delays
        # only autoplay; this visibility rule simply follows the real player
        # state and adds no separate timing window.
        if self._source_swap_video_hidden:
            if self._startup_source_loading:
                return
            try:
                if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                    # A paused/stopped/ended join can reveal its verified frame
                    # without starting transport merely to satisfy visibility.
                    shared_state = str(self.state.snapshot().get("announcement_playback_state", ""))
                    if (shared_state not in {"paused", "stopped", "ended"}
                            or (not presentation_join and not self._paused_frame_matches(frame))):
                        return
            except (AttributeError, RuntimeError):
                return
            self._source_swap_video_hidden = False
            self.video_widget.show()

        # The first valid frame from the selected source is the exact point at
        # which the native surface can replace the outgoing CEF raster without
        # exposing QVideoWidget's black initialization frame.
        if self._startup_cover_armed and self._startup_cover_can_release:
            # During a real source change Qt Multimedia can briefly deliver a
            # valid frame that still belongs to the previous file.  The new
            # source is not eligible to uncover QVideoWidget until its media
            # status has advanced beyond LoadingMedia.
            if self._startup_source_loading:
                return
            self._release_startup_frame(clear=True)

        if not self._active:
            return
        self._update_paused_frame(frame)
        try:
            duration_ms = int(self.player.duration())
            position_ms = int(self.player.position())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        if duration_ms <= 0 or position_ms < max(0, duration_ms - 1500):
            return
        snapshot = self.state.snapshot()
        if bool(snapshot.get("video_loop", False)):
            return
        try:
            image = frame.toImage()
        except (AttributeError, RuntimeError):
            return
        if image is None or image.isNull():
            return
        self._end_frame_overlay.set_frame(QPixmap.fromImage(image))

    def end_frame_pixmap(self) -> QPixmap:
        """Return a copy of the most recent near-EOF decoded frame."""

        if not self._end_frame_overlay.has_frame:
            return QPixmap()
        return self._end_frame_overlay.frame_pixmap()

    def seed_end_frame(self, pixmap: QPixmap) -> None:
        """Seed EOF hold-frame state from another synchronized video output."""

        if pixmap is None or pixmap.isNull():
            return
        self._end_frame_overlay.set_frame(pixmap)
        snapshot = self.state.snapshot()
        if self._active and str(snapshot.get("announcement_playback_state", "")) == "ended":
            self._show_end_frame_overlay()

    def _refresh_audio_capture(self):
        if self._audio_receiver is not None:
            snapshot = self.state.snapshot()
            self._audio_receiver.enable(
                self._active and not self._startup_source_loading
                and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and self._source_url == str(snapshot.get("video_url", ""))
            )

    def _prepare_audio_seek(self, position_ms):
        if self._audio_receiver is not None:
            self._audio_receiver.seek(position_ms)

    def _audio_playback_changed(self, value):
        self._refresh_audio_capture()
        if value != QMediaPlayer.PlaybackState.PlayingState and self._pcm_output:
            self._pcm_output.flush("video")

    def _audio_capture_error(self, message):
        self.errorMessage.emit(message)
        self.player.pause()

    def shutdown(self) -> None:
        if self._audio_receiver:
            self._audio_receiver.enable(False)
        if self._pcm_output:
            self._pcm_output.flush("video")
        self._paused_frame_overlay.clear_frame()
        self.sync_timer.stop()
        self._hide_end_frame_overlay(clear=True)
        self._release_startup_frame(clear=True)
        self.player.stop()
        self.player.setSource(QUrl())

    def sync_presentation_audio(self) -> None:
        """Apply the shared live volume/mute without disturbing transport."""
        if self.role == "presentation":
            self._apply_presentation_audio()

    @staticmethod
    def _bounded_percent(value: object, fallback: int = 100) -> int:
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = int(fallback)
        return max(0, min(100, number))

    @staticmethod
    def _quick_adjusted_linear_volume(
        base_percent: int, effective_percent: int
    ) -> float:
        """Return the common linear gain used by Presentation and OBS."""

        return max(0, min(100, int(effective_percent))) / 100.0

    def _apply_presentation_audio(self, snapshot: dict | None = None) -> None:
        if self._pcm_output is None:
            return
        snapshot = snapshot or self.state.snapshot()
        base_volume = self._bounded_percent(
            snapshot.get("video_output_volume", 100), 100
        )
        effective_volume = max(
            0,
            min(100, base_volume),
        )
        muted = bool(snapshot.get("video_muted", False))
        self._pcm_output.set_gain(
            0.0 if muted else self._quick_adjusted_linear_volume(base_volume, effective_volume)
        )

    def _set_active(self, active: bool) -> None:
        active = bool(active)
        if self._active == active:
            return
        self._active = active
        self._refresh_audio_capture()
        if not active:
            self._paused_frame_overlay.clear_frame()
            if not self._scene_exit_hold_armed:
                self._hide_end_frame_overlay(clear=True)
                self._release_startup_frame(clear=True)
            self._source_autoplay_delay_timer.stop()
            self._source_autoplay_delay_pending = False
            self.player.pause()
        self.activeChanged.emit(active)

    def _local_path_for_url(self, media_url: str) -> Path | None:
        path = unquote(urlsplit(str(media_url)).path)
        prefix = "/user-assets/"
        if not path.startswith(prefix):
            return None
        relative = path[len(prefix):].lstrip("/")
        candidate = (self.media_root / relative).resolve()
        try:
            candidate.relative_to(self.media_root)
        except ValueError:
            return None
        return candidate if candidate.is_file() else None

    def _set_source(self, source_url: str) -> bool:
        source_url = str(source_url or "")
        if source_url == self._source_url and self._source_path is not None:
            # Both roles must wait for actual load completion. Clearing this
            # from Preview's periodic same-source tick could consume its only
            # initial seek before loading, leaving the outgoing cover visible.
            self._startup_cover_can_release = True
            return True
        source_path = self._local_path_for_url(source_url)
        if source_path is None:
            if source_url and source_url != self._last_missing_source:
                self._last_missing_source = source_url
                self.errorMessage.emit(
                    f"Native {self.role} video source is unavailable: {source_url}"
                )
            return False
        self._last_missing_source = ""
        if self._audio_receiver:
            self._audio_receiver.enable(False)
        self._source_url = source_url
        self._source_path = source_path
        self._last_playback_revision = -1
        self._presentation_initial_seek_pending = True
        self._presentation_initial_frame_pending = True
        self._last_reported_metadata = None
        self._paused_frame_overlay.clear_frame()
        self._hide_end_frame_overlay(clear=True)
        # A different-source swap can leave QVideoWidget's native surface
        # showing one decoded frame from the previous file even after setSource.
        # Hide the native surface itself until the first replacement frame that
        # arrives after loading + autoplay release.  The CEF backdrop/startup
        # cover remains visible underneath while the widget is hidden.
        self._source_swap_video_hidden = True
        self.video_widget.hide()
        # The native widget is selected before the source is assigned by the
        # caller's state transition, preserving the visible-before-load rule.
        self._startup_source_loading = True
        self._startup_cover_can_release = True
        self._source_autoplay_delay_timer.stop()
        self._source_autoplay_delay_pending = True
        self._prepare_audio_seek(0)
        self.player.setSource(QUrl.fromLocalFile(str(source_path)))
        return True

    def _finish_source_autoplay_delay(self) -> None:
        """Allow the newly loaded source to autoplay after its short grace period."""
        if not self._source_autoplay_delay_pending:
            return
        self._source_autoplay_delay_pending = False
        self.sync_now()

    @staticmethod
    def _target_position(snapshot: dict, now: float, duration: float) -> float:
        target = max(0.0, float(snapshot.get("announcement_playback_position", 0.0)))
        playback_state = str(snapshot.get("announcement_playback_state", "stopped"))
        if playback_state == "playing":
            updated_at = float(snapshot.get("announcement_playback_updated_at", now))
            target += max(0.0, now - updated_at)
        if duration > 0:
            if bool(snapshot.get("video_loop", False)) and playback_state == "playing":
                target %= duration
            else:
                target = min(target, duration)
        return target

    def _apply_fit(self, fit: str) -> None:
        mode = {
            "cover": Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            "stretch": Qt.AspectRatioMode.IgnoreAspectRatio,
        }.get(str(fit), Qt.AspectRatioMode.KeepAspectRatio)
        if self.video_widget.aspectRatioMode() != mode:
            self.video_widget.setAspectRatioMode(mode)
        self._end_frame_overlay.set_aspect_mode(mode)
        self._paused_frame_overlay.set_aspect_mode(mode)

    def _apply_loop(self, loop: bool) -> None:
        loops = QMediaPlayer.Loops.Infinite if loop else QMediaPlayer.Loops.Once
        if self.player.loops() != loops:
            self.player.setLoops(loops)

    def _enforce_preview_silence(self) -> None:
        """Preview is video-only and must never own a local audio sink.

        The constructor already starts Preview with ``setAudioOutput(None)``.
        Reassert that contract during runtime sync too so a backend/source
        reconfiguration cannot leave Preview audible while Presentation owns
        the local program audio.
        """
        if self.role != "preview":
            return
        try:
            if self.player.audioOutput() is not None:
                print("[CRS VIDEO] PREVIEW_AUDIO_GUARD detached unexpected audio sink")
                self.player.setAudioOutput(None)
        except (AttributeError, RuntimeError):
            # Older/minimal Qt bindings may not expose audioOutput(); setting
            # None is still the authoritative Preview-silence operation.
            self.player.setAudioOutput(None)

    def trace_preview_event(self, event: str, **fields) -> None:
        """Opt-in numeric Preview diagnostics; no media paths or content."""
        if not self._preview_trace_enabled:
            return
        elapsed = time.monotonic() - self._preview_trace_started
        values = " ".join(f"{key}={value}" for key, value in fields.items())
        print(f"[CRS PREVIEW TRACE] t={elapsed:.3f} event={event} {values}", flush=True)

    def _trace_preview_tick(self, kind: str, threshold: float) -> None:
        if not self._preview_trace_enabled:
            return
        now = time.monotonic()
        previous = self._preview_trace_ticks.get(kind)
        self._preview_trace_ticks[kind] = now
        if previous is not None and now - previous > threshold:
            self.trace_preview_event(
                kind + "_gap", milliseconds=round((now - previous) * 1000),
                active=int(self._active), position_ms=int(self.player.position()),
            )

    def _note_native_sync_tick(self) -> None:
        """Let queued player-position updates catch up after a UI stall."""
        now = time.monotonic()
        previous = self._native_sync_seen_at
        self._native_sync_seen_at = now
        if previous is not None and now - previous >= 0.15:
            self._native_recovery_until = now + 0.35
            self._preview_drift_since = None

    def _allow_native_position_correction(
        self, *, force: bool, drift_ms: int, tolerance_ms: int, playing: bool = True,
    ) -> bool:
        """Avoid decoder/audio flushes for transient local clock differences.

        Both local roles allow queued position updates to settle after UI
        stalls. Small playing drift must persist for 350 ms; automatic seeks
        remain bounded to one per second. Explicit transport revisions and
        paused positioning bypass these automatic-recovery guards.
        """
        if not force and abs(drift_ms) <= tolerance_ms:
            self._preview_drift_since = None
            return False
        now = time.monotonic()
        if force or not playing:
            self._preview_drift_since = None
            self._last_preview_seek_at = now
            return True
        if now < self._native_recovery_until:
            self._preview_drift_since = None
            return False
        if abs(drift_ms) <= 1000:
            if self._preview_drift_since is None:
                self._preview_drift_since = now
                return False
            if now - self._preview_drift_since < 0.35:
                return False
        if now - self._last_preview_seek_at < 1.0:
            return False
        self._preview_drift_since = None
        self._last_preview_seek_at = now
        return True

    def sync_now(self) -> None:
        self._note_native_sync_tick()
        self._trace_preview_tick("sync", 0.15)
        self._enforce_preview_silence()
        snapshot = self.state.snapshot()
        active = bool(
            str(snapshot.get("content_type", "")) == "announcement"
            and str(snapshot.get("media_kind", "")).casefold() == "video"
            and snapshot.get("video_url")
            and not snapshot.get("idle", False)
            and not snapshot.get("transparent_blank", False)
        )
        source_url = str(snapshot.get("video_url", ""))
        if active:
            # Set Fullscreen/Framed geometry before activeChanged switches the
            # output stack, so the first visible native frame already uses the
            # correct page bounds and backdrop behavior.
            self.set_fullscreen_media(
                str(snapshot.get("video_mode", "fullscreen")) == "fullscreen"
                or (self.role == "presentation"
                    and snapshot.get("presentation_card_size") == "fullscreen")
            )
            # If Video is already the active local page and the queue takes a
            # different Video, preserve the exact outgoing native frame before
            # hiding QVideoWidget. Scene -> Video uses the separate CEF startup
            # cover in RasterVideoBackdropController; arming an old video frame
            # after leaving Video would recreate the stale-source regression.
            if source_url and source_url != self._source_url:
                if self._active:
                    self.hold_current_frame_for_source_swap()
                # Hide QVideoWidget *before* activeChanged/setSource can expose a
                # stale platform/native-surface frame from the previous file.
                self._source_swap_video_hidden = True
                self.video_widget.hide()
        elif self._active:
            # Video is yielding ownership to a CEF-backed destination. Freeze
            # the current native picture before _set_active(False) pauses the
            # player; the backdrop controller releases it only when CEF is ready.
            self.hold_current_frame_for_scene_exit()
        self._set_active(active)
        if not active:
            return

        if not self._set_source(source_url):
            self.player.pause()
            self._enforce_preview_silence()
            return
        self._enforce_preview_silence()

        self._apply_fit(str(snapshot.get("video_fit", "contain")))
        self._apply_loop(bool(snapshot.get("video_loop", False)))
        if self._pcm_output is not None:
            self._apply_presentation_audio(snapshot)
            self._refresh_audio_capture()

        # QMediaPlayer does not guarantee that durationChanged is emitted after
        # the Preview output becomes transport-active on every backend. Polling
        # the already-loaded duration here gives OutputState one reliable source
        # of duration metadata. The state method is idempotent, while the local
        # signature avoids taking the lock every 50 ms after it has been sent.
        self._report_duration_if_available(snapshot)

        now = time.time()
        duration = max(
            float(self.player.duration()) / 1000.0,
            float(snapshot.get("announcement_duration", 0.0)),
        )
        target = self._target_position(snapshot, now, duration)
        target_ms = max(0, int(round(target * 1000)))
        playback_state = str(snapshot.get("announcement_playback_state", "stopped"))
        self._sync_paused_frame(playback_state)
        if playback_state == "ended":
            self._show_end_frame_overlay()
        else:
            self._hide_end_frame_overlay()
        playback_revision = int(snapshot.get("announcement_playback_revision", 0))
        starts_at = float(snapshot.get("announcement_playback_updated_at", 0.0))
        waiting_for_shared_start = playback_state == "playing" and now < starts_at
        force = playback_revision != self._last_playback_revision
        current_ms = max(0, int(self.player.position()))
        tolerance_ms = 120 if playback_state == "playing" else 80

        # Some Qt Multimedia backends clear the QVideoWidget at EndOfMedia.
        # Keep the shared logical position at the true duration for the operator
        # controls, but render a frame just before EOF so the last picture stays
        # visible until Restart/Play/Stop or another scene is taken.
        visual_target_ms = target_ms
        if duration > 0 and (playback_state == "ended" or (
            playback_state == "paused" and target_ms >= int(round(duration * 1000))
        )):
            visual_target_ms = max(0, int(round(duration * 1000)) - 50)

        if self._startup_source_loading:
            self.player.pause()
            return
        initial_seek = self._presentation_initial_seek_pending
        if self._allow_native_position_correction(
            force=force or initial_seek, drift_ms=current_ms - visual_target_ms,
            tolerance_ms=tolerance_ms, playing=playback_state == "playing",
        ):
            self.trace_preview_event("seek", current_ms=current_ms, target_ms=visual_target_ms, revision=playback_revision, forced=int(force))
            self._prepare_audio_seek(visual_target_ms)
            # Clear before setPosition: a backend may emit a frame synchronously.
            self._presentation_initial_seek_pending = False
            self.player.setPosition(visual_target_ms)

        if waiting_for_shared_start:
            self.player.pause()
        elif playback_state == "playing":
            if (
                duration > 0
                and not bool(snapshot.get("video_loop", False))
                and target >= duration - 0.04
            ):
                self.player.pause()
                if self.report_transport:
                    self.state.mark_announcement_ended(playback_revision, duration)
            elif self._source_autoplay_delay_pending:
                # Delay only the initial autoplay call for a replacement source.
                # Wait until Qt has finished loading that source, then give the
                # native video surface 60 ms before play(). Presentation also
                # keeps its startup cover until an aligned frame arrives.
                self.player.pause()
                if (
                    not self._startup_source_loading
                    and not self._source_autoplay_delay_timer.isActive()
                ):
                    self._source_autoplay_delay_timer.start()
            elif self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.player.play()
        else:
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.player.pause()
            if playback_state == "stopped" and visual_target_ms != 0:
                self._prepare_audio_seek(0)
                self.player.setPosition(0)

        self._last_playback_revision = playback_revision

    def _report_duration_if_available(self, snapshot: dict | None = None) -> None:
        if not self.report_transport or not self._active:
            return
        duration_ms = int(self.player.duration())
        if duration_ms <= 0:
            return
        snapshot = snapshot or self.state.snapshot()
        revision = int(snapshot.get("announcement_playback_revision", 0))
        signature = (revision, duration_ms)
        if signature == self._last_reported_metadata:
            return
        if self.state.report_announcement_metadata(revision, float(duration_ms) / 1000.0):
            self._last_reported_metadata = signature

    def _duration_changed(self, duration_ms: int) -> None:
        if duration_ms <= 0:
            return
        # Use the same guarded path as the periodic fallback. This covers both
        # backends that emit durationChanged normally and those that expose the
        # duration only through QMediaPlayer.duration().
        self._report_duration_if_available()

    def _media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        self.trace_preview_event("media_status", value=int(status.value))
        if status in {
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferingMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
            QMediaPlayer.MediaStatus.EndOfMedia,
        }:
            # Frames arriving before this point can still be queued from the
            # previous source on some Qt Multimedia backends.
            self._startup_source_loading = False
        elif status in {
            QMediaPlayer.MediaStatus.NoMedia,
            QMediaPlayer.MediaStatus.LoadingMedia,
        }:
            self._startup_source_loading = True

        self._refresh_audio_capture()
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self._active:
            # Cover a backend-cleared Presentation surface immediately, before
            # the next 50 ms state-sync tick observes the shared ended state.
            self._show_end_frame_overlay()
        if (
            status == QMediaPlayer.MediaStatus.EndOfMedia
            and self.report_transport
            and self._active
        ):
            snapshot = self.state.snapshot()
            if (
                not bool(snapshot.get("video_loop", False))
                and str(snapshot.get("announcement_playback_state", "")) == "playing"
            ):
                self._report_duration_if_available(snapshot)
                duration = max(
                    float(self.player.duration()) / 1000.0,
                    float(snapshot.get("announcement_duration", 0.0)),
                )
                self.state.mark_announcement_ended(
                    int(snapshot.get("announcement_playback_revision", 0)),
                    duration if duration > 0 else float(self.player.position()) / 1000.0,
                )

    def _player_error(self, *_args) -> None:
        message = str(self.player.errorString() or "Unknown Qt Multimedia error")
        key = f"{self._source_url}|{message}"
        if key == self._last_error:
            return
        self._last_error = key
        self.errorMessage.emit(f"Native {self.role} video error: {message}")

class RasterVideoBackdropController(QObject):
    """Coordinate native Video with the persistent local CEF composite.

    CEF OSR gives CRS ordinary Qt-painted pixels.  The current visible owner is
    therefore kept on screen until the incoming owner reports ready: CEF ->
    Video uses the outgoing composite as a startup cover; Video -> CEF keeps the
    paused native page visible until the destination scene/HTML frame is ready.
    """

    def __init__(
        self,
        frame_provider,
        geometry_provider,
        native_video: NativeVideoOutput,
        output_stack,
        renderer_page,
        parent: QObject | None = None,
        *,
        renderer_ready_provider=None,
        renderer_frame_serial_provider=None,
        require_fresh_hidden_video_frame: bool = False,
        outgoing_capture_callback=None,
    ) -> None:
        super().__init__(parent)
        self.frame_provider = frame_provider
        self.geometry_provider = geometry_provider
        self.native_video = native_video
        self.output_stack = output_stack
        self.renderer_page = renderer_page
        self.renderer_ready_provider = renderer_ready_provider
        self.renderer_frame_serial_provider = renderer_frame_serial_provider
        self.require_fresh_hidden_video_frame = bool(require_fresh_hidden_video_frame)
        self.outgoing_capture_callback = outgoing_capture_callback
        self._active = False
        self._renderer_take_pending = False
        self._renderer_take_snapshot: dict = {}
        # Cold-start/new-window Video can become active before the persistent
        # CEF scene has painted the restored/current background. Gate visible
        # native ownership on that exact CEF revision so startup follows the
        # same old-pixels -> ready-pixels handoff rule as normal scene changes.
        self._video_take_pending = False
        self._video_take_snapshot: dict = {}
        # On a hidden/cold Video take, the HTTP render-ready beacon can arrive
        # before the CEF OSR paint carrying that revision has been committed to
        # Qt. Remember the frame serial at the moment the gate is armed and do
        # not reveal native Video until a later CEF frame has reached the host.
        self._video_take_frame_baseline = -1
        self._video_take_requires_fresh_frame = False

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.refresh_timer.setInterval(33)
        self.refresh_timer.timeout.connect(self.refresh)

        # This timer does not define transition timing. It only asks whether the
        # destination has become ready; the handoff happens on the first true
        # readiness check.  The timeout is a failure escape so a dead renderer
        # cannot leave the old Video page stuck forever.
        self.handoff_timer = QTimer(self)
        self.handoff_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.handoff_timer.setInterval(8)
        self.handoff_timer.timeout.connect(self._try_finish_renderer_take)
        self.handoff_timeout = QTimer(self)
        self.handoff_timeout.setSingleShot(True)
        self.handoff_timeout.setInterval(1500)
        self.handoff_timeout.timeout.connect(self._force_finish_renderer_take)

        self.video_take_timer = QTimer(self)
        self.video_take_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.video_take_timer.setInterval(8)
        self.video_take_timer.timeout.connect(self._try_finish_video_take)
        self.video_take_timeout = QTimer(self)
        self.video_take_timeout.setSingleShot(True)
        self.video_take_timeout.setInterval(1500)
        self.video_take_timeout.timeout.connect(self._force_finish_video_take)

        self.native_video.activeChanged.connect(self._active_changed)

    def shutdown(self) -> None:
        self.refresh_timer.stop()
        self.handoff_timer.stop()
        self.handoff_timeout.stop()
        self.video_take_timer.stop()
        self.video_take_timeout.stop()

    def _cancel_video_take(self) -> None:
        self._video_take_pending = False
        self._video_take_snapshot = {}
        self._video_take_frame_baseline = -1
        self._video_take_requires_fresh_frame = False
        self.video_take_timer.stop()
        self.video_take_timeout.stop()

    def _cancel_renderer_take(self) -> None:
        self._renderer_take_pending = False
        self._renderer_take_snapshot = {}
        self.handoff_timer.stop()
        self.handoff_timeout.stop()

    def _snapshot_renderer_ready(self, snapshot: dict) -> bool:
        provider = self.renderer_ready_provider
        if provider is None:
            return True
        try:
            return bool(provider(dict(snapshot)))
        except Exception:
            return False

    def _renderer_ready(self) -> bool:
        return self._snapshot_renderer_ready(self._renderer_take_snapshot)

    def _renderer_frame_serial(self) -> int:
        provider = self.renderer_frame_serial_provider
        if provider is None:
            return -1
        try:
            return int(provider())
        except Exception:
            return -1

    def _video_renderer_frame_committed(self) -> bool:
        # Callers that do not opt into the cold-start framebuffer gate retain
        # the ir readiness-only behavior. Preview enables the stronger check;
        # the always-warm Presentation path intentionally does not.
        if not self._video_take_requires_fresh_frame:
            return True
        baseline = int(self._video_take_frame_baseline)
        if baseline < 0:
            return True
        return self._renderer_frame_serial() > baseline

    def _begin_video_take(self) -> None:
        try:
            snapshot = self.native_video.state.snapshot()
        except Exception:
            snapshot = {}
        self._video_take_pending = True
        self._video_take_snapshot = dict(snapshot)
        self._video_take_frame_baseline = self._renderer_frame_serial()
        # Static CSS backgrounds are fully defined by the synchronous render
        # pass, so the revision-ready beacon is sufficient. Animated scenes and
        # raw Background Images can paint after that first pass, which is where
        # the cold-start race is visible and therefore needs a newer OSR frame.
        self._video_take_requires_fresh_frame = bool(
            self.require_fresh_hidden_video_frame
            and (
                bool(snapshot.get("background_animate", False))
                or str(snapshot.get("background_source", "component")).casefold() == "image"
            )
        )
        # Do not finish immediately merely because the renderer's HTTP beacon
        # is already visible. During cold CEF startup that beacon can outrun the
        # OSR framebuffer by a fraction of a second. Wait for a post-gate frame
        # commit as well; the existing 1.5 s escape still prevents deadlock.
        if (
            self._snapshot_renderer_ready(self._video_take_snapshot)
            and self._video_renderer_frame_committed()
        ):
            self._finish_video_take()
            return
        self.video_take_timer.start()
        self.video_take_timeout.start()

    def _try_finish_video_take(self) -> None:
        if not self._video_take_pending or not self._active:
            return
        try:
            current = self.native_video.state.snapshot()
        except Exception:
            current = self._video_take_snapshot
        if int(current.get("content_revision", -1)) != int(
            self._video_take_snapshot.get("content_revision", -1)
        ):
            self._video_take_snapshot = dict(current)
        if (
            self._snapshot_renderer_ready(self._video_take_snapshot)
            and self._video_renderer_frame_committed()
        ):
            self._finish_video_take()

    def _finish_video_take(self) -> None:
        if not self._video_take_pending or not self._active:
            return
        self._cancel_video_take()

        # Seed both the native page backdrop and its startup cover from the
        # exact current CEF scene. On a cold launch there is no outgoing visible
        # Qt widget to grab, but the persistent CEF framebuffer is authoritative
        # once local_target_ready() confirms this content revision.
        scene_pixmap = QPixmap()
        try:
            image = self.frame_provider()
        except Exception:
            image = None
        if image is not None and not image.isNull():
            scene_pixmap = QPixmap.fromImage(image)
            self.native_video.set_background_pixmap(scene_pixmap)
            self.native_video.set_startup_frame(scene_pixmap)

        self.refresh()
        self.output_stack.setCurrentWidget(self.native_video)
        if self.outgoing_capture_callback is not None:
            try:
                self.outgoing_capture_callback()
            except Exception:
                pass
        self.refresh_timer.start()
        QTimer.singleShot(80, self.refresh)

    def _force_finish_video_take(self) -> None:
        if not self._video_take_pending:
            return
        print("[CRS VIDEO] startup CEF readiness timeout; releasing native Video")
        self._finish_video_take()

    def _begin_renderer_take(self) -> None:
        try:
            snapshot = self.native_video.state.snapshot()
        except Exception:
            snapshot = {}
        self._renderer_take_pending = True
        self._renderer_take_snapshot = dict(snapshot)
        if self._renderer_ready():
            self._finish_renderer_take()
            return
        self.handoff_timer.start()
        self.handoff_timeout.start()

    def _try_finish_renderer_take(self) -> None:
        if not self._renderer_take_pending:
            return
        # If the operator took another item before CEF became ready, follow the
        # newest state instead of releasing onto an obsolete destination.
        try:
            current = self.native_video.state.snapshot()
        except Exception:
            current = self._renderer_take_snapshot
        if int(current.get("content_revision", -1)) != int(
            self._renderer_take_snapshot.get("content_revision", -1)
        ):
            self._renderer_take_snapshot = dict(current)
        if self._renderer_ready():
            self._finish_renderer_take()

    def _finish_renderer_take(self) -> None:
        if not self._renderer_take_pending:
            return
        self._cancel_renderer_take()
        # Change ownership first; only then discard the held native frame. This
        # keeps the handoff old-pixels -> ready-CEF-pixels with no middle layer.
        self.output_stack.setCurrentWidget(self.renderer_page)
        self.native_video.finish_scene_exit_hold()

    def _force_finish_renderer_take(self) -> None:
        if not self._renderer_take_pending:
            return
        print("[CRS VIDEO] CEF handoff readiness timeout; releasing native hold")
        self._finish_renderer_take()

    def _active_changed(self, active: bool) -> None:
        self._active = bool(active)
        if not self._active:
            self._cancel_video_take()
            self.refresh_timer.stop()
            # If native Video never took visible ownership (cold-start gate),
            # the renderer page is already current and there is no outgoing
            # native frame to preserve.
            if self.output_stack.currentWidget() is self.native_video:
                self._begin_renderer_take()
            else:
                self._cancel_renderer_take()
            return

        # A rapid return to Video can happen while the old Video page is still
        # intentionally holding ownership for an unready CEF destination. There
        # is nothing to capture in that case; simply keep native ownership.
        if self._renderer_take_pending and self.output_stack.currentWidget() is self.native_video:
            self._cancel_renderer_take()
            self._cancel_video_take()
            # Keep the already-painted outgoing Video hold in place. sync_now()
            # may be about to select a different Video source; that same held
            # frame can then serve as the startup cover until its first frame.
            self.refresh()
            self.refresh_timer.start()
            return

        self._cancel_renderer_take()
        self._cancel_video_take()

        # Freeze the exact outgoing composite (including shared Custom HTML if
        # present) above QVideoWidget until its first valid decoded frame.
        outgoing = QPixmap()
        try:
            if self.renderer_page.isVisible():
                outgoing = self.renderer_page.grab()
        except RuntimeError:
            outgoing = QPixmap()

        if outgoing.isNull():
            # Cold app startup and a newly-created hidden Presentation have no
            # realized outgoing widget. Do not expose the native page's plain
            # fallback background while CEF is still painting the restored
            # Scene Style. Wait for the exact current CEF revision, then use
            # that framebuffer as the Video startup cover.
            self._begin_video_take()
            return

        self.native_video.set_startup_frame(outgoing)
        self.refresh()
        self.output_stack.setCurrentWidget(self.native_video)
        # If Custom HTML was the outgoing CEF layer, it can be released only
        # after the exact composite above has been captured and native ownership
        # has moved on screen.
        if self.outgoing_capture_callback is not None:
            try:
                self.outgoing_capture_callback()
            except Exception:
                pass
        self.refresh_timer.start()
        QTimer.singleShot(80, self.refresh)

    def refresh(self) -> None:
        if not self._active:
            return
        if not self.native_video.fullscreen_media:
            try:
                image = self.frame_provider()
            except Exception:
                image = None
            if image is not None and not image.isNull():
                self.native_video.set_background_pixmap(QPixmap.fromImage(image))

        # Geometry is required for both framed and fullscreen Video. For
        # fullscreen it defines the same fixed output stage used by CEF, so
        # switching pages cannot visually resize the local canvas.
        try:
            geometry = self.geometry_provider()
        except Exception:
            geometry = None
        if isinstance(geometry, dict):
            self.native_video.set_media_geometry(geometry)

