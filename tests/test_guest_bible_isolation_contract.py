from __future__ import annotations

import ast
from contextlib import closing
import copy
import json
import tempfile
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio import application_settings
from chi_rho_studio.i18n import ApplicationLanguage, TranslationManager
from chi_rho_studio.queue_thumbnails import ensure_unique_occurrence_ids
from chi_rho_studio.service_plans import queue_digest

ROOT = Path(__file__).resolve().parents[1]
MAIN_PATH = ROOT / "chi_rho_studio" / "main_window.py"
MAIN = MAIN_PATH.read_text(encoding="utf-8")
PLANS = (ROOT / "chi_rho_studio" / "service_plans.py").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def method_node(class_name: str, method_name: str) -> ast.FunctionDef:
    for node in TREE.body:
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for child in node.body:
            if isinstance(child, ast.FunctionDef) and child.name == method_name:
                return child
    raise AssertionError(f"Missing {class_name}.{method_name}")


def method(class_name: str, method_name: str) -> str:
    return ast.get_source_segment(MAIN, method_node(class_name, method_name))


def check_guest_settings_autosave(root: Path) -> None:
    """Drive the real autosave and session handlers with a scripted dialog."""
    host_settings = {
        "default_bible": "KJV",
        "bible_catalog_url": "https://host.example/bibles.json",
        "bible_catalog_languages": ["eng"],
        "bible_catalog_filter_mode": "custom",
        "bible_catalog_show_all": False,
        "original_text_enabled": True,
        "original_text_ot_source": "WLC",
        "original_text_nt_source": "TR",
        "idle_logo_url": "",
        "church_identity": {"logo_url": ""},
    }
    draft = {
        "default_bible": "WEB",
        "bible_catalog_url": "https://guest.example/bibles.json",
        "bible_catalog_languages": ["spa"],
        "bible_catalog_filter_mode": "all",
        "bible_catalog_show_all": True,
        "original_text_enabled": False,
        "original_text_ot_source": "GUEST-OT",
        "original_text_nt_source": "GUEST-NT",
    }
    translator = TranslationManager(ROOT / "locales", "ru-RU")
    owner = Mock()
    owner._service_plan_open_active = False
    owner.session_path = root / "session.json"
    owner.queue = []
    owner.current_queue_index = -1
    owner.queue_list.currentRow.return_value = -1
    owner._guest_host_session_snapshot = owner.guest_service_plan_path = None
    owner.guest_session_root = owner.guest_media_library = None
    owner._loading_session = owner._restart_in_progress = False
    owner._detached_media = {}
    owner._active_settings_dialog = None
    owner._settings_navigation_state = {}
    owner.language_menu.actions.return_value = []
    owner.obs_enabled = False
    owner.i18n = translator
    owner.ui_locale = translator.locale
    owner.application_language = ApplicationLanguage(root)
    owner.application_language.select("ru-RU")
    preference = root / application_settings.FILENAME
    saved_preference = preference.read_bytes()
    owner._legacy_workspace_language = {"ui_locale": "en-US"}

    # Keep the fixture focused on the settings passed across this boundary.
    def apply_settings(values: dict) -> None:
        assert "ui_locale" not in values
        owner._settings_snapshot.return_value = copy.deepcopy(values)

    owner._set_settings.side_effect = apply_settings
    owner._install_idle_logo.side_effect = str
    owner._install_church_logo.side_effect = str
    owner._session_uses_startup_plan.return_value = False
    owner._session_restores_queue.return_value = True
    owner._service_plan_is_dirty.return_value = False
    apply_settings(host_settings)

    dialog = Mock()
    dialog.parent_window = owner
    dialog.selected_ui_locale = "en-US"
    dialog.values.side_effect = lambda: draft.copy()
    dialog._settings_autosave_ready = True
    dialog._settings_navigation_guard = False
    other_page = object()
    dialog._tree_item_to_stack_index = {id(other_page): 1}
    dialog._media_stack_index = dialog._bibles_stack_index = -1
    dialog._library_stack_indexes = {}
    dialog.isVisible.return_value = False
    dialog.hymn_library_changed.return_value = dialog.media_library_changed.return_value = False
    dialog._scene_library_changed = False
    dialog.workspace_change_request.return_value = None

    timer, message_box = Mock(), Mock()
    scope = dict(
        copy=copy, json=json, Path=Path, DEFAULT_LOCALE="en-US",
        QTimer=timer, QMessageBox=message_box, QDialog=SimpleNamespace(DialogCode=SimpleNamespace(Accepted=1)),
        SettingsDialog=Mock(return_value=dialog), queue_digest=queue_digest,
        ensure_unique_occurrence_ids=ensure_unique_occurrence_ids,
        normalize_church_identity=lambda identity: dict(identity),
    )

    def bind(target, class_name, names):
        nodes = [method_node(class_name, name) for name in names.split()]
        future = ast.parse("from __future__ import annotations").body[0]
        exec(compile(ast.Module(body=[future, *nodes], type_ignores=[]), str(MAIN_PATH), "exec"), scope)
        for node in nodes:
            setattr(target, node.name, MethodType(scope[node.name], target))

    bind(owner, "MainWindow", """
        _open_settings_at _is_guest_plan _capture_host_session_for_guest _save_session
        _commit_settings_dialog_draft close_guest_service_plan _confirm_guest_plan_close
        _restore_host_session_after_guest _clear_guest_plan_state _select_menu_language
    """)
    bind(dialog, "SettingsDialog", "_settings_section_changed _commit_settings_draft _close_checked reject")
    owner._capture_host_session_for_guest()
    before = owner.session_path.read_bytes()
    owner.guest_service_plan_path = root / "visitor.chirho"

    def check_guest_values() -> None:
        assert owner.ui_locale == translator.locale == owner.application_language.requested_locale == "ru-RU"
        assert preference.read_bytes() == saved_preference
        owner._save_application_language.assert_not_called()
        assert owner.session_path.read_bytes() == before
        assert not owner.session_path.with_suffix(".tmp").exists()

    def edit_and_close() -> int:
        dialog._settings_section_changed(other_page)
        dialog.settings_stack.setCurrentIndex.assert_called_once_with(1)
        assert owner._settings_snapshot()["default_bible"] == draft["default_bible"]
        check_guest_values()

        draft["bible_catalog_url"] = "https://guest.example/revised.json"
        dialog._close_checked()
        assert owner._settings_snapshot()["bible_catalog_url"] == draft["bible_catalog_url"]
        check_guest_values()

        draft["original_text_nt_source"] = "OTHER-NT"
        dialog.reject()  # Escape and window close use this same save path.
        assert owner._settings_snapshot()["original_text_nt_source"] == "OTHER-NT"
        check_guest_values()
        assert dialog.accept.call_count == 2
        return scope["QDialog"].DialogCode.Accepted

    dialog.exec.side_effect = edit_and_close
    owner._open_settings_at(None)
    owner._select_menu_language("en-US")
    check_guest_values()
    message_box.information.assert_not_called()
    message_box.question.assert_not_called()
    timer.singleShot.assert_not_called()
    owner._restart_application.assert_not_called()

    owner.close_guest_service_plan()
    assert not owner._is_guest_plan()
    assert owner._settings_snapshot() == host_settings
    assert json.loads(owner.session_path.read_bytes())["settings"] == {**host_settings, "ui_locale": "en-US"}
    assert preference.read_bytes() == saved_preference


assert "self.guest_bible_db: BibleDatabase | None = None" in MAIN
assert 'guest_bible_db = BibleDatabase(guest_root / "bibles.sqlite")' in MAIN
assert 'item["_bible_source"] = primary_key[0] if primary_key else "guest"' in MAIN
assert 'item["_parallel_bible_source"] = parallel_key[0] if parallel_key else preferred' in MAIN
assert '"{abbreviation} [Guest]"' in MAIN

application_page = method("SettingsDialog", "_application_page")
assert "if self.guest_mode:" in application_page
assert "language_group.setEnabled(False)" in application_page
assert "language_guest_locked" in application_page
with tempfile.TemporaryDirectory() as settings_temp:
    check_guest_settings_autosave(Path(settings_temp))

install_catalog = method("MainWindow", "install_catalog_bible")
manual_import = method("MainWindow", "import_manual_bible")
assert "target_database = self._bible_install_database()" in install_catalog
assert "target_database.import_catalog_bible" in install_catalog
assert "target_database = self._bible_install_database()" in manual_import
assert "target_database.import_manual" in manual_import

load_translations = method("MainWindow", "_load_translations")
assert '("host", host_rows)' in load_translations
assert '("guest", guest_rows)' in load_translations
assert "self._guest_bible_label(abbreviation)" in load_translations
assert "self.translation_combo.addItem(primary_label, key)" in load_translations
assert "self.parallel_translation_combo.addItem(parallel_label, key)" in load_translations

# Missing-translation warnings during Guest use must treat the temporary
# Guest Bible mount as installed/available. A translation supplied by the
# active Guest plan must not prompt the operator to install it permanently.
all_bible_rows = method("MainWindow", "_all_bible_selection_rows")
compact_all_bible_rows = "".join(all_bible_rows.split())
assert '("host",row)forrowinself.db.translations()' in compact_all_bible_rows
assert "ifself.guest_bible_dbisnotNone:" in compact_all_bible_rows
assert (
    '("guest",row)forrowinself.guest_bible_db.translations()'
    in compact_all_bible_rows
)

installed_abbreviations = method(
    "MainWindow",
    "_installed_translation_abbreviations",
)
assert (
    "self._all_bible_selection_rows()"
    in installed_abbreviations
)

guest_open = method("MainWindow", "_open_guest_service_plan_path")
compact_guest_open = "".join(guest_open.split())
assert (
    "self._installed_translation_abbreviations()"
    in guest_open
)
assert "ifvalue.upper()notininstalled" in compact_guest_open
assert "service_plans.missing_translations" in guest_open

parallel_controls = method("MainWindow", "_refresh_display_mode_controls")
assert "key != primary_key" in parallel_controls

render = method("MainWindow", "_render_queue_item_into_state")
assert "installation=installation, cached_only=primary_database is None" in render
assert "parallel=True" in render
assert 'state_item, lookup_source, allow_empty=display_mode == "parallel"' in render

# Guest Close must rebuild the live selectors after Guest Bible ownership is
# cleared. Otherwise a deleted temporary Bible can remain visible as a stale
# "KJV [Guest]" QComboBox entry.
restore = method("MainWindow", "_restore_host_session_after_guest")
assert restore.count("self._load_translations(") == 2
normal_clear = restore.rindex("self._clear_guest_plan_state()")
normal_reload = restore.index(
    "self._load_translations(",
    normal_clear,
)
assert normal_clear < normal_reload

assert 'item.pop("_bible_source", None)' in PLANS
assert 'item.pop("_parallel_bible_source", None)' in PLANS
plain = {"type": "bible", "translation": "KJV", "reference": "John 3:16"}
runtime = dict(plain)
runtime["_bible_source"] = "guest"
runtime["_parallel_bible_source"] = "host"
assert queue_digest([plain]) == queue_digest([runtime])

# The same abbreviation is legal in two isolated databases, proving Host KJV
# and Guest KJV do not need abbreviation rewriting such as KJVG.
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    host = BibleDatabase(root / "host.sqlite")
    guest = BibleDatabase(root / "guest.sqlite")
    for database, name in ((host, "Host KJV"), (guest, "Guest KJV")):
        with closing(database.connect()) as db, db:
            db.execute(
                "INSERT INTO translations (abbreviation, name, language) VALUES (?, ?, ?)",
                ("KJV", name, "English"),
            )
    assert host.translation_id("KJV") >= 1
    assert guest.translation_id("KJV") >= 1
    assert host.translation_by_abbreviation("KJV")["name"] == "Host KJV"
    assert guest.translation_by_abbreviation("KJV")["name"] == "Guest KJV"

for locale_path in (ROOT / "locales" / "en-US.json", ROOT / "locales" / "ru-RU.json"):
    locale = json.loads(locale_path.read_text(encoding="utf-8"))
    assert locale["bible"]["guest_translation_label"] == "{abbreviation} [Guest]"
    assert locale["settings"]["general"]["language_guest_locked"]

print("Guest Bible isolation/language-lock contract tests passed.")
