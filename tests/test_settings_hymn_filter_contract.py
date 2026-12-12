from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

DB_SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "hymn_database.py"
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
    "    def _hymn_library_page("
)
page_end = SOURCE.index(
    "    def _settings_hymn_available_hymnals(",
    page_start,
)
page = SOURCE[page_start:page_end]

# Search + CRS hamburger.
assert "self.hymn_library_search = QLineEdit()" in page
assert "self.settings_hymn_filter_button = QToolButton()" in page
assert 'setText("☰")' in page
assert (
    "QToolButton.ToolButtonPopupMode.InstantPopup"
    in page
)

# The filter is by Hymnal, not Host/Guest ownership.
assert (
    "self.settings_hymn_hymnal_filter_actions"
    in page
)
assert (
    "settings_hymn_source_filter_actions"
    not in page
)
assert '"hymns.show_host"' not in page
assert '"hymns.show_guest"' not in page

# All starts checked and owns the child Hymnal checkboxes.
assert (
    "self.settings_hymn_select_all_filter_action"
    in page
)
assert ".setChecked(" in page
assert "True" in page

# Filtering/searching only changes projection; hidden checks survive.
assert (
    "self._settings_hymn_checked_keys"
    in page
)


label_start = SOURCE.index(
    "    def _settings_hymnal_filter_label("
)
label_end = SOURCE.index(
    "    def _settings_hymn_available_hymnals(",
    label_start,
)
label_helper = SOURCE[
    label_start:label_end
]

assert 'limit: int = 30' in label_helper
assert 'return f"{shortened}..."' in label_helper
assert 'shortened.rfind(" ")' in label_helper

helpers_start = SOURCE.index(
    "    def _settings_hymn_available_hymnals("
)
helpers_end = SOURCE.index(
    "    def _settings_hymn_key_from_value(",
    helpers_start,
)
helpers = SOURCE[helpers_start:helpers_end]

assert "database.list_hymnals()" in helpers
assert (
    "def _settings_hymn_selected_hymnals"
    in helpers
)
assert (
    "def _settings_hymn_select_all_filters_toggled"
    in helpers
)
assert (
    "def _settings_hymn_hymnal_filters_changed"
    in helpers
)
assert "action.setChecked(bool(checked))" in helpers
assert "all_checked" in helpers
assert (
    "self._settings_hymnal_filter_label("
    in helpers
)
assert "action.setToolTip(hymnal)" in helpers
assert (
    "hymn_filter_menu.setToolTipsVisible(True)"
    in page
)


refresh_start = SOURCE.index(
    "    def _refresh_settings_hymn_results("
)
refresh_end = SOURCE.index(
    "    def _settings_hymn_visible_keys(",
    refresh_start,
)
refresh = SOURCE[refresh_start:refresh_end]

# Real many-to-many Hymnal membership controls filtering.
assert (
    "selected_hymnals = "
    in refresh
)
assert (
    "database.hymn_ids_for_hymnals("
    in refresh
)
assert "allowed_ids" in refresh

# Host/Guest ownership remains intact and independent of Hymnal filtering.
assert '("host", self.host_hymn_database)' in refresh
assert '("guest", self.guest_hymn_database)' in refresh
assert 'hymn["_hymn_source"] = source' in refresh

# Hidden checked Hymns survive search/Hymnal filtering.
assert "remembered_checked" in refresh
assert (
    "self._settings_hymn_visible_keys()"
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
    "self._settings_hymn_checked_keys"
    in refresh
)
assert "active_checked = remembered_checked" in refresh
assert "active_checked &= visible_keys" not in refresh


assert "def hymn_ids_for_hymnals(" in DB_SOURCE
assert "SELECT DISTINCT hymn_id" in DB_SOURCE
assert "FROM hymn_numbers" in DB_SOURCE


for locale in (EN, RU):
    assert locale["hymns"]["filter_menu"]
    assert locale["hymns"]["show_all"]


print(
    "Settings Hymnal multi-select filter contract tests passed."
)
