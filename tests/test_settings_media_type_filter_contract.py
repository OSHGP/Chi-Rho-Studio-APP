from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

EN = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(
        encoding="utf-8"
    )
)
RU = json.loads(
    (ROOT / "locales" / "ru-RU.json").read_text(
        encoding="utf-8"
    )
)


page_start = SOURCE.index(
    "    def _media_library_page("
)
page_end = SOURCE.index(
    "    @staticmethod\n"
    "    def _settings_media_source_role",
    page_start,
)
page = SOURCE[
    page_start:page_end
]

# Settings Media uses the same compact search + hamburger pattern as
# other CRS library views.
assert (
    "self.settings_media_search = QLineEdit()"
    in page
)
assert (
    '"media.search_placeholder"'
    in page
)
assert (
    "self.settings_media_filter_button = QToolButton()"
    in page
)
assert 'setText("☰")' in page
assert (
    "QToolButton.ToolButtonPopupMode.InstantPopup"
    in page
)
assert (
    "self.settings_media_type_filter_actions"
    in page
)
assert (
    "self.settings_media_select_all_filter_action"
    in page
)
assert (
    "settings_media_type_filter_combo"
    not in page
)

assert (
    "self.settings_media_select_all_filter_action"
    in page
)
assert '"media.filter_all"' in page
assert '"crs_html",' in page
assert '"html",' in page
assert '"image",' in page
assert '"video",' in page

assert '"media.filter_crs_html"' in page
assert '"CRS HTML"' in page

# Transparent Blank is a front Media queue/library choice, not a managed
# Settings Media record, so it must not appear in the Settings filter.
assert '"blank",' not in page

assert (
    "self._settings_media_filter_changed"
    in page
)

# Type filtering is presentation-only. Checkbox ownership survives when a
# checked item is temporarily hidden by another type filter.
assert (
    "self._settings_media_checked_ids: set[str] = set()"
    in page
)


helper_start = SOURCE.index(
    "    def _settings_media_filter_kinds("
)
helper_end = SOURCE.index(
    "    def _settings_media_item_source(",
    helper_start,
)
helper = SOURCE[
    helper_start:helper_end
]

assert (
    "def _settings_media_filter_kinds"
    in helper
)
assert (
    "settings_media_type_filter_actions"
    in helper
)
assert (
    "def _settings_media_search_query"
    in helper
)
assert (
    "def _settings_media_search_strings"
    in helper
)
assert (
    "def _settings_media_crs_html_search_text"
    in helper
)
assert (
    "resolve_html_scene_control_values("
    in helper
)
assert (
    '"crs_scene_values"'
    in helper
)
assert (
    "editable_source_for("
    in helper
)
assert (
    "def _settings_media_type_filters_changed"
    in helper
)
assert (
    "def _settings_media_select_all_filters_toggled"
    in helper
)
assert (
    "def _refresh_settings_media_filter_menu"
    in helper
)
assert "action.setChecked(bool(checked))" in helper
assert "all_checked" in helper
for value in (
    '"crs_html"',
    '"video"',
    '"image"',
    '"html"',
):
    assert value in helper


type_key_start = SOURCE.index(
    "    def _settings_media_type_key("
)
type_key_end = SOURCE.index(
    "    def _settings_media_filter_changed(",
    type_key_start,
)
type_key = SOURCE[
    type_key_start:type_key_end
]

# Editable CRS source and its linked Host Bake remain one operator-facing
# CRS HTML type. A standalone/Guest portable Bake remains ordinary HTML
# because it has no editable CRS source in that workspace.
assert '"crs_scene_manifest"' in type_key
assert 'return "crs_html"' in type_key
assert (
    'str(source).strip().casefold() == "host"'
    in type_key
)
assert "editable_source_for(" in type_key
assert (
    'media.get("crs_scene_bake")'
    not in type_key
)
assert 'return "html"' in type_key


refresh_start = SOURCE.index(
    "    def _refresh_settings_media_results("
)
refresh_end = SOURCE.index(
    "    def _refresh_function_button_media_targets(",
    refresh_start,
)
refresh = SOURCE[
    refresh_start:refresh_end
]

# Host and Guest records are combined first, then one visible Media kind
# is projected into the table.
assert (
    "filter_kinds = self._settings_media_filter_kinds()"
    in refresh
)
assert (
    "self._settings_media_type_key("
    in refresh
)
assert (
    "in filter_kinds"
    in refresh
)
assert '"media.kind_crs_html"' in refresh

# Text search combines with type filtering. It searches operator-facing
# identity fields plus effective CRS-managed authoring content.
assert (
    "search_query = self._settings_media_search_query()"
    in refresh
)
assert 'media.get("title", "")' in refresh
assert (
    'media.get('
    in refresh
    and '"original_filename"' in refresh
)
assert (
    "self._settings_media_crs_html_search_text("
    in refresh
)

# Remembered checks are reconciled against the pre-refresh visible rows,
# then pruned only against actual managed-library IDs. Hidden valid rows
# therefore keep their checked state.
assert "remembered_checked" in refresh
assert (
    "self._settings_media_visible_ids("
    in refresh
)
assert (
    "remembered_checked.difference_update("
    in refresh
)
assert (
    "remembered_checked.update("
    in refresh
)
assert (
    "remembered_checked.intersection_update("
    in refresh
)
assert (
    "self._settings_media_checked_ids"
    in refresh
)
assert "checked_ids = remembered_checked" in refresh

# A search/filter-empty result is not reported as an empty Media library.
assert '"media.filter_empty"' in refresh
assert (
    "self._settings_media_filter_kinds()"
    in refresh
)
assert (
    "not self._settings_media_search_query()"
    in refresh
)


# Settings Media Details uses the same operator-facing classification as
# the table/filter, so editable CRS HTML does not revert to plain "HTML"
# when its Details dialog opens.
details_start = SOURCE.index(
    "    def _settings_show_media_details("
)
details_end = SOURCE.index(
    "\n    def ",
    details_start + 8,
)
details = SOURCE[
    details_start:details_end
]
assert (
    "type_key = self._settings_media_type_key("
    in details
)
assert "source_key," in details
assert '"media.kind_crs_html"' in details
assert '"CRS HTML"' in details


# Individual checkbox edits maintain the filter-independent remembered set.
item_changed_start = SOURCE.index(
    "    def _settings_media_table_item_changed("
)
item_changed_end = SOURCE.index(
    "\n    def ",
    item_changed_start + 8,
)
item_changed = SOURCE[
    item_changed_start:item_changed_end
]
assert "item.column() == 0" in item_changed
assert "remembered.add(media_id)" in item_changed
assert "remembered.discard(media_id)" in item_changed
assert (
    "self._settings_media_checked_ids"
    in item_changed
)

# Header check-all uses blocked table signals, so it explicitly maintains
# remembered ownership for the currently visible rows.
check_all_start = SOURCE.index(
    "    def _settings_set_all_media_checks("
)
check_all_end = SOURCE.index(
    "\n    def ",
    check_all_start + 8,
)
check_all = SOURCE[
    check_all_start:check_all_end
]
assert "table.blockSignals(True)" in check_all
assert "remembered.add(media_id)" in check_all
assert "remembered.discard(media_id)" in check_all
assert (
    "self._settings_media_checked_ids"
    in check_all
)

# Existing visible-row behavior remains useful with filtering:
# counts, Remove Selected, and header state derive from actual table rows.
assert (
    "def _refresh_settings_media_counts"
    in SOURCE
)
assert (
    "def _settings_set_all_media_checks"
    in SOURCE
)
assert (
    "def _refresh_settings_media_header_checkbox"
    in SOURCE
)


for locale in (EN, RU):
    assert locale["media"]["filter_empty"]
    assert locale["media"]["search_placeholder"]
    assert locale["media"]["filter_menu"]
    assert locale["media"]["show"]
    assert locale["media"]["filter_all"]
    assert locale["media"]["filter_crs_html"]
    assert locale["media"]["filter_html"]
    assert locale["media"]["kind_crs_html"]
    assert locale["media"]["filter_image"]
    assert locale["media"]["filter_video"]


print(
    "Settings Media type filter contract tests passed."
)
