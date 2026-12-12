from __future__ import annotations

import ast
import json
import tempfile
from pathlib import Path

from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.service_plans import queue_digest

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
PLANS = (ROOT / "chi_rho_studio" / "service_plans.py").read_text(encoding="utf-8")


def method(class_name: str, method_name: str) -> str:
    tree = ast.parse(MAIN)
    lines = MAIN.splitlines()
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for child in node.body:
            if isinstance(child, ast.FunctionDef) and child.name == method_name:
                return "\n".join(lines[child.lineno - 1: child.end_lineno])
    raise AssertionError(f"Missing {class_name}.{method_name}")


assert "self.guest_hymn_db: HymnDatabase | None = None" in MAIN
assert 'HymnDatabase(guest_root / "hymns.sqlite")' in MAIN
assert 'hymn_database=guest_hymn_db' in MAIN
assert 'item["_hymn_source"] = "guest"' in MAIN
assert 'item["hymn_id"] = -1' in MAIN

settings_init = method("SettingsDialog", "__init__")
assert 'getattr(parent, "guest_hymn_db", None)' in settings_init
assert "self.host_hymn_database = hymn_database" in settings_init
assert "self.hymn_database = (" in settings_init
settings_page = method("SettingsDialog", "_hymn_library_page")
assert "guest_library_management_note" in settings_page

refresh = method("MainWindow", "_refresh_hymn_results")
assert '("host", self.hymn_db)' in refresh
assert '("guest", self.guest_hymn_db)' in refresh
assert "list_item.setData(Qt.UserRole, key)" in refresh
assert "guest_hymn_label" in refresh

selected = method("MainWindow", "_selected_hymn_queue_item")
assert "self._selected_hymn_key()" in selected
assert '"_hymn_source"' in selected

loaded = method("MainWindow", "_load_hymn_queue_item_into_editor")
assert "preferred_key=hymn_key" in loaded
assert "self._selected_hymn_key() == hymn_key" in loaded

normalize = method("MainWindow", "_normalize_loaded_queue_item")
assert "self._hymn_database_for_source(" in normalize

restore = method("MainWindow", "_restore_host_session_after_guest")
assert restore.count("self._refresh_hymn_results()") >= 2

assert 'item.pop("_hymn_source", None)' in PLANS
plain = {
    "type": "hymn",
    "hymn_id": 1,
    "reference": "Shared Title",
    "verses": [{"verse": 1, "text": "Captured lyrics"}],
}
runtime = dict(plain)
runtime["_hymn_source"] = "guest"
assert queue_digest([plain]) == queue_digest([runtime])

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    host = HymnDatabase(root / "host-hymns.sqlite")
    guest = HymnDatabase(root / "guest-hymns.sqlite")

    host_id = host.save(
        {
            "title": "Host Shared Title",
            "sections": [{"label": "Verse 1", "text": "Host words"}],
        }
    )
    guest_id = guest.save(
        {
            "title": "Guest Shared Title",
            "sections": [{"label": "Verse 1", "text": "Guest words"}],
        }
    )

    assert host_id == 1
    assert guest_id == 1
    assert host.get(1)["title"] == "Host Shared Title"
    assert guest.get(1)["title"] == "Guest Shared Title"

for locale_path in (
    ROOT / "locales" / "en-US.json",
    ROOT / "locales" / "ru-RU.json",
):
    locale = json.loads(locale_path.read_text(encoding="utf-8"))
    assert locale["hymns"]["guest_hymn_label"] == "{title} [Guest]"
    assert locale["hymns"]["guest_library_management_note"]

print("Guest Hymn isolation contract tests passed.")

# Front-end Hymn library remains compact while exposing source filtering and
# detailed hover disambiguation for same-title / same-page Hymnal revisions.
hymn_tab = method("MainWindow", "_hymn_tab")
assert "self.hymn_filter_button = QToolButton()" in hymn_tab
assert 'self.hymn_filter_button.setText("☰")' in hymn_tab
assert "QToolButton.ToolButtonPopupMode.InstantPopup" in hymn_tab
assert '"all", "hymns.show_all", "All"' in hymn_tab
assert '"host", "hymns.show_host", "Host"' in hymn_tab
assert '"guest", "hymns.show_guest", "Guest"' in hymn_tab
assert "hymn_filter_menu.aboutToShow.connect(" in hymn_tab
assert "hymn_sort_direction_label" not in hymn_tab

source_filter = method("MainWindow", "_set_hymn_source_filter")
assert '{"all", "host", "guest"}' in source_filter
assert 'value == "guest" and self.guest_hymn_db is None' in source_filter

filter_menu = method("MainWindow", "_refresh_hymn_filter_menu")
assert "action.setVisible(guest_available)" in filter_menu
assert 'self._hymn_source_filter = "all"' in filter_menu
assert "ascending.setChecked(not is_descending)" in filter_menu
assert "descending.setChecked(is_descending)" in filter_menu

refresh = method("MainWindow", "_refresh_hymn_results")
assert 'source_filter != "all"' in refresh
assert "and source != source_filter" in refresh
assert "list_item.setToolTip(" in refresh
assert "self._hymn_list_tooltip(hymn)" in refresh
assert 'label += f"  ·  {author}"' not in refresh

tooltip = method("MainWindow", "_hymn_list_tooltip")
for detail_key in (
    "hymns.hymnal",
    "hymns.number_short",
    "hymns.author",
    "hymns.composer",
    "hymns.tune",
    "hymns.language",
    "hymns.library_source",
    "hymns.library_host",
    "hymns.library_guest",
):
    assert detail_key in tooltip

for locale_path in (
    ROOT / "locales" / "en-US.json",
    ROOT / "locales" / "ru-RU.json",
):
    locale = json.loads(locale_path.read_text(encoding="utf-8"))
    hymns = locale["hymns"]
    for key in (
        "filter_menu",
        "show",
        "show_all",
        "show_host",
        "show_guest",
        "sort_direction",
        "sort_ascending",
        "sort_descending",
        "library_source",
        "library_host",
        "library_guest",
    ):
        assert hymns[key]

print("Hymn front-end Guest filter/hover contract tests passed.")

