from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'chi_rho_studio' / 'main_window.py').read_text(encoding='utf-8')
NATIVE = (ROOT / 'chi_rho_studio' / 'native_video.py').read_text(encoding='utf-8')
RENDERER = (ROOT / 'templates' / 'standard_renderer' / 'index.html').read_text(encoding='utf-8')


def test_cold_start_uses_transparent_blank_warmup_before_saved_output():
    assert 'self._startup_output_warmup_pending = True' in MAIN
    assert 'self.state.set_transparent_blank(True)' in MAIN
    assert 'def arm_startup_output_warmup' in MAIN
    assert 'window.arm_startup_output_warmup(1000)' in MAIN
    assert 'self._apply_startup_output()' in MAIN
    assert 'self._startup_obs_autoconnect_pending = True' in MAIN
    assert 'QTimer.singleShot(0, self._connect_obs_after_startup_warmup)' in MAIN
    assert 'window.setWindowOpacity(0.0)' not in MAIN


def test_video_reveal_requires_real_current_native_frame_and_cef_composite():
    assert 'def startup_visual_ready(self, source_url: str = "")' in NATIVE
    assert 'frame.isValid()' in NATIVE
    assert 'self._startup_source_loading or self._source_swap_video_hidden' in NATIVE
    assert 'renderer_ready' in MAIN
    assert 'frame_committed' in MAIN
    assert 'self.preview_native_video.startup_visual_ready' in MAIN


def test_local_renderer_waits_for_scene_and_media_images_before_ready_beacon():
    assert 'function localRenderPendingImages(state)' in RENDERER
    assert 'sceneBackgroundImage' in RENDERER
    assert 'sceneCardImage' in RENDERER
    assert 'resolvedMediaKind(state) === "image"' in RENDERER
    assert 'image.addEventListener("load", imageSettled' in RENDERER
    assert 'timeoutId = setTimeout(publish, 2200)' in RENDERER
