from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
EN = json.loads((ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
RU = json.loads((ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8"))

assert '("host", media)' in SOURCE
assert '("guest", media)' in SOURCE
assert "self.guest_media_library.list_items()" in SOURCE
assert '"media.guest_media_label"' in SOURCE

# ID and source remain independent, protecting collisions.
assert "def _settings_media_source_role" in SOURCE
assert "def _settings_media_item_source" in SOURCE
assert "name_item.setData(source_role, source)" in SOURCE

# Import/remove still belong to the managed library:
# Guest while Guest is active, Host during ordinary operation.
assert "def _settings_media_managed_source" in SOURCE
assert 'return "guest" if self.guest_media_library is not None else "host"' in SOURCE

remove_block = SOURCE[
    SOURCE.index("    def _settings_remove_media"):
    SOURCE.index("    def ", SOURCE.index("    def _settings_remove_media") + 8)
]
assert "library = self._settings_media_managed_library()" in remove_block

# Details and Relink may target either displayed source.
assert "media_source: str | None = None" in SOURCE
assert "self._settings_media_library_for_source(source_key)" in SOURCE
assert "self._settings_media_visible_ids(source_key)" in SOURCE
assert "preferred_source=source_key" in SOURCE
assert "item_source=source" in SOURCE

relink_block = SOURCE[
    SOURCE.index("    def _settings_relink_media"):
    SOURCE.index("    def _settings_remove_media")
]
assert "source_key = self._selected_settings_media_source()" in relink_block
assert "self._settings_media_library_for_source(source_key)" in relink_block

for locale in (EN, RU):
    assert locale["media"]["guest_media_label"]
    assert locale["media"]["guest_library_management_note"]

print("Guest Media Settings contract tests passed.")
