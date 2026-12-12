from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
renderer = (ROOT / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")

# Real Preview/Presentation keep the browser-side Video surface transparent
# because native QVideoWidget owns the visible pixels.
assert "body.native-video-output .content-announcement.media-kind-video .announcement-frame" in renderer
assert "background: transparent !important;" in renderer

# Settings Preview has no native video widget, so it must restore a black
# placeholder in that same resolved Media rectangle without showing label text.
assert "body.settings-preview.native-video-output .content-announcement.media-kind-video .announcement-frame" in renderer
assert "background: #000 !important;" in renderer
assert "body.settings-preview.native-video-output .content-announcement.media-kind-video .announcement-frame video" in renderer
assert "visibility: hidden;" in renderer
assert "body.settings-preview .content-announcement.media-kind-image .settings-media-preview" in renderer
assert "font-size: 0;" in renderer

print("Settings media placeholder contract tests passed.")
