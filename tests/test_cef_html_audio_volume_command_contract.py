from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

python_source = (
    ROOT
    / "chi_rho_studio"
    / "cef_custom_html.py"
).read_text(encoding="utf-8")

helper_source = (
    ROOT
    / "cef_custom_html_runtime"
    / "src"
    / "crs_cef_osr_helper.cpp"
).read_text(encoding="utf-8")


# Python session owns a persistent runtime volume policy.
assert "self._audio_volume = 100" in python_source
assert "def set_audio_volume(" in python_source
assert 'self.send_command(f"volume {self._audio_volume}")' in python_source

# Helper restart/navigation must restore volume just like mute.
assert python_source.count(
    'self.send_command(f"volume {self._audio_volume}")'
) >= 3


# Native helper understands volume commands.
assert 'line.rfind("volume ", 0)' in helper_source
assert "AudioVolumeOnUI" in helper_source

# Current media and newly loaded frames both receive the policy.
assert "ApplyAudioVolumeToFrame" in helper_source
assert "GetFrameIdentifiers" in helper_source
assert "GetFrameByIdentifier" in helper_source
assert "ExecuteJavaScript" in helper_source

on_load_end = helper_source.split(
    "void OnLoadEnd", 1
)[1].split(
    "void OnLoadError", 1
)[0]

assert "ApplyAudioVolumeToFrame(frame)" in on_load_end


print(
    "CEF HTML audio volume command contract tests passed."
)

# Captured Presentation scales the completed PCM once, including WebAudio.
assert 'if (!frame || audio_transport_)' in helper_source
assert 'self.presentation_audio.set_gain(volume / 100.0)' in python_source
