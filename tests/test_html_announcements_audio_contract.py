from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    load_html_scene_manifest,
)


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = (
    ROOT
    / "manual-tests"
    / "html-announcements-v1"
)


manifest = load_html_scene_manifest(PACKAGE)
assert manifest is not None

global_settings = next(
    control
    for control in manifest["controls"]
    if (
        control.get("type") == "group"
        and control.get("label")
        == "Global Settings"
    )
)

children = {
    control["id"]: control
    for control in global_settings["controls"]
}

music = children["music"]

assert music == {
    "id": "music",
    "type": "audio",
    "label": "Music",
}

# Announcements owns the package label, while CRS owns
# Choose/Clear and all native audio authoring behavior.
assert "default" not in music


html = (
    PACKAGE / "index.html"
).read_text(encoding="utf-8")

assert 'id="music"' in html
assert "function syncMusic()" in html
assert "currentControls.music" in html
assert "music.play()" in html
assert "music.pause()" in html
assert "music.currentTime = 0" in html
assert "music.loop =" in html

print(
    "CRS HTML Announcements audio contract passed."
)

