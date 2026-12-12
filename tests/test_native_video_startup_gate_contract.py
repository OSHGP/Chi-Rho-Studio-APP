from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")

# Cold-start/new hidden-window Video must not expose the native fallback page
# before the exact current standard-CEF revision is ready.
assert "self._video_take_pending = False" in source
assert "self._begin_video_take()" in source
assert "self._snapshot_renderer_ready(self._video_take_snapshot)" in source
assert "self._video_take_frame_baseline = self._renderer_frame_serial()" in source
assert "self._video_renderer_frame_committed()" in source
assert "require_fresh_hidden_video_frame=True" in (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
assert "scene_pixmap = QPixmap.fromImage(image)" in source
assert "self.native_video.set_background_pixmap(scene_pixmap)" in source
assert "self.native_video.set_startup_frame(scene_pixmap)" in source
assert "startup CEF readiness timeout" in source

# Existing mixed-content readiness and the narrow autoplay grace remain present.
assert "CEF handoff readiness timeout" in source
assert "setInterval(60)" in source

print("Native Video startup gate contract tests passed.")
