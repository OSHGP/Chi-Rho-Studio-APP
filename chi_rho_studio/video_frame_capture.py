from __future__ import annotations

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink


def representative_video_frame_ms(
    duration_ms: int,
) -> int:
    """Return an early representative seek position inside a Video."""

    duration = max(0, int(duration_ms))
    if duration <= 0:
        return 0

    latest_useful_ms = max(
        0,
        duration - 50,
    )
    representative_ms = max(
        500,
        min(
            3000,
            int(round(duration * 0.10)),
        ),
    )
    return min(
        latest_useful_ms,
        representative_ms,
    )


class VideoFrameCapture(QObject):
    """Decode one representative Video frame without an audio sink."""

    frameReady = Signal(object)
    invalidMedia = Signal(str)

    def __init__(
        self,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)

        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(None)

        self.sink = QVideoSink(self)
        self.player.setVideoOutput(self.sink)

        self.sink.videoFrameChanged.connect(
            self._video_frame_changed
        )
        self.player.durationChanged.connect(
            self._duration_changed
        )
        self.player.mediaStatusChanged.connect(
            self._media_status_changed
        )

        self._source_url = QUrl()
        self._loaded = False
        self._seek_started = False
        self._target_ms = -1
        self._ready = False

    def start(
        self,
        source_url: QUrl,
    ) -> bool:
        self.stop()

        url = QUrl(source_url)
        if not url.isValid() or url.isEmpty():
            return False

        self._source_url = url
        self._loaded = False
        self._seek_started = False
        self._target_ms = -1
        self._ready = False

        try:
            self.player.setSource(url)
        except (AttributeError, RuntimeError):
            self.stop()
            return False

        return True

    def stop(self) -> None:
        self._loaded = False
        self._seek_started = False
        self._target_ms = -1
        self._ready = False
        self._source_url = QUrl()

        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except (AttributeError, RuntimeError):
            pass

    def _duration_changed(
        self,
        duration_ms: int,
    ) -> None:
        if int(duration_ms) > 0:
            self._prepare_seek()

    def _media_status_changed(
        self,
        status: QMediaPlayer.MediaStatus,
    ) -> None:
        if self._source_url.isEmpty():
            return

        if status in {
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferingMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        }:
            self._loaded = True
            self._prepare_seek()
        elif (
            status
            == QMediaPlayer.MediaStatus.InvalidMedia
        ):
            self.invalidMedia.emit(
                self._source_url.toString()
            )

    def _prepare_seek(self) -> None:
        if (
            not self._loaded
            or self._seek_started
            or self._ready
        ):
            return

        try:
            duration_ms = int(
                self.player.duration()
            )
        except (
            AttributeError,
            RuntimeError,
            TypeError,
            ValueError,
        ):
            return

        if duration_ms <= 0:
            return

        target_ms = representative_video_frame_ms(
            duration_ms
        )

        self._target_ms = target_ms
        self._seek_started = True

        self.player.setPosition(target_ms)

        # Some Qt Multimedia backends do not decode a new
        # QVideoSink frame from a paused seek. Playing with no
        # audio output guarantees decode without opening audio.
        self.player.play()

    def _video_frame_changed(
        self,
        frame,
    ) -> None:
        if (
            not self._loaded
            or not self._seek_started
            or self._ready
        ):
            return

        try:
            if frame is None or not frame.isValid():
                return

            position_ms = max(
                0,
                int(self.player.position()),
            )
            if (
                position_ms + 150
                < max(0, self._target_ms)
            ):
                return

            image = frame.toImage()
        except (
            AttributeError,
            RuntimeError,
            TypeError,
            ValueError,
        ):
            return

        if image is None or image.isNull():
            return

        self._ready = True

        try:
            self.player.pause()
        except (AttributeError, RuntimeError):
            pass

        self.frameReady.emit(
            image.copy()
        )
