"""Contract for source-aware Guest Media filters in Settings."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "chi_rho_studio" / "main_window.py").read_text(
    encoding="utf-8"
)


def section(start_marker: str, end_marker: str) -> str:
    start = SOURCE.index(start_marker)
    end = SOURCE.index(end_marker, start)
    return SOURCE[start:end]


type_key = section(
    "    def _settings_media_type_key(",
    "    def _settings_media_filter_changed(",
)
assert 'str(source).strip().casefold() == "guest"' in type_key
assert 'kind in {"html", "image", "video"}' in type_key
assert 'return f"guest_{kind}"' in type_key
assert 'return "crs_html"' in type_key
assert 'return "html"' in type_key

menu = section(
    "        self.settings_media_type_filter_actions:",
    "        media_filter_menu.aboutToShow.connect(",
)
for kind in ("html", "image", "video"):
    assert f'"guest_{kind}"' in menu

available_kinds = section(
    "    def _settings_media_guest_type_filter_kinds(",
    "    def _settings_media_available_type_filter_actions(",
)
assert "if not self.guest_mode or self.guest_media_library is None" in available_kinds
assert "self.guest_media_library.list_items()" in available_kinds
assert 'guest_kinds.add(f"guest_{kind}")' in available_kinds

available_actions = section(
    "    def _settings_media_available_type_filter_actions(",
    "    def _settings_media_filter_kinds(",
)
assert 'not key.startswith("guest_") or key in guest_kinds' in available_actions

filter_kinds = section(
    "    def _settings_media_filter_kinds(",
    "    def _settings_media_search_query(",
)
assert "self._settings_media_available_type_filter_actions()" in filter_kinds
assert "kinds.update(self._settings_media_guest_type_filter_kinds())" in filter_kinds

refresh_menu = section(
    "    def _refresh_settings_media_filter_menu(",
    "    def _settings_media_type_key(",
)
assert "guest_kinds = self._settings_media_guest_type_filter_kinds()" in refresh_menu
assert 'action.setVisible(key in guest_kinds)' in refresh_menu
assert "available_actions.values()" in refresh_menu

counts = section(
    "    def _refresh_settings_media_counts(",
    "    def _refresh_settings_media_action_states(",
)
assert 'if self.guest_mode:' in counts
assert '"media.library_counts_guest"' in counts
assert '"media.library_counts"' in counts
assert 'count_values["guest_files"] = guest_files' in counts
assert 'if type_key.startswith("guest_")' in counts

for locale_name in ("en-US", "ru-RU"):
    locale = json.loads(
        (ROOT / "locales" / f"{locale_name}.json").read_text(
            encoding="utf-8"
        )
    )
    media = locale["media"]
    for kind in ("html", "image", "video"):
        assert media[f"kind_guest_{kind}"]
        assert media[f"filter_guest_{kind}"]
    assert "Guest files" not in media["library_counts"]
    assert "{guest_files}" in media["library_counts_guest"]
    assert "disappears" in media["guest_library_management_note"].casefold() or (
        "исчезает" in media["guest_library_management_note"].casefold()
    )

# Guest-specific labels belong to Settings only. Queue labels stay generic.
label = section(
    "def media_display_label(",
    "\n\nclass MediaImportDialog",
)
assert '"html": translator.tr("media.kind_html", "HTML")' in label
assert '"guest_html"' not in label

print("Settings Media Guest type filter contract tests passed.")
