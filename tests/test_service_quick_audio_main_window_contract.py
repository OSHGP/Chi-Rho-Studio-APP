from pathlib import Path
source=(Path(__file__).resolve().parents[1]/"chi_rho_studio/main_window.py").read_text()
assert "self.state.set_live_media_audio(" in source
assert "window.native_video.sync_presentation_audio()" in source
assert "self.cef_custom_html.sync_presentation_audio_policy()" in source
assert "_current_service_quick_audio_override" not in source
assert "service_quick_muted" not in source
print("PASS: live audio controls use OutputState and both Presentation paths")
