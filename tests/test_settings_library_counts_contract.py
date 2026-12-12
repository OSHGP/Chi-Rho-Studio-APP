from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
EN = json.loads((ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
RU = json.loads((ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8"))

# Backgrounds & Cards gets a count label in the existing legend/footer row.
assert 'self.scene_package_count_label = QLabel("")' in SOURCE
assert "def _refresh_settings_scene_package_counts" in SOURCE
assert '{"background_image", "card_image"}' in SOURCE
assert '{"background", "card"}' in SOURCE
assert "enable_item = table.item(row, 3)" in SOURCE
assert "Qt.CheckState.Checked" in SOURCE
assert '"settings.templates.library_counts"' in SOURCE
assert "Enabled {enabled} | Selected {selected}" in SOURCE
assert "self._refresh_settings_scene_package_counts()" in SOURCE

# Media gets a type breakdown from stable library entry kinds rather than
# translated table text.
assert 'self.settings_media_count_label = QLabel("")' in SOURCE
assert "def _refresh_settings_media_counts" in SOURCE
assert 'type_key == "video"' in SOURCE
assert 'type_key == "image"' in SOURCE
assert 'type_key == "crs_html"' in SOURCE
assert 'type_key == "html"' in SOURCE
assert '"media.library_counts"' in SOURCE
assert "self._refresh_settings_media_counts()" in SOURCE

for locale in (EN, RU):
    assert locale["settings"]["templates"]["library_counts"]
    assert locale["media"]["library_counts"]
    assert "{crs_html}" in locale["media"]["library_counts"]

print("Settings library count contract tests passed.")
