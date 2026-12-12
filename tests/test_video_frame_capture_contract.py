from pathlib import Path

from chi_rho_studio.video_frame_capture import (
    representative_video_frame_ms,
)


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT
    / "chi_rho_studio"
    / "video_frame_capture.py"
).read_text(encoding="utf-8")


# Representative positions stay inside short clips, use roughly
# ten percent for normal clips, and cap longer clips at 3 seconds.
assert representative_video_frame_ms(0) == 0
assert representative_video_frame_ms(100) == 50
assert representative_video_frame_ms(1000) == 500
assert representative_video_frame_ms(10000) == 1000
assert representative_video_frame_ms(60000) == 3000


assert "class VideoFrameCapture(QObject):" in source
assert "self.player = QMediaPlayer(self)" in source
assert "self.player.setAudioOutput(None)" in source
assert "self.sink = QVideoSink(self)" in source
assert "self.player.setVideoOutput(self.sink)" in source
assert "videoFrameChanged.connect(" in source

assert "self.player.setPosition(target_ms)" in source
assert "self.player.play()" in source

# Do not accept a buffered frame substantially before the seek target.
assert "position_ms + 150" in source

assert "frame.toImage()" in source
assert "image.copy()" in source
assert "self.player.pause()" in source
assert "self.frameReady.emit(" in source

# The reusable decoder owns no CEF, queue, Media Library, or
# presentation-specific behavior.
assert "Cef" not in source
assert "media_target_geometry" not in source
assert "occurrence" not in source
assert "MediaLibrary" not in source


print("Video frame capture contract tests passed.")
