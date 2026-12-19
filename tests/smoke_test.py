#!/usr/bin/env python3
from __future__ import annotations

import json
import tempfile
import urllib.parse
import urllib.request
import zipfile
import sys
from contextlib import closing
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.database import BibleDatabase, _clean_usfm_text, package_sha256, sanitize_passage_item
from chi_rho_studio import __version__
from chi_rho_studio.hymn_database import HymnDatabase, export_hymn_markdown, parse_hymn_markdown
from chi_rho_studio.media_library import MediaLibrary, MEDIA_LIBRARY_FORMAT
from chi_rho_studio.bible_catalog import (
    DEFAULT_REMOTE_CATALOG_URL, PUBLISHED_REMOTE_CATALOG_URL, BibleCatalog,
    catalog_entry_auto_download_allowed, catalog_entry_matches_search,
    normalized_catalog_rights_status, normalized_catalog_search_text,
    preferred_catalog_language_codes,
)
from chi_rho_studio.bible_reference_import import (
    BibleReferenceImportError,
    export_bible_references_csv,
    parse_bible_reference_file,
    resolve_bible_reference_entries,
)
from chi_rho_studio.bible_metadata import detect_bible_package_metadata
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.workspace import WorkspaceManager, WORKSPACE_MARKER
from chi_rho_studio.reference_parser import parse_passage_range, split_reference
from chi_rho_studio.server import OutputServer
from chi_rho_studio.service_plans import (
    SERVICE_PLAN_FORMAT,
    ServicePlanError,
    export_queue_csv,
    import_queue_csv,
    load_service_plan,
    queue_digest,
    read_service_plan_info,
    save_service_plan,
)
from chi_rho_studio.state import OutputState
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.theme_data import (
    DEFAULT_THEMES, canonical_theme_id, merged_theme_library, normalize_theme,
)
from chi_rho_studio.obs_transitions import (
    DEFAULT_OBS_TRANSITION,
    normalize_transition_duration,
    normalize_transition_list,
    transition_is_fixed,
)
from chi_rho_studio.crs_transitions import (
    compose_crs_transition,
    crs_transition_display_name,
    crs_transition_kind_or_cut,
    split_crs_transition,
)
from chi_rho_studio.scene_styles import (
    DEFAULT_THEME_ASSIGNMENTS,
    normalize_presentation_appearance,
    normalize_scene_style,
    normalize_scene_styles,
    normalize_theme_assignments,
)



TEST_BIBLE_CATALOG = [
    {
        "id": "eng-kjv",
        "name": "King James Version",
        "abbreviation": "KJV",
        "edition": "Standardized 1769 text",
        "language": "English",
        "language_code": "eng",
        "direction": "ltr",
        "scope": "Full Bible",
        "source": "eBible.org / CrossWire Bible Society",
        "format": "USFM",
        "download_url": "https://ebible.org/Scriptures/eng-kjv_usfm.zip",
        "rights_status": "public_domain_with_regional_note",
        "license": "Public domain in the United States and most jurisdictions.",
        "downloadable": True,
    },
    {
        "id": "spaRV1909",
        "name": "Santa Biblia — Reina Valera 1909",
        "abbreviation": "RV1909",
        "edition": "Reina Valera 1909",
        "language": "Spanish",
        "language_code": "spa",
        "direction": "ltr",
        "scope": "Full Bible",
        "source": "eBible.org",
        "format": "USFM",
        "download_url": "https://ebible.org/Scriptures/spaRV1909_usfm.zip",
        "rights_status": "public_domain",
        "license": "Public domain (Dominio Público).",
        "downloadable": True,
    },
]

def test_bible_catalog_multilingual_search_normalization() -> None:
    french = {
        "id": "fra-example",
        "name": "Bible Française d’Étude",
        "abbreviation": "BFE",
        "edition": "Édition révisée",
    }
    russian = {
        "id": "rus-example",
        "name": "Русская Библия",
        "abbreviation": "РБ",
        "edition": "Синодальное издание",
    }
    greek = {
        "id": "grc-example",
        "name": "Ἡ Καινὴ Διαθήκη",
        "abbreviation": "ΚΔ",
        "edition": "Κείμενο",
    }
    hebrew = {
        "id": "heb-example",
        "name": "תּוֹרָה",
        "abbreviation": "תורה",
        "edition": "מסורה",
    }

    assert normalized_catalog_search_text("Straße") == "strasse"
    assert catalog_entry_matches_search(french, "francaise")
    assert catalog_entry_matches_search(french, "BFE revisee")
    assert catalog_entry_matches_search(russian, "РУССКАЯ")
    assert catalog_entry_matches_search(russian, "рб")
    assert catalog_entry_matches_search(greek, "η καινη")
    assert catalog_entry_matches_search(greek, "κδ")
    assert catalog_entry_matches_search(hebrew, "תורה")
    assert catalog_entry_matches_search(french, "fra-example")
    assert not catalog_entry_matches_search(french, "русская")


def test_bible_catalog_clean_start_has_no_bundled_availability() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        cache = Path(temp_dir) / "catalog.json"
        catalog = BibleCatalog(cache)
        assert catalog.entries() == []
        assert catalog.available_languages([]) == []
        assert not cache.exists()

        cache.write_text(json.dumps({
            "format_version": 4,
            "source_url": "bundled",
            "entries": [TEST_BIBLE_CATALOG[0]],
        }), encoding="utf-8")
        catalog = BibleCatalog(cache)
        assert catalog.entries() == []
        assert not cache.exists()


def test_bible_catalog_timestamp_metadata() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        cache = Path(temp_dir) / "catalog.json"
        catalog = BibleCatalog(cache)
        entry = dict(TEST_BIBLE_CATALOG[0])
        catalog.save_entries(
            [entry],
            source_url="https://example.invalid/catalogs/bible-catalog.json",
            catalog_metadata={
                "catalog_name": "Test Catalog",
                "updated": "2026-08-07T12:49:59-05:00",
            },
        )
        metadata = catalog.cache_metadata()
        assert metadata["updated"] == "2026-08-07T12:49:59-05:00"
        assert metadata["refreshed_at"]
        source = (PROJECT_ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        assert "QLocale.system().toString" in source
        assert '"Last Updated: {value}"' in source
        assert '"Last Checked: {value}"' in source
        assert '"Status: {value}"' in source
        assert '"No Update Available"' in source
        assert '"Unable to Check"' in source


def test_translation_owned_book_names_and_extended_canon() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        package = root / "sample.usfm.zip"
        john = """\\id JHN Sample\n\\h Johannes\n\\toc1 Das Evangelium nach Johannes\n\\toc2 Johannes\n\\toc3 Joh\n\\c 1\n\\v 1 Im Anfang war das Wort.\n"""
        tobit = """\\id TOB Sample\n\\h Tobit\n\\toc1 Tobit\n\\toc2 Tobit\n\\toc3 Tob\n\\c 1\n\\v 1 Tobit test.\n"""
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("41-TOBsample.usfm", tobit)
            archive.writestr("73-JHNsample.usfm", john)
        database = BibleDatabase(root / "bible.db")
        translation_id = database.import_usfm(
            package,
            {
                "abbreviation": "TEST",
                "name": "Test Bible",
                "language": "German",
                "source": "smoke",
                "license": "test",
            },
        )
        books = [dict(row) for row in database.books(translation_id)]
        assert [row["book_code"] for row in books] == ["TOB", "JHN"]
        assert books[0]["book_name"] == "Tobit"
        assert books[0]["book_order"] == 41
        assert books[1]["book_name"] == "Johannes"
        assert books[1]["book_order"] == 73
        passage = database.passage(translation_id, "JHN", 1, 1, 1)
        assert passage["reference"] == "Johannes 1:1"
        assert passage["verses"][0]["book_name"] == "Johannes"


def test_saved_passage_display_cache_refresh() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "john.usfm"
        source.write_text(
            "\\id JHN Sample\n\\h Juan\n\\toc2 Juan\n\\c 1\n\\v 1 En el principio.\n",
            encoding="utf-8",
        )
        database = BibleDatabase(root / "bible.db")
        database.import_usfm(
            source,
            {
                "abbreviation": "RVTEST",
                "name": "Spanish Test",
                "language": "Spanish",
                "source": "smoke",
                "license": "test",
            },
        )
        item = {
            "type": "bible",
            "translation": "RVTEST",
            "book_code": "JHN",
            "chapter": 1,
            "verse_start": 1,
            "verse_end": 1,
            "reference": "John 1:1",
            "verses": [{"book_name": "John", "chapter": 1, "verse": 1, "verse_label": "1", "text": "cached"}],
        }
        assert database.localize_passage_item(item)
        assert item["reference"] == "Juan 1:1"
        assert item["verses"][0]["book_name"] == "Juan"
        assert item["verses"][0]["text"] == "cached"


def test_parallel_missing_book_falls_back_to_primary() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        primary = root / "primary.usfm"
        secondary = root / "secondary.usfm"
        primary.write_text("\\id TOB Sample\n\\toc2 Tobit\n\\c 1\n\\v 1 Primary.\n", encoding="utf-8")
        secondary.write_text("\\id JHN Sample\n\\toc2 John\n\\c 1\n\\v 1 Secondary.\n", encoding="utf-8")
        database = BibleDatabase(root / "bible.db")
        primary_id = database.import_usfm(primary, {"abbreviation":"P1","name":"P1","language":"English","source":"smoke","license":"test"})
        database.import_usfm(secondary, {"abbreviation":"P2","name":"P2","language":"English","source":"smoke","license":"test"})
        item = database.passage(primary_id, "TOB", 1, 1, 1)
        assert database.parallel_passage(item, "P2") is None
        assert database.parallel_passage(item, "ORIGINAL") is None


def test_parallel_footer_uses_both_translation_references(project_root: Path) -> None:
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    assert "referenceNode.textContent = active.reference;" in renderer
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "effective_parallel = False" in source
    assert "self._bible_database_for_source(primary[0]).localize_passage_item(item)" in source

def test_biblical_source_texts_ui_refinement() -> None:
    source = (PROJECT_ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    operator = (PROJECT_ROOT / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")
    en = json.loads((PROJECT_ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
    assert en["bible"]["mode_original"] == "Biblical Source Texts"
    assert en["settings"]["bibles"]["original_text_enable"] == "Enable Biblical Source Texts mode"
    assert "original_sources_form = QFormLayout()" in source
    assert '("eBible — Find a Bible", "https://ebible.org/find/")' in source
    assert '("Open.Bible", "https://open.bible/")' in source
    assert "Door43 / unfoldingWord" not in source
    assert "color: palette(midlight);" in source
    assert "color: palette(midlight);" in operator

def test_cleanup_pass_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    en = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))
    es = json.loads((project_root / "tests" / "fixtures" / "locales" / "es-US.json").read_text(encoding="utf-8"))

    assert "offline_mode" not in source
    assert "Work Offline" not in source
    assert "[restart] requested" not in source
    assert "Qt loop exited pid=" not in source
    assert "BibleCatalogError" not in source
    assert "LanguageCatalogError" not in source

    for locale in (en, es):
        assert "offline" not in locale["settings"]["general"]
        assert "offline_refresh_disabled" not in locale["settings"]["bibles"]
        assert "use_selected" not in locale["settings"]["languages"]
        assert "offline" not in locale["settings"]["languages"]
        assert "detail_english_name" not in locale["settings"]["languages"]
        assert "offline_mode" not in locale["dialogs"]
        assert "offline_downloads_disabled" not in locale["dialogs"]
        assert "parallel_offline" not in locale["dialogs"]
        assert "offline_catalog" not in locale["settings_messages"]


def test_version_consistency(project_root: Path) -> None:
    version = json.loads((project_root / "version.json").read_text(encoding="utf-8"))
    assert version["version"] == __version__
    readme = (project_root / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("# Chi Rho Studio\n")
    assert "(docs/SOURCE_SETUP.md)" in readme
    changelog = (project_root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.split("## ", 2)[1].split()[0] == __version__




def test_main_window_status_cache_initialization_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    main_window = source.split("class MainWindow", 1)[1]
    init_body = main_window.split("def __init__", 1)[1].split("@staticmethod", 1)[0]
    build_index = init_body.index("self._build_ui()")
    queue_cache_index = init_body.index("self._last_queue_label_state")
    status_cache_index = init_body.index("self._last_status_revision")
    assert queue_cache_index < build_index
    assert status_cache_index < build_index
    refresh_body = main_window.split("def _refresh_queue_labels", 1)[1].split("@staticmethod", 1)[0]
    assert 'getattr(self, "_last_queue_label_state", None)' in refresh_body


def test_manual_bible_rights_warning_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    settings_dialog = source.split("class SettingsDialog", 1)[1].split("class MainWindow", 1)[0]
    assert "manual_authorized_check" not in source
    assert 'settings.bibles.confirm' not in source
    assert 'def _confirm_manual_bible_rights_warning' in settings_dialog
    assert 'settings_messages.manual_rights_warning' in settings_dialog
    assert 'settings_messages.manual_public_domain_warning' in settings_dialog
    assert 'settings_messages.manual_rights_import' in settings_dialog
    assert 'QMessageBox.ButtonRole.AcceptRole' in settings_dialog
    import_body = settings_dialog.split('def _import_manual_bible', 1)[1].split('def _confirm_manual_bible_rights_warning', 1)[0]
    assert 'if not self._confirm_manual_bible_rights_warning(metadata):' in import_body
    assert import_body.index('if not metadata["abbreviation"]') < import_body.index('_confirm_manual_bible_rights_warning(metadata)')
    locales = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (
            project_root / "locales" / "en-US.json",
            project_root / "tests" / "fixtures" / "locales" / "es-US.json",
        )
    ]
    for locale in locales:
        assert "confirm" not in locale["settings"]["bibles"]
        assert "confirm_tooltip" not in locale["settings"]["bibles"]
        assert locale["dialogs"]["manual_rights_warning"]
        assert locale["settings_messages"]["manual_rights_warning"]
        assert locale["settings_messages"]["manual_public_domain_warning"]
        assert locale["settings_messages"]["manual_rights_import"]

def test_service_plan_ui_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    module = (project_root / "chi_rho_studio" / "service_plans.py").read_text(encoding="utf-8")
    settings_dialog = source.split("class SettingsDialog", 1)[1].split("class MainWindow", 1)[0]
    main_window = source.split("class MainWindow", 1)[1]
    assert 'tr("service_plans.new_menu", "New")' in source
    assert 'tr("service_plans.new_empty", "Empty Plan")' in source
    assert 'tr("service_plans.new_from_template", "Service Plan")' in source
    assert 'tr("service_plans.open", "Open Service Plan…")' in source
    assert 'tr("menu.template", "Template")' in source
    assert 'tr("menu.edit", "Edit")' not in source
    assert 'tr("service_plans.new_template", "New…")' in source
    assert 'tr("service_plans.edit_template", "Edit…")' in source
    assert 'tr("service_plans.close_template", "Close")' in source
    assert 'tr("service_plans.assign_template", "Assign…")' in source
    assert 'def new_service_plan_template(self) -> None:' in source
    assert 'def edit_service_plan_template(self) -> None:' in source
    assert 'def close_service_plan_template(self) -> bool:' in source
    assert 'def assign_service_plan_template(self) -> None:' in source
    assert 'tr("service_plans.open", "Open Service Plan…")' in source
    assert 'tr("service_plans.recent", "Recent Service Plans")' in source
    assert 'tr("service_plans.save", "Save Service Plan")' in source
    assert 'tr("service_plans.save_as_menu", "Save Service Plan As…")' in source
    assert '"Ctrl+N"' in source
    assert '"Ctrl+O"' in source
    assert '"Ctrl+S"' in source
    assert '"Ctrl+Shift+S"' in source
    assert 'def _service_plan_is_dirty' in source
    assert 'def _session_restores_queue' in source
    assert 'def _session_prompts_on_exit_or_restart' in source
    assert 'self.session_restore_prompt_radio = QRadioButton' in source
    assert 'self.session_empty_prompt_radio = QRadioButton' in source
    assert 'self.session_restore_quiet_radio = QRadioButton' in source
    assert 'self.session_queue_mode = "restore_quiet"' in source
    assert 'if "restore_queue" in settings:' in source
    assert 'if "restore_queue" in values:' in settings_dialog
    assert '"session_queue_mode": session_queue_mode' in source
    assert '"restore_queue": session_queue_mode != "empty_prompt"' in source
    assert 'def _confirm_service_plan_change' in source
    confirm_body = source.split('def _confirm_service_plan_change', 1)[1].split('def _replace_queue_contents', 1)[0]
    assert 'self.current_service_plan_path is not None' in confirm_body
    assert 'self.save_service_plan_as()' in confirm_body
    assert 'service_plans.save_as_prompt' in confirm_body
    assert 'context in {"exit", "restart"}' in confirm_body
    assert '_session_prompts_on_exit_or_restart(context)' in confirm_body
    assert confirm_body.index('context in {"exit", "restart"}') < confirm_body.index('_service_plan_is_dirty()')
    open_dialog_body = source.split('def open_service_plan_dialog', 1)[1].split('def _open_service_plan_path', 1)[0]
    # File -> Open chooses the replacement first. Cancelling the chooser
    # must leave the current working queue untouched. Save protection is
    # resolved later by _open_service_plan_path after the selected plan has
    # been inspected for foreign ownership.
    assert "_confirm_service_plan_change()" not in open_dialog_body
    assert "QFileDialog.getOpenFileName" in open_dialog_body
    assert "_dispatch_service_plan_open(Path(selected))" in open_dialog_body
    assert open_dialog_body.index("QFileDialog.getOpenFileName") < open_dialog_body.index(
        "_dispatch_service_plan_open(Path(selected))"
    )
    # The path loader now owns Open confirmation after inspecting foreign
    # ownership, so the dialog must not suppress confirmation with
    # confirm_change=False.
    assert "confirm_change=False" not in open_dialog_body
    open_path_body = source.split('def _dispatch_service_plan_open', 1)[1].split('def import_bible_references_dialog', 1)[0]
    assert 'confirm_change: bool = True' in open_path_body
    # _open_service_plan_path owns replacement confirmation, but only after
    # reading the selected plan and presenting foreign-plan choices.
    assert "_confirm_service_plan_change(" in open_path_body
    assert 'context="open"' in open_path_body
    assert "_ask_guest_open_options()" in open_path_body
    assert open_path_body.index("_ask_guest_open_options()") < open_path_body.index(
        "_confirm_service_plan_change("
    )
    assert 'def _replace_queue_contents' in source
    replace_body = source.split('def _replace_queue_contents', 1)[1].split('def _apply_opened_service_plan_output', 1)[0]
    assert '_show_item(' not in replace_body
    assert 'self.current_queue_index = -1' in replace_body
    reset_body = source.split('def _reset_live_outputs_to_idle', 1)[1].split('def new_service_plan', 1)[0]
    assert 'self.state.show(reset_item)' in reset_body
    assert 'self.state.set_idle(True)' in reset_body
    assert 'self._set_idle_button(True)' in reset_body
    new_body = source.split('def new_service_plan', 1)[1].split('def save_current_service_plan', 1)[0]
    assert 'self._replace_queue_contents([])' in new_body
    assert 'self._reset_live_outputs_to_idle()' in new_body
    assert 'payload_json' in module
    assert 'portable_media_asset' in module
    assert 'required_translations' in module
    assert 'import_packaged_file' in source or 'import_packaged_file' in module
    assert '"recent_service_plans"' not in settings_dialog
    assert '"recent_service_plans": copy.deepcopy(self.recent_service_plans)' in main_window
    assert '"saved_plan_queue_digest": self._saved_plan_queue_digest' in main_window
    assert (project_root / "docs" / "SERVICE_PLANS.md").is_file()
    load_session_body = source.split('def _load_session', 1)[1].split('def _set_combo_data', 1)[0]
    assert 'if resume_session_once:' in load_session_body
    assert 'elif self._session_restores_queue():' in load_session_body
    assert 'self._clear_startup_session_queue()' in load_session_body
    clear_startup_body = source.split('def _clear_startup_session_queue', 1)[1].split(
        'def _restore_queue_from_session_payload', 1
    )[0]
    assert 'self.current_service_plan_path = None' in clear_startup_body
    assert 'self._saved_plan_queue_digest = queue_digest([])' in clear_startup_body
    en_locale = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))
    ru_locale = json.loads((project_root / "locales" / "ru-RU.json").read_text(encoding="utf-8"))
    general = en_locale["settings"]["general"]
    assert general["session_queue_behavior"] == "Start / Exit behavior"
    assert general["session_restore_prompt"] == "Restore previous queue / Ask to save on exit"
    assert general["session_empty_prompt"] == "Start with empty queue / Ask to save on exit"
    assert general["session_restore_quiet"] == "Restore previous queue / Don’t ask on exit"
    assert general["session_plan_prompt"] == "Start session with template / Ask to save on exit"
    assert general["session_plan_quiet"] == "Start session with template / Don’t ask on exit"
    assert en_locale["service_plans"]["save_as_prompt"] == "Save As…"
    assert en_locale["service_plans"]["saving_title"] == "Saving Service Plan"
    assert "Large videos" in en_locale["service_plans"]["saving_media_note"]
    assert "class ServicePlanSaveProgressDialog" in source
    assert "QProgressBar" in source
    assert "queue_snapshot = copy.deepcopy(self.queue)" in source
    assert "progress=signals.progress.emit" in source
    assert 'name="chi-rho-studio-service-plan-save"' in source
    assert "self._service_plan_save_thread = save_thread" in source
    assert "save_thread.join(timeout=2.0)" in source
    assert "WA_DeleteOnClose" in source
    assert "dialog.exec()" in source
    assert 'progress=None' in module
    assert '"phase": str(phase)' in module
    assert 'force_zip64=True' in module


def test_hymn_library_double_click_add_next(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    hymn_tab = source.split("def _hymn_tab", 1)[1].split("def _media_tab", 1)[0]
    assert "self.hymn_list.itemDoubleClicked.connect(" in hymn_tab
    assert "lambda _item: self.add_hymn_next()" in hymn_tab

    add_next = source.split("def add_hymn_next", 1)[1].split("def update_selected_hymn", 1)[0]
    assert "self._selected_hymn_queue_item()" in add_next
    assert "self.queue.insert(insert_at, item)" in add_next
    assert "self.queue_list.insertItem(insert_at" in add_next
    assert "_show_item(" not in add_next


def test_hymn_order_reload_and_queue_persistence(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    hymn_tab = source.split("def _hymn_tab", 1)[1].split("def _media_tab", 1)[0]
    assert 'self.i18n.tr("hymns.reload_original", "Reset Order")' in hymn_tab
    assert '"hymns.reset_order_tooltip"' in hymn_tab
    assert '_configure_compact_button(button, max_width=112' in hymn_tab
    assert 'button.setMinimumWidth(128)' not in hymn_tab
    assert 'self.hymn_reload_original_button.clicked.connect(' in hymn_tab
    assert 'self._reload_original_hymn_order' in hymn_tab

    reload_body = source.split("def _reload_original_hymn_order", 1)[1].split(
        "def _move_hymn_section", 1
    )[0]
    assert "self._hymn_selected(current, None)" in reload_body
    assert "title_page_mode" in reload_body
    assert "self._set_combo_data(self.hymn_title_page_combo, title_page_mode)" in reload_body
    assert "self.hymn_db.save" not in reload_body
    assert "_replace_selected_queue_item" not in reload_body

    selected_body = source.split("def _selected_hymn_queue_item", 1)[1].split(
        "def add_hymn_next", 1
    )[0]
    assert '"arrangement_items": arrangement_items' in selected_body
    assert '"checked": checked' in selected_body

    load_body = source.split("def _load_hymn_queue_item_into_editor", 1)[1].split(
        "def _queue_panel", 1
    )[0]
    assert 'arrangement_items = item.get("arrangement_items")' in load_body
    assert 'bool(saved.get("checked", True))' in load_body

    en_locale = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))
    es_locale = json.loads((project_root / "tests" / "fixtures" / "locales" / "es-US.json").read_text(encoding="utf-8"))
    assert en_locale["hymns"]["reload_original"] == "Reset Order"
    assert en_locale["hymns"]["reset_order_tooltip"] == "Reset Order"
    assert "arrangement-only repeats" in (project_root / "docs" / "MAIN_WINDOW_REMINDERS.md").read_text(encoding="utf-8")
    assert es_locale["hymns"]["reload_original"] == "Restablecer orden"


def test_media_library_double_click_add_next(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    media_tab = source.split("def _media_tab", 1)[1].split("def _refresh_media_library", 1)[0]
    assert "self.media_list.itemDoubleClicked.connect(" in media_tab
    assert "self._media_library_double_clicked" in media_tab

    handler = source.split("def _media_library_double_clicked", 1)[1].split(
        "def _selected_media_queue_item", 1
    )[0]
    assert "self.media_list.setCurrentItem(item)" in handler
    assert "self._media_selected(item, None)" in handler
    assert "self.add_media_next()" in handler
    assert "_show_item(" not in handler

    add_next = source.split("def add_media_next", 1)[1].split("def add_media_end", 1)[0]
    assert "self._selected_media_queue_item()" in add_next
    assert "self.queue.insert(insert_at, item)" in add_next
    assert "self.queue_list.insertItem(insert_at" in add_next
    assert "_show_item(" not in add_next



def test_selection_tabs_scroll_on_short_windows(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    bible_tab = source.split("def _bible_tab", 1)[1].split("def _hymn_tab", 1)[0]
    hymn_tab = source.split("def _hymn_tab", 1)[1].split("def _media_tab", 1)[0]
    media_tab = source.split("def _media_tab", 1)[1].split("def _refresh_media_library", 1)[0]
    for body in (bible_tab, hymn_tab, media_tab):
        assert "QScrollArea()" in body
        assert "scroll.setWidgetResizable(True)" in body
        assert "Qt.ScrollBarAlwaysOff" in body
        assert "Qt.ScrollBarAsNeeded" in body
        assert "scroll.setWidget(content)" in body
    assert "content.setMinimumHeight(content.sizeHint().height())" in bible_tab
    # Hymns/Media use split panes and a short resizable controls viewport.
    # Restoring a fixed content-derived minimum would undo that layout.
    for body in (hymn_tab, media_tab):
        assert "QSplitter(Qt.Orientation.Vertical)" in body
        assert "splitter.setChildrenCollapsible(False)" in body
        assert "scroll.setMinimumHeight(80)" in body
        assert "scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)" in body


def test_audio_monitoring_localization_terminology(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'settings.audio.obs_audio_monitoring' in source
    assert 'settings.audio.obs_audio_monitoring_note' in source
    english = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))
    german = json.loads((project_root / "locales" / "supplements" / "de-DE.json").read_text(encoding="utf-8"))
    assert english["settings"]["audio"]["obs_audio_monitoring"].startswith("OBS Audio Monitoring")
    assert german["settings"]["audio"]["obs_audio_monitoring"].startswith("OBS-Audiomonitoring")

def test_kde_native_dialog_warning_suppression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'kf.kio.widgets.kdirmodel.warning=false' in source
    assert 'if not sys.platform.startswith(\"linux\"):' in source
    assert 'QT_LOGGING_RULES' in source
    assert '_configure_qt_logging()' in source
    assert 'DontUseNativeDialog' not in source


def test_qtwebengine_retired_regression(project_root: Path) -> None:
    main = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    native = (project_root / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")
    cef = (project_root / "chi_rho_studio" / "cef_custom_html.py").read_text(encoding="utf-8")
    server = (project_root / "chi_rho_studio" / "server.py").read_text(encoding="utf-8")
    run_sh = (project_root / "run.sh").read_text(encoding="utf-8")
    run_bat = (project_root / "run.bat").read_text(encoding="utf-8")

    source_setup = (project_root / "packaging/source_setup.py").read_text(encoding="utf-8")

    for source in (main, native, run_sh, run_bat, source_setup):
        assert "QtWebEngine" not in source
        assert "QWebEngine" not in source
    assert "QTWEBENGINE_CHROMIUM_FLAGS" not in main
    assert "LocalHtmlLifecycleWatchdog" not in main
    assert "LocalHtmlPreloadTracker" in main
    assert "class CefSettingsPreviewHost" in cef
    assert "create_settings_preview_host" in cef
    assert "create_settings_preview_channel" in server
    assert "set_settings_preview_state" in server
    assert "/api/settings-preview-state" in server
    assert "QtMultimediaWidgets" in source_setup
    assert "--disable-gpu" not in main
    assert "QT_QUICK_BACKEND" not in main


def test_settings_color_field_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    picker = source.split("class ColorPickerField", 1)[1].split(
        "class ColorSwatchField", 1
    )[0]
    color_field = source.split("class ColorField", 1)[1].split(
        "class ObsTransitionField", 1
    )[0]
    assert "self.translator" not in picker
    assert "self.swatch = QPushButton()" in picker
    assert "self.hex_entry = QLineEdit(self._color)" in picker
    assert "self.entry = self.hex_entry" in picker
    assert 'self.hex_entry.setPlaceholderText("#RRGGBB")' in picker
    assert 're.fullmatch(r"#[0-9A-Fa-f]{6}"' in picker
    assert "class ColorField(ColorPickerField)" in source
    assert 'choose_title="Choose Theme Color"' in color_field
    assert "QPushButton(str(choose_label" not in source
    assert 'ColorField("#173A5E")' in source
    assert 'ColorField("#173A5E",' not in source




def test_language_restart_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "QTimer.singleShot(0, self._restart_application)" in source
    assert "QProcess.startDetached" not in source
    assert "os.execv(sys.executable, argv)" in source
    assert (
        source.index("initial_locale = self.application_language.startup_locale")
        < source.index('self.i18n = TranslationManager(self.root / "locales", initial_locale)')
        < source.index("self._build_ui()")
    )

    prompt_policy = source.split("def _session_prompts_on_exit_or_restart", 1)[1].split(
        "def _update_window_title", 1
    )[0]
    assert 'if context == "restart":' in prompt_policy
    assert "return False" in prompt_policy

    load_session_body = source.split("def _load_session", 1)[1].split(
        "def _set_combo_data", 1
    )[0]
    assert load_session_body.index("if resume_session_once:") < load_session_body.index("elif self._session_uses_startup_plan():")
    resume_branch = load_session_body.split("if resume_session_once:", 1)[1].split("elif self._session_uses_startup_plan():", 1)[0]
    assert "_restore_queue_from_session_payload(payload)" in resume_branch

    restart_body = source.split("def _restart_application", 1)[1].split(
        "def _prompt_exact_bible_action", 1
    )[0]
    assert '_confirm_service_plan_change(\n            context="restart"' in restart_body
    assert "self._restart_in_progress = True" in restart_body
    assert 'application.setProperty("chiRhoRestartRequested", True)' in restart_body
    assert "closed = self.close()" in restart_body
    assert "application.exit(0)" in restart_body
    assert "self.hide()" not in restart_body
    assert "self.server.stop()" not in restart_body

    run_body = source.split("def run() -> int:", 1)[1]
    assert "exit_code = app.exec()" in run_body
    assert 'if bool(app.property("chiRhoRestartRequested")):' in run_body
    assert run_body.index("exit_code = app.exec()") < run_body.index("os.execv(sys.executable, argv)")
    assert "sys.stdout.flush()" in run_body
    assert "sys.stderr.flush()" in run_body

    close_body = source.split("def closeEvent", 1)[1].split(
        "def _open_startup_workspace", 1
    )[0]
    assert '_confirm_service_plan_change(context="exit")' in close_body
    assert "self._shutdown_in_progress = True" in close_body
    assert "self.presentation_windows.clear()" in close_body
    assert "QTimer.singleShot(0, application.quit)" in close_body
    assert "app.setQuitOnLastWindowClosed(True)" in source

    server_source = (project_root / "chi_rho_studio" / "server.py").read_text(
        encoding="utf-8"
    )
    stop_body = server_source.split("def stop(self)", 1)[1]
    assert "self.thread = None" in stop_body
    assert "thread.join(timeout=2.0)" in stop_body

    workspace_body = source.split("def _change_workspace", 1)[1].split(
        "def _restart_application", 1
    )[0]
    assert workspace_body.index("_confirm_service_plan_change()") < workspace_body.index(
        "self.workspace.checkpoint()"
    )
    assert "self._restart_application(confirm_service_plan=False)" in workspace_body

def _python_method_source(source: str, class_name: str, method_name: str) -> str:
    """Locate a production method without depending on adjacent method order."""
    import ast
    tree = ast.parse(source)
    owner = next(node for node in tree.body
                 if isinstance(node, ast.ClassDef) and node.name == class_name)
    method = next(node for node in owner.body
                  if isinstance(node, ast.FunctionDef) and node.name == method_name)
    return ast.get_source_segment(source, method)


def test_presentation_geometry_regression(project_root: Path) -> None:
    source = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    assert "Presentation is the in-person audience output" in source
    assert 'role === "presentation"' in source
    assert 'function resolvedCardGeometry(state, targetRole = role)' in source
    assert 'const presentationText = targetRole === "presentation"' in source
    geometry = source.split('function resolvedCardGeometry', 1)[1].split('function continuousUsesContext', 1)[0]
    compact_geometry = "".join(geometry.split())
    assert 'constposition=(presentationText||(targetRole==="presentation"&&state.content_type==="announcement"))?"center":requestedPosition;' in compact_geometry
    assert 'constpresentationSize=state.presentation_card_size==="fullscreen"?"fullscreen":"large";' in compact_geometry
    assert 'constsize=(presentationText||presentationMedia)?presentationSize:(parallelAutoHeight?"large":requestedSize);' in compact_geometry
    fullscreen = source.split('function resolvedMediaFullscreen', 1)[1].split('function resolvedCardGeometry', 1)[0]
    assert 'state.video_mode === "fullscreen"' in fullscreen
    assert 'resolvedVisualRole(state, targetRole) === "presentation"' in fullscreen
    assert 'state.presentation_card_size === "fullscreen"' in fullscreen
    assert 'content-announcement.announcement-framed #cardDecorationHost' in source
    assert 'the media itself is the card' in source
    assert "--stage-width: 1920px;" in source
    assert "--stage-height: 1080px;" in source
    aspect = source.split("function applyAspectRatio(", 1)[1].split("function resolvedMediaFullscreen", 1)[0]
    assert 'stage.dataset.aspectRatio = "16:9";' in aspect
    assert 'document.documentElement.style.setProperty("--stage-width", "1920px")' in aspect
    assert 'document.documentElement.style.setProperty("--stage-height", "1080px")' in aspect
    assert "requestAnimationFrame(fitStage)" in aspect
    assert ".position-top .content-window" in source
    assert ".position-bottom .content-window" in source
    assert ".position-left .content-window" in source
    assert ".position-right .content-window" in source


def test_continuous_scroll_and_presentation_background_regression(project_root: Path) -> None:
    source = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    state_source = (project_root / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")
    server_source = (project_root / "chi_rho_studio" / "server.py").read_text(encoding="utf-8")
    assert 'function renderTokenizedText' in source
    assert 'function safeFocusedScrollTarget' in source
    assert 'function fitSingleSectionToViewport' in source
    assert 'function fitVerseModeText' in source
    assert 'function applyContinuousFocusState' in source
    assert 'function scheduleContinuousPostRenderSettle(expectedRevision = null)' in source
    delayed_fit = source[source.index('function runVerseModeTextFit'):source.index('function scheduleVerseModeTextFit')]
    assert 'if (snapshot.scroll_mode === "continuous")' in delayed_fit
    # Delayed Continuous refits now settle synchronously, clearing padding
    # before fitting and restoring focus/scroll in the same task.
    assert 'settleContinuousScrollNow(snapshot);' in delayed_fit
    assert 'settleContinuousScrollNow(currentState);' in source
    assert 'function applyContinuousScrollState' in source
    assert 'role === "presentation"' in source
    assert 'continuous-context-dim' in source
    assert 'continuous-focus-hidden' in source
    assert 'stage.classList.add("continuous-compact")' in source
    assert 'content.dataset.continuousCompact = "true"' in source
    assert 'fitVerseModeText(state)' in source
    assert 'single-section-fit' in source
    assert 'function continuousUsesContext(state, targetRole = role)' in source
    assert 'const presentation = resolvedCardGeometry(state, "presentation")' in source
    assert 'Math.floor(presentation.width * 0.90)' in source
    assert 'Math.floor(presentation.height * 0.90)' in source
    assert 'const widthQualifies = current.size === "auto_width" || current.width >= minimumWidth;' in source
    assert 'return widthQualifies && current.height >= minimumHeight;' in source
    assert 'resolvedContentAnchor' in source
    fitter = source[source.index('function fitSingleSectionToViewport'):source.index('function fitVerseModeText')]
    assert 'content.scrollHeight > viewport.clientHeight + 1' in fitter
    assert 'item.style.display = "none"' in fitter
    assert 'active.classList.add("single-section-fit")' in fitter
    assert 'def step_continuous_focus(' in state_source
    assert 'def set_continuous_focus_index(' in state_source
    assert 'if path == "/api/continuous-step":' in server_source
    assert 'if path == "/api/continuous-top":' in server_source
    assert 'if path == "/api/presentation-window":' not in server_source
    theme = source.split('function visualThemeForState', 1)[1].split('function effectiveReadingState', 1)[0]
    assert 'if (usesIdleTheme(state))' in theme
    assert 'presentationVisualRole(state) && state.presentation_theme_mode !== "follow"' in theme
    assert '(state.presentation_theme || state.church_theme || {}) : (state.church_theme || {})' in theme
    assert 'const visualTheme = visualThemeForState(state)' in source
    assert 'applyThemeVariables(stage, visualValues)' in source
    assert 'applyThemeVariables(designLayer, visualValues)' in source
    assert 'stage.style.background = (presentationVisualRole(state) || usesIdleTheme(state)) ? background : "transparent"' in source
    assert 'body.presentation #stage { background: var(--presentation-background); }' in source
    assert 'presentation-bg-dark' not in source
    assert 'presentation-bg-light' not in source


def test_unified_output_navigation_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    state_source = (project_root / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")
    assert 'self.up_button = QPushButton(self.i18n.tr("preview.up", "▲"))' in source
    assert 'self.down_button = QPushButton(self.i18n.tr("preview.down", "▼"))' in source
    assert 'self.line_up_button' not in source
    assert 'self.page_up_button' not in source
    assert 'self.verse_back_button' not in source
    assert 'def navigate_to_top' in source
    assert 'def navigate_output' in source
    assert 'def _refresh_output_navigation_indicator' in source
    assert 'self.output_navigation_indicator = ClickableLabel("▲ ▼", panel)' in source
    assert 'active = text_output and shortcut_active and active_window' in source
    assert 'remote is not None and remote.isActiveWindow()' in source
    assert 'border: 1px solid #153d51' in source
    assert 'applicationStateChanged.connect' in source
    assert 'Output keys active' not in source
    assert 'Focused control' not in source
    assert 'self.state.step_continuous_focus(direction)' in source
    assert 'self.state.return_to_navigation_home()' in source
    assert '("output_previous", "settings.shortcuts.output_previous"' in source
    assert '("output_previous_page", "settings.shortcuts.output_previous_page"' in source
    assert '("output_next", "settings.shortcuts.output_next"' in source
    assert '("output_next_page", "settings.shortcuts.output_next_page"' in source
    assert '("output_home", "settings.shortcuts.output_home"' in source
    assert '("focus_output_preview", "settings.shortcuts.focus_output_preview"' in source
    assert '"Ctrl+Shift+P"' in source
    assert 'self.output_navigation_indicator.clicked.connect(self._focus_output_preview)' in source
    assert 'def _focus_output_preview' in source
    assert 'def _show_selected_queue_item_from_mouse' in source
    assert 'self._focus_output_preview()' in source
    assert 'def _activate_quick_output_slot_from_mouse' in source
    assert 'button_type in {"quick_action", "quick_recall"}' in source
    assert 'QApplication.activePopupWidget()' in source
    assert 'def select_queue_item' in source
    assert 'Select another queue row for editing without taking it live.' in source
    assert 'def set_active_verse_index' in state_source
    renderer = (project_root / 'templates' / 'standard_renderer' / 'index.html').read_text(encoding='utf-8')
    assert 'ArrowUp' in renderer and 'ArrowDown' in renderer
    assert '/api/continuous-step' in renderer
    assert '/api/continuous-top' in renderer
    assert '/api/verse-top' in renderer

def test_modular_scene_style_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    assert '"Appearance"' in source
    assert "class AppearancePreviewPanel" in source
    assert "self._preview_publish_revision = 0" in source
    assert 'state["revision"] = self._preview_publish_revision' in source
    assert 'state["content_revision"] = self._preview_publish_revision' in source
    assert "class SceneStyleEditor" in source
    assert '"Theme"' in source
    assert '"Bible Scene"' in source
    assert '"Hymn Scene"' in source
    assert '"Media Scene"' in source
    assert '"Idle / Logo"' in source
    assert 'def _appearance_workspace(self, values: dict) -> QWidget' in source
    assert 'def _wrap_appearance_center_page' in source
    assert 'self.appearance_center_stack = QStackedWidget' in source
    assert 'self.appearance_preview = AppearancePreviewPanel' in source
    assert 'def prewarm(self) -> None' in source
    # Settings now paints before constructing only the selected expensive page.
    show = _python_method_source(source, "SettingsDialog", "showEvent")
    load = _python_method_source(source, "SettingsDialog", "_load_current_settings_page")
    assert 'QTimer.singleShot(0, self._load_current_settings_page)' in show
    assert 'self.settings_stack.currentIndex()' in load
    assert 'content = factory()' in load
    assert 'self._attach_settings_page_content(content)' in load
    assert 'self._cef_manager.unregister_settings_preview_host(preview)' in source
    assert 'layout.addWidget(self.appearance_preview, 0)' in source
    assert 'layout = QVBoxLayout(workspace)' in source
    assert 'layout.addWidget(self.appearance_center_stack, 1)' in source
    assert 'embedded_preview=False' in source
    assert '"Theme Preview"' in source
    assert '"Presentation Preview"' in source
    assert '"Scene Theme"' in source
    assert '"Sample Text"' in source
    assert '"Sample Media"' in source
    assert 'settings_preview_as_presentation' in renderer
    assert '"Preview content"' in source
    assert '"The preview remains visible while the settings below scroll.' in source
    assert '"Settings for selected page"' in source
    assert 'self.background_combo = QComboBox()' in source
    assert 'self.card_combo = QComboBox()' in source
    assert 'self.content_anchor_combo = QComboBox()' in source
    assert 'self.text_alignment_combo = QComboBox()' in source
    assert 'self.background_animate_check' in source
    assert 'self.background_reduced_motion_check' in source
    assert 'self.background_intensity_slider' in source
    assert 'self.background_auto_dim_check' in source
    assert 'self.background_dim_strength_slider' in source
    # Background motion/intensity now belong to Library Details rather than
    # duplicate Appearance controls. The compatibility widgets still exist for
    # older saved settings, but both Scene and fixed Presentation backgrounds
    # resolve their visual behavior from the selected package's visual_defaults.
    assert 'def _scene_style_with_background_visual_defaults(' in source
    assert 'def _presentation_appearance_with_background_visual_defaults(' in source
    assert 'self.background_motion_group.setVisible(False)' in source
    assert 'allowed_directions = set(capabilities.get("directions", []))' in source
    assert 'self.card_size_combo = QComboBox()' in source
    assert 'self.card_width_spin = QSpinBox()' in source
    assert 'self.card_height_spin = QSpinBox()' in source
    assert 'self.card_fill_edge_check = QCheckBox' in source
    assert 'self.preview: QWidget | None = None' in source
    assert 'def _ensure_preview(self) -> None' in source
    assert 'QTimer.singleShot(0, self._ensure_preview)' in source
    assert 'create_settings_preview_channel()' in source
    assert 'create_settings_preview_host' in source
    assert 'settings_token' in renderer
    assert 'pollSettingsPreviewState' in renderer
    assert '/api/settings-preview-state' in renderer
    assert 'def build_preview_state(self, preview_theme: dict | None = None)' in source
    assert 'def _church_theme_preview_state' not in source
    sample = _python_method_source(source, "SettingsDialog", "_appearance_bible_preview_sample")
    assert 'self.database.preview_passage(abbreviation, verse_limit=7, longest=long_example)' in sample
    assert 'self.database.preview_passage("", verse_limit=7, longest=long_example)' in sample
    assert 'self.hymn_database.preview_hymn(' in source
    assert 'settings.appearance.no_bible_available' in source
    assert 'settings.appearance.no_hymn_available' in source
    assert 'state["active_verse_index"] = len(verses) // 2 if verses else 0' in source
    assert 'def _idle_preview_state' in source
    assert 'def _idle_preview_logo_url' in source
    assert 'value.startswith(("/user-assets/", "http://", "https://", "data:"))' in source
    assert 'base64.b64encode(resolved.read_bytes()).decode("ascii")' in source
    assert 'logo_url = self._idle_preview_logo_url()' in source
    assert 'def _refresh_scene_style_preview_themes(self)' in source
    assert 'window.ChiRhoSettingsPreview' in renderer
    assert 'const continuousTextPreview = state.scroll_mode === "continuous"' in renderer
    settings_preview_block = renderer.split('window.ChiRhoSettingsPreview = {', 1)[1].split('window.dispatchEvent', 1)[0]
    assert 'render(state, {scheduleTextFit: !continuousTextPreview});' in settings_preview_block
    assert 'scheduleContinuousPostRenderSettle(Number(state.revision || 0));' in settings_preview_block
    assert 'role !== "settings-preview"' in renderer
    # Native Rain was retired; optional DLC must use confined package workers.
    assert 'buildGentleRainDrops' not in renderer
    assert 'function startWorkerBackground(url)' in renderer
    assert 'function releaseWorkerBackground()' in renderer
    assert 'function syncWorkerBackground(' in renderer
    assert 'frame.sandbox="allow-scripts allow-same-origin"' in renderer
    assert 'window.addEventListener("pagehide",()=>{if(workerBackground.url)releaseWorkerBackground();});' in renderer
    assert '!hasCardPosition && legacyLayout === layout' in renderer
    bundled = project_root / "chi_rho_studio/component_packages/bundled/backgrounds"
    assert {p.parent.name for p in bundled.glob("*/manifest.json")} == {
        "transparent", "single_color", "two_color_gradient", "gradient", "stars"
    }
    poll = renderer.split('async function pollState()', 1)[1].split('if (role !== "settings-preview") pollState();', 1)[0]
    assert 'setTimeout(pollState, 100);' in poll



def test_passage_boundary_navigation_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "Move only inside the active Bible passage or hymn; never cross a queue boundary." in source
    assert "Explicitly take the next queued item; verse controls never call this." in source
    assert "if not was_idle and self.state.step_verse(1)" not in source
    assert '("queue_previous", "settings.shortcuts.queue_previous"' in source
    assert '("queue_next", "settings.shortcuts.queue_next"' in source
    assert '"queue_previous": lambda: self.select_queue_item(-1)' in source
    assert '"queue_next": lambda: self.select_queue_item(1)' in source
    assert '"output_previous": lambda: self.navigate_output(-1)' in source
    assert '"output_next": lambda: self.navigate_output(1)' in source
    assert '"output_home": self.navigate_to_top' in source
    assert 'sequences = ["Ctrl+Return", "Ctrl+Enter"]' in source
    assert '"take_selected": self.show_selected_queue_item' in source
    assert '"take_next": self.take_next' in source
    assert 'Qt.Key_Left' in source and 'Qt.Key_Right' in source
    assert '"Ctrl+Right"' not in source
    assert '"Ctrl+Left"' not in source
    assert '"preview.end_of_passage"' in source
    assert '"preview.passage_complete_next"' in source
    assert '"queue.end_reached"' in source
    assert '"queue.up_next"' in source
    assert "_is_text_entry_widget" in source


def test_focus_aware_list_navigation_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "QAbstractItemView" in source
    assert "def _is_item_navigation_widget" in source
    assert "ITEM_VIEW_NAVIGATION_SHORTCUT_IDS" in source
    refresh = source.split("def _refresh_operator_shortcuts", 1)[1].split("def _selection_panel", 1)[0]
    assert "item_navigation = self._is_item_navigation_widget(current)" in refresh
    assert "shortcut_id in ITEM_VIEW_NAVIGATION_SHORTCUT_IDS" in refresh
    assert "shortcut.setEnabled(enabled)" in refresh


def test_stable_completion_notice_geometry(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "self.active_verse_label.setMinimumHeight(36)" in source
    assert "self.passage_boundary_label.setMinimumHeight(34)" in source
    assert "self.passage_boundary_label.setVisible(True)" in source
    assert "def _active_notice_style" in source
    assert "def _boundary_notice_style" in source
    assert "border: 1px solid transparent" in source
    assert "self.passage_boundary_label.setVisible(False)" not in source



def test_shared_queue_actions_and_hymn_order_layout(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'self.selection_tabs = QTabWidget()' in source
    assert 'self.selection_add_next_button.clicked.connect(self._add_prepared_next)' in source
    assert 'self.selection_update_button.clicked.connect(self._update_prepared_selection)' in source
    assert 'self.selection_add_end_button.clicked.connect(self._add_prepared_end)' in source
    assert 'self.selection_update_take_button.clicked.connect(self._update_and_take_prepared_selection)' in source
    assert 'def _active_selection_is_hymn' not in source
    assert 'def _active_selection_type' in source
    assert 'def _bible_uses_smart_reference' not in source
    assert source.count('QPushButton(self.i18n.tr("bible.add_next", "Add Next"))') == 0
    assert 'arrangement_group = QGroupBox(self.i18n.tr("hymns.arrangement", "Hymn Order"))' in source
    assert 'arrangement_controls = QHBoxLayout()' in source
    assert 'arrangement_buttons = QVBoxLayout()' in source
    assert 'def _configure_compact_button(' in source
    assert 'QStyle.ContentsType.CT_PushButton' in source
    assert 'Qt.TextElideMode.ElideRight' in source
    assert 'selection_panel.setMinimumWidth(385)' in source
    assert 'queue_panel.setMinimumWidth(280)' in source
    assert '_refresh_workspace_width_debug' not in source
    assert 'setWorkspacePanelWidths' not in source
    assert 'preview_panel.setMinimumWidth(420)' in source
    assert 'self._operator_workspace_splitter.setSizes([280, 1040])' in source
    assert 'splitter.setSizes([385, 1295])' in source
    assert 'self.i18n.tr("hymns.select_all", "Check All")' in source
    assert 'self.i18n.tr("hymns.clear_all", "Uncheck All")' in source
    assert 'self.queue_list = ServiceQueueList()' in source
    assert 'self.queue_list.currentRowChanged.connect(self._queue_selection_changed)' in source
    assert 'self.queue_list.itemDoubleClicked.connect' in source
    assert 'self.queue_list.rowReordered.connect(self._queue_row_dragged)' in source
    assert 'class ServiceQueueList(QListWidget):' in source
    assert 'self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)' in source
    assert 'self.setDropIndicatorShown(True)' in source
    assert 'mime = self.model().mimeData([self.currentIndex()])' in source
    assert 'self.setDefaultDropAction(Qt.DropAction.CopyAction)' in source
    assert 'def _reorder_queue_row(self, source_row: int, drop_row: int) -> None:' in source
    assert 'if item is live_item' in source
    assert 'self._show_selected_queue_item_from_mouse' in source
    assert 'def _load_bible_queue_item_into_editor' in source
    assert 'def _load_hymn_queue_item_into_editor' in source
    assert '"arrangement_items": arrangement_items' in source




def test_queue_editing_and_bible_passage_layout(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'self.i18n.tr("bible.passage_group", "Bible Passage")' in source
    assert 'self.i18n.tr("bible.quick_add", "Passage")' in source
    assert 'self.i18n.tr("bible.live", "Show")' in source
    assert 'self.reference_live_button.clicked.connect(self.quick_live)' in source
    assert '("show_bible", "settings.shortcuts.show_bible", "Show Bible", "Shift+Enter"),' in source
    assert '"show_bible": self.quick_live,' in source
    assert 'elif shortcut_id == "show_bible":' in source
    assert 'sequences = ["Shift+Return", "Shift+Enter"]' in source
    assert 'enabled = self._bible_reference_has_focus(current)' in source
    assert 'def quick_live(self) -> None:' in source
    live_body = source.split('def quick_live(self) -> None:', 1)[1].split('def quick_add_next', 1)[0]
    assert 'self._show_item(item)' in live_body
    assert 'self.queue.insert' not in live_body
    assert 'self.queue.append' not in live_body
    assert 'self._focus_output_preview()' in live_body
    assert 'self._live_reference_active = True' in live_body
    assert 'Smart Reference"))' not in source
    assert 'Browse Bible"))' not in source
    assert 'def _sync_reference_from_selectors' in source
    assert 'def _replace_selected_queue_item(self, item: dict, take_live: bool = False)' in source
    assert 'if take_live:' in source
    assert 'status.updated_and_taken' in source
    controls = (project_root / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")
    assert '"Next ▶"' in controls
    assert '"TAKE NEXT ITEM ▶▶"' not in source
    assert '"TAKE NEXT ITEM ▶▶"' not in controls


def test_bible_display_modes_and_apply_all_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'self.display_mode_combo = QComboBox()' in source
    assert '"Single translation"' in source
    assert '"Parallel translation"' in source
    assert '"Biblical Source Texts"' in source
    assert 'self.apply_display_mode_all_button' in source
    assert 'def _apply_display_mode_to_queue' in source
    assert 'item["display_mode"] = self.display_mode' in source
    assert 'self.tabs.addTab(self._parallel_tab' not in source
    assert 'self.parallel_button = QPushButton' not in source
    assert 'menu.parallel_toggle' not in source

def test_hymn_ui_and_renderer_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "Search by title, hymn/page number, first line, author, or lyrics" in source
    hymn_tab = source.split("    def _hymn_tab", 1)[1].split("    def _media_tab", 1)[0]
    assert 'self.i18n.tr("hymns.manage_library", "Manage…")' in hymn_tab
    assert 'self.i18n.tr("hymns.new", "New Hymn")' not in hymn_tab
    assert 'self.i18n.tr("hymns.edit", "Edit Hymn")' not in hymn_tab
    assert 'self.i18n.tr("hymns.delete", "Delete")' not in hymn_tab
    assert 'self.i18n.tr("hymns.import_markdown", "Import Markdown")' not in hymn_tab
    assert 'self.i18n.tr("hymns.export_markdown", "Export Markdown")' not in hymn_tab
    assert "def _hymn_library_page" in source
    hymn_settings = source.split("    def _hymn_library_page", 1)[1].split(
        "    def hymn_library_changed", 1
    )[0]
    assert "self.hymn_library_table = CheckableTableWidget(0, 7)" in hymn_settings
    assert '"hymns.additional_details", "Details"' in hymn_settings
    assert "hymn_header = CheckableHeaderView(" in hymn_settings
    assert "hymn_header.toggleRequested.connect(self._settings_set_all_hymn_checks)" in hymn_settings
    assert "header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)" in hymn_settings
    assert "def _settings_set_all_hymn_checks" in hymn_settings
    assert "def _refresh_settings_hymn_header_checkbox" in hymn_settings
    assert "hymn_library_check_all_button" not in hymn_settings
    assert "def _checked_settings_hymn_ids" in hymn_settings
    assert "def _settings_show_hymn_details" in hymn_settings
    assert "class HymnEditorDialog(QDialog)" in source
    assert "def _settings_show_hymn_details(" in source
    assert "self, hymn_id: int | tuple[str, int]" in source
    assert "self._settings_edit_hymn(hymn_id)" in source
    assert 'tr("hymns.required_fields_note", "* Required fields")' in source
    assert 'self.validation_label.setVisible(True)' in source
    assert 'form.addRow(f\'{tr("hymns.title", "Title")} *\'' in source
    assert "database_path = QLineEdit" not in hymn_settings
    assert 'self.translator.tr("hymns.export_selected", "Export Selected…")' in hymn_settings
    assert 'self.translator.tr("hymns.delete_selected", "Delete Selected")' in hymn_settings
    assert "def hymn_library_changed" in source
    assert "def _selected_hymn_queue_item" in source
    assert "def add_hymn_next" in source
    assert "END OF HYMN" in source
    assert "NEXT ITEM" in source
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    assert 'stage.classList.toggle("content-hymn"' in renderer
    assert ".content-hymn .verse-block { white-space: pre-line; }" in renderer
    assert ".content-hymn .verse-block.paragraph { padding-top: 0; }" in renderer
    assert 'state.content_type === "hymn"' in renderer
    assert "function scheduleVerseModeTextFit(state)" in renderer
    assert "function cancelVerseModeTextFit()" in renderer
    assert "scheduleVerseModeTextFit(state);" in renderer
    assert 'content.style.removeProperty("font-size")' in renderer
    assert "function resetVerseModeTypography()" in renderer
    assert "setTimeout(() =>" in renderer
    assert "ResizeObserver" in renderer
    assert "destination Scene Style" in renderer
    assert "line_spacing" in renderer



def test_hymn_title_page_and_footer_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    state_source = (project_root / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")

    hymn_tab = source.split("    def _hymn_tab", 1)[1].split("    def _media_tab", 1)[0]
    assert 'self.i18n.tr("hymns.title_page", "Title Page")' in hymn_tab
    assert 'self.i18n.tr("hymns.title_page_none", "None")' in hymn_tab
    assert 'self.i18n.tr("hymns.title_page_title", "Show Title")' in hymn_tab
    assert 'self.i18n.tr("hymns.title_page_number", "Show Page Number")' in hymn_tab
    assert '"title_and_number"' in hymn_tab

    selected_body = source.split("def _selected_hymn_queue_item", 1)[1].split(
        "def add_hymn_next", 1
    )[0]
    assert '"hymn_title_page_mode": title_page_mode' in selected_body
    assert '"hymn_title_page": True' in selected_body
    assert '"hymn_number": number' in selected_body
    assert 'if title_page_mode != "none"' in selected_body
    assert '"paragraph_start": 0' in selected_body

    load_body = source.split("def _load_hymn_queue_item_into_editor", 1)[1].split(
        "def _queue_panel", 1
    )[0]
    assert 'item.get("hymn_title_page_mode", "none")' in load_body
    assert 'verse.get("hymn_title_page", False)' in load_body
    show_body = source.split("def _show_item", 1)[1].split(
        "def _scene_component_urls", 1
    )[0]
    assert "state_item = copy.deepcopy(item)" in show_body

    assert 'function renderHymnSection(verse, state)' in renderer
    assert 'function hymnFooterText(state, activeVerse)' in renderer
    assert 'parts.join(" · ")' in renderer
    assert '.content-hymn .reference-bar { justify-content: center; }' in renderer
    assert '.content-hymn .translation { display: none; }' in renderer
    hymn_render = renderer.split("function renderHymnSection", 1)[1].split(
        "function hymnFooterText", 1
    )[0]
    assert 'verse.verse_label' not in hymn_render
    assert 'verse-number' not in hymn_render
    assert 'hymn-title-page-title' in hymn_render
    assert 'hymn-title-page-number' in hymn_render

    assert '"hymn_title_page_mode": "none"' in state_source
    assert 'item.get("hymn_number_label", "")' in state_source

    en_locale = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))
    ru_locale = json.loads((project_root / "locales" / "ru-RU.json").read_text(encoding="utf-8"))
    es_locale = json.loads((project_root / "tests" / "fixtures" / "locales" / "es-US.json").read_text(encoding="utf-8"))
    assert en_locale["hymns"]["hymn_number_display"] == "Hymn {number}"
    assert es_locale["hymns"]["hymn_number_display"] == "Himno {number}"
    assert en_locale["hymns"]["title_page_title_number"] == "Show Both"
    assert ru_locale["hymns"]["title_page_title"] == "Название гимна"
    assert ru_locale["hymns"]["title_page_number"] == "Номер страницы"
    assert ru_locale["hymns"]["title_page_title_number"] == "Оба"

    state = OutputState()
    state.show(
        {
            "type": "hymn",
            "reference": "Amazing Grace",
            "hymn_title": "Amazing Grace",
            "hymn_number": "41",
            "hymn_number_label": "Hymn 41",
            "hymn_title_page_mode": "title_and_number",
            "verses": [
                {
                    "verse": 0,
                    "verse_label": "Title Page",
                    "text": "",
                    "hymn_title_page": True,
                },
                {
                    "verse": 1,
                    "verse_label": "Verse 1",
                    "text": "Amazing grace!",
                },
            ],
        }
    )
    snapshot = state.snapshot()
    assert snapshot["hymn_title"] == "Amazing Grace"
    assert snapshot["hymn_number"] == "41"
    assert snapshot["hymn_number_label"] == "Hymn 41"
    assert snapshot["hymn_title_page_mode"] == "title_and_number"
    assert snapshot["verses"][0]["hymn_title_page"] is True

def test_media_ui_and_renderer_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    library_source = (project_root / "chi_rho_studio" / "media_library.py").read_text(encoding="utf-8")
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    assert 'self.selection_tabs.addTab(self._media_tab()' in source
    assert 'def _media_library_page' in source
    assert 'def media_library_changed' in source
    assert 'def _selected_media_queue_item' in source
    assert '"type": "media"' in source
    assert '"type": "transparent_blank"' in source
    assert 'self.transparent_button' in source
    assert 'self.i18n.tr("main.transparent_blank", "Transparent Blank")' in source
    assert 'Hide Overlay' not in source
    assert 'overlay_button' not in source
    assert 'class MediaLibrary' in library_source
    assert 'media_library.json' in library_source
    assert 'schema_version' in library_source
    assert 'local_html' in library_source
    assert 'announcement-fullscreen' in renderer
    assert 'announcement-framed' in renderer
    assert 'mediaImage' in renderer
    assert 'mediaHtml' in renderer
    assert 'media-kind-image' in renderer
    assert 'media-kind-html' in renderer
    assert 'content-announcement.media-kind-video .announcement-frame' in renderer
    assert 'content-announcement.media-kind-image .media-image-frame' in renderer
    assert 'content-announcement.media-kind-html .media-html-frame' in renderer
    assert '.media-image-frame img { object-fit: contain; }' in renderer
    assert '.video-fit-cover .media-image-frame img' not in renderer
    assert '.video-fit-stretch .media-image-frame img' not in renderer
    assert 'mediaKind === "video" && videoFit === fit' in renderer
    assert 'mediaKind === "image" ? (state.media_fit || "contain")' not in renderer
    assert 'item["display"] = {"fit": "contain"}' not in library_source
    assert 'self.media_aspect_ratio_combo = QComboBox()' not in source
    geometry_controls = _python_method_source(source, "SceneStyleEditor", "_refresh_card_geometry_controls")
    assert 'media = self.content_type == "announcement"' in geometry_controls
    assert 'self.card_height_spin.setEnabled(not media' in geometry_controls
    assert 'self.card_height_spin.setVisible(not calculated and not media)' in geometry_controls
    assert '"settings.styles.media_position", "Media position"' in source
    assert '"settings.styles.media_area", "Media Area"' in source
    assert '"settings.styles.width", "Width"' in source
    assert 'Height is calculated automatically as 16:9' in source
    # Audience Media is centered; Preview/OBS keep the selected anchor.
    assert 'constposition=(presentationText||(targetRole==="presentation"&&state.content_type==="announcement"))?"center":requestedPosition;' in "".join(renderer.split())
    geometry = renderer.split("function resolvedCardGeometry(", 1)[1].split("function continuousUsesContext", 1)[0]
    framed = geometry.split("if (framedMedia) {", 1)[1].split("} else {", 1)[0]
    # Equal percentage dimensions preserve the fixed stage's 16:9 ratio.
    assert "height = width;" in framed
    assert 'backdrop-filter: none !important;' in renderer
    assert 'card_id: "none"' in renderer
    assert 'card_stylesheet_url: ""' in renderer
    assert '.content-announcement.announcement-framed .media-frame {' in renderer
    assert 'position: absolute;\n  inset: 0;\n  width: 100%;\n  height: 100%;' in renderer
    assert '<div id="announcementFrame" class="media-frame announcement-frame">\n          <video id="announcementVideo" playsinline preload="auto"></video>\n        </div>' in renderer
    assert '<div id="mediaImageFrame" class="media-frame media-image-frame">' in renderer
    assert '<div id="mediaHtmlFrame" class="media-frame media-html-frame">' in renderer
    assert '.announcement-frame video {\n  width: 100%;\n  height: 100%;\n  display: block;' in renderer
    assert 'announcementVideo.style.display' not in renderer
    assert '.content-announcement.media-kind-image.announcement-fullscreen .content-window' not in renderer
    assert '.content-announcement.announcement-fullscreen .content-window {' in renderer
    assert 'background: #000 !important;' in renderer
    assert 'transparent-blank' in renderer
    assert 'state.video_loop' in renderer
    assert 'state.video_muted' in renderer
    assert 'announcementVideo.controls = false' in renderer
    assert 'announcement_playback_revision' in renderer
    assert 'serverClockOffsetSeconds' in renderer
    assert 'syncAnnouncementPlayback(state)' in renderer
    assert 'self.announcement_play_pause_button' in source
    assert 'self.announcement_seek_slider' in source
    assert 'self.preview.page().setAudioMuted(True)' not in source
    assert 'configure_internal_output_view' not in source
    assert source.count('PlaybackRequiresUserGesture') == 0
    assert 'function renderAnnouncementVideo(state)' in renderer
    assert 'const requestedVideo = state.video_url || "";' in renderer
    assert 'resolvedMediaKind(state)' in renderer
    assert 'isAnnouncementVideoState(state)' in renderer
    assert 'def _announcement_restart' in source
    assert 'class MediaImportDialog(QDialog)' in source
    assert 'self.translator.tr("media.name", "Name")' in source
    assert 'library = self._settings_media_managed_library()' in source
    assert 'library.import_file(' in source
    assert 'library.import_html_package(' in source
    assert 'presentation_transparent_blank_mode_combo' in source
    assert 'presentation_transparent_blank_image_combo' in source
    assert 'self.state.set_presentation_transparent_blank(' in source
    assert 'body.output.transparent-active #scaler' in renderer
    assert 'presentation-blank-view' in renderer
    assert 'state.presentation_transparent_blank_image_url' in renderer
    assert 'presentation-blank-image' in renderer
    assert 'def _announcement_seek_finished' in source
    assert 'class VideoAudioSettingsEditor(QWidget)' in source
    assert 'self.media_audio_editor = VideoAudioSettingsEditor(self.i18n)' in source
    assert 'self.translator.tr("media.volume_group", "Volume")' in source
    assert 'media.shared_volume_tooltip' in source
    assert 'Controls Presentation and OBS/browser audio together.' in source
    audio_editor = source.split("class VideoAudioSettingsEditor", 1)[1].split("class _HtmlSceneRadioChoiceEditor", 1)[0]
    assert "setVisible(" not in audio_editor
    assert 'volume_row.addWidget(self.output_volume_widget)' in audio_editor
    assert '"output_volume": volume' in audio_editor
    assert 'presentation_volume_widget' not in audio_editor
    assert 'self.video_defaults_editor' not in source
    assert 'self.media_save_defaults_button = QPushButton(' in source
    assert 'saved = media_library.update_video_defaults(' in source
    assert 'item["video_muted"] = audio["muted"]' in source
    assert 'item["video_output_volume"] = audio["output_volume"]' in source
    assert 'self.state.set_live_media_audio(' in source
    assert 'self.settings_media_table = CheckableTableWidget(0, 7)' in source
    assert 'class CheckableHeaderView(QHeaderView):' in source
    assert 'class CheckableTableWidget(QTableWidget):' in source
    assert 'if event.key() == Qt.Key_Space:' in source
    assert 'item.setCheckState(' in source
    assert 'Qt.CheckState.PartiallyChecked' in source
    assert 'self.translator.tr("media.additional_details", "Details")' in source
    assert 'self.translator.tr("media.bake_status", "Bake")' in source
    assert 'details_button.setIcon(_operator_icon("edit"))' in source
    assert '"status_missing" if missing else "status_ok"' in source
    assert 'media_header = CheckableHeaderView(' in source
    assert 'media_header.toggleRequested.connect(self._settings_set_all_media_checks)' in source
    assert 'header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)' in source
    assert 'def _settings_set_all_media_checks(self, checked: bool) -> None:' in source
    assert 'def _refresh_settings_media_header_checkbox(self) -> None:' in source
    assert 'settings_media_check_all_button' not in source
    assert 'self.settings_media_edit_button = QPushButton(' in source
    assert 'self.settings_media_edit_button.clicked.connect(self._settings_show_selected_media_details)' in source
    assert 'def _settings_media_visible_ids(' in source
    assert 'source: str | None = None' in source
    assert 'def _settings_media_double_clicked(self, row: int, column: int) -> None:' in source
    assert '_settings_media_name_editors' not in source
    assert 'settings_media_update_button' not in source
    assert 'self.translator.tr("media.original_filename", "Original filename")' in source
    assert 'name_item.setToolTip(display_name)' in source
    assert 'type_item.setToolTip(kind_name)' in source
    assert 'original_item.setToolTip(str(media.get("original_filename", "")))' in source
    assert 'self.translator.tr("media.managed_path", "Managed path")' in source
    assert 'self.translator.tr("media.file_status", "File status")' in source
    media_details = source.split("class MediaDetailsDialog(", 1)[1].split("class ScenePackageDetailsDialog", 1)[0]
    assert 'def selectable_label(' in media_details
    assert 'Qt.TextInteractionFlag.TextSelectableByMouse' in media_details
    assert 'Qt.TextInteractionFlag.TextSelectableByKeyboard' in media_details
    assert 'self.name_entry = QLineEdit()' in media_details
    assert 'self.name_entry.setText(str(self.media.get("title", "")))' in media_details
    assert 'self.scene_controls_group = QGroupBox(' in media_details
    assert 'manifest.get("controls", [])' in media_details
    assert 'self.scene_controls_group.setVisible(' in media_details
    assert 'else QLineEdit()' in media_details
    assert 'SceneDurationEdit(translator=self.translator)' in media_details
    assert 'editor = QCheckBox()' in media_details
    assert 'editor = QComboBox()' in media_details
    assert 'editor = QDoubleSpinBox()' in media_details
    assert '"scene_control_values": (' in media_details
    assert 'self._scene_control_values()' in media_details
    assert 'library.update_html_scene_values(' in source
    bake_status = _python_method_source(source, "MediaDetailsDialog", "_refresh_scene_bake_state")
    assert 'current_controls = self._scene_control_values()' in bake_status
    assert '!= self._loaded_scene_control_values' in bake_status
    assert 'include_scene_controls: bool = True' in media_details
    assert 'self.load_media(**payload)' in media_details
    assert '"video_loop": bool(item.get("video_loop", False))' in (project_root / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")
    state_source = (project_root / "chi_rho_studio/state.py").read_text(encoding="utf-8")
    assert '"video_muted": bool(self._state["media_mute_locked"])' in state_source
    assert 'or (bool(item.get("video_muted", False)) if audio_settings_active else False)' in state_source
    assert '"video_output_volume": output_volume' in (project_root / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")
    assert 'function effectiveAnnouncementVideoVolumePercent(state)' in renderer
    assert 'effectiveAnnouncementVideoVolumePercent(state)' in renderer
    assert 'function effectiveAnnouncementVideoMuted(state)' in renderer
    # Permanent library controls and file details live only in Settings; the main selector must
    # not touch buttons that do not exist there.
    media_selected = source.split("    def _media_selected", 1)[1].split("    def _selected_media_queue_item", 1)[0]
    assert "self.media_rename_button" not in media_selected
    assert "self.media_relink_button" not in media_selected
    assert "self.media_remove_button" not in media_selected
    assert "source_path" not in media_selected
    assert "settings_media_table" not in media_selected



def test_background_card_library_settings_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'tr("settings.navigation.backgrounds_cards", "Backgrounds & Cards")' in source
    assert 'def _background_card_library_page(self) -> QWidget:' in source
    assert 'self.scene_package_table = CheckableTableWidget(0, 6)' in source
    assert 'self.translator.tr("settings.templates.install_packages", "Install Packages…")' in source
    assert 'self.translator.tr("settings.templates.open_packages_folder", "Open Packages Folder")' in source
    assert 'QFileDialog.getOpenFileNames(' in source
    assert '*.chirho-background *.chirho-card *.chirho-bcc *.zip' in source
    assert 'self.template_manager.install(' in source
    assert 'package_path,' in source
    assert 'component_id_override=component_id_override' in source
    assert 'class ScenePackageDetailsDialog(QDialog):' in source
    assert '"settings.templates.supported_theme_settings"' in source
    assert '"settings.templates.theme_support"' in source
    assert '"settings.templates.builtin_read_only_tooltip"' in source
    assert 'title_item.setIcon(_operator_icon("builtin", "#D9A441"))' in source
    assert '"settings.templates.builtin_protected_tooltip"' in source
    assert 'def _remove_selected_scene_packages(self) -> None:' in source
    assert 'item.setIcon(_operator_icon("builtin", "#D9A441"))' in source
    assert '"settings.languages.builtin_protected_tooltip"' in source
    assert 'packages = self._add_settings_group(' not in source
    assert 'def _package_page(self, package_type: str) -> QWidget:' not in source


def test_file_dialog_folder_memory_and_media_disconnect_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    server = (project_root / "chi_rho_studio" / "server.py").read_text(encoding="utf-8")
    assert 'self._dialog_initial_path("media_import", library.root)' in source
    assert 'self._remember_dialog_selection("media_import", filenames[0])' in source
    assert 'self._dialog_initial_path(f"media_{kind}", library.root)' in source
    assert 'self.workspace.paths.media / "announcements"' not in source
    assert '"bible_package"' in source
    assert '"hymn_markdown"' in source
    assert '"scene_packages"' in source
    assert '"church_theme"' in source
    assert '"idle_media"' in source
    assert '"/api/announcement-control"' in server
    assert '"/api/announcement-metadata"' in server
    assert '"/api/announcement-ended"' in server
    assert '"file_dialog_folders": dict(self._file_dialog_folders)' in source
    assert 'def _dialog_initial_path' in source
    assert 'def _remember_dialog_selection' in source
    assert 'except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):' in server

def test_content_specific_scene_styles() -> None:
    styles = normalize_scene_styles(None)
    assert set(styles) == {"bible", "hymn", "announcement", "text"}
    assert styles["text"]["text_alignment"] == "center"
    assert styles["text"]["card_position"] == "center"
    assert styles["bible"]["card_position"] == "center"
    assert styles["bible"]["card_fill_edge"] is False
    assert styles["bible"]["background_id"] == "two_color_gradient"
    assert styles["hymn"]["text_alignment"] == "center"
    assert styles["announcement"]["video_mode"] == "fullscreen"
    assert styles["announcement"]["media_aspect_ratio"] == "16:9"
    media_style = normalize_scene_style(
        "announcement",
        {
            "media_aspect_ratio": "4:3",
            "card_position": "left",
            "card_size": "custom",
            "card_width": 82,
        },
    )
    assert media_style["media_aspect_ratio"] == "16:9"
    assert media_style["card_position"] == "left"  # Preview/OBS retain the selected Media anchor.
    assert media_style["card_fill_edge"] is False
    assert media_style["card_width"] == 82
    assert normalize_scene_style("announcement", {"media_aspect_ratio": "bad"})["media_aspect_ratio"] == "16:9"

    side = normalize_scene_style(
        "bible",
        {"card_position": "right", "card_size": "custom", "card_width": 65, "card_height": 100},
    )
    assert side["card_position"] == "right"
    assert side["card_width"] == 65
    assert side["card_height"] == 100
    assert side["card_fill_edge"] is True  # preserves pre-0.14.10 automatic edge geometry
    floating = normalize_scene_style(
        "bible",
        {
            "card_position": "top",
            "card_size": "automatic",
            "card_fill_edge": False,
        },
    )
    assert floating["card_fill_edge"] is False

    presentation = normalize_presentation_appearance(
        {
            "card_mode": "fixed",
            "card_id": "rounded_corner",
            "background_mode": "fixed",
            "background_id": "gradient",
            "background_intensity": 140,
        }
    )
    assert presentation["card_mode"] == "fixed"
    assert presentation["background_mode"] == "fixed"
    assert presentation["background_intensity"] == 100

    assignments = normalize_theme_assignments(None, set(DEFAULT_THEMES))
    assert assignments == DEFAULT_THEME_ASSIGNMENTS
    assert assignments["presentation"] == "morning_light"
    assert assignments["text"] == "sanctuary"
    assert assignments["idle"] == "sanctuary"

def test_theme_foundation_and_legacy_migration() -> None:
    assert set(DEFAULT_THEMES) == {
        "sanctuary", "mercy_rain", "morning_light",
        "harvest", "crimson", "olive_harvest", "still_waters", "royal",
        "high_contrast_dark", "high_contrast_light",
    }
    for theme_id, theme in DEFAULT_THEMES.items():
        normalized = normalize_theme(theme, theme_id)
        assert normalized["built_in"] is True
        for key in (
            "primary", "secondary", "accent", "background", "background_alt",
            "card_background", "card_border", "text_primary", "text_secondary",
            "text_dark", "shadow", "font_family", "display_font_family",
        ):
            assert normalized[key]
        # Legacy aliases remain available to old renderer/package consumers.
        assert normalized["panel"] == normalized["card_background"]
        assert normalized["frame"] == normalized["card_border"]

    assert canonical_theme_id("tech_blue") == "still_waters"
    assignments = normalize_theme_assignments(
        {"bible": "dark_blue_gold", "presentation": "soft_white"},
        set(DEFAULT_THEMES),
    )
    assert assignments["bible"] == "sanctuary"
    assert assignments["presentation"] == "morning_light"

    old_defaults = {
        "tech_blue": {
            "id": "tech_blue", "name": "Tech Blue", "primary": "#0B7DFF",
            "accent": "#45C7FF", "background": "#05080C", "panel": "#08131F",
            "light_text": "#F1F7FB", "dark_text": "#161616", "frame": "#45C7FF",
            "font_family": "Georgia, 'Times New Roman', serif", "built_in": True,
        }
    }
    library = merged_theme_library(old_defaults)
    assert "tech_blue" not in library
    assert set(DEFAULT_THEMES).issubset(library)


def test_usfm_inline_marker_cleanup(temp_root: Path) -> None:
    nested = r'Because thou hast made the \+w LORD|strong="H3068" \+w* , which is my refuge.'
    assert _clean_usfm_text(nested) == "Because thou hast made the LORD, which is my refuge."
    normal = r'And \w God|lemma="אלהים" strong="H430"\w* said, Let there be light.'
    assert _clean_usfm_text(normal) == "And God said, Let there be light."

    queued = {"type": "bible", "verses": [{"text": nested}]}
    assert sanitize_passage_item(queued) is True
    assert queued["verses"][0]["text"] == "Because thou hast made the LORD, which is my refuge."

    path = temp_root / "repair.sqlite"
    database = BibleDatabase(path)
    source = temp_root / "repair.usfm"
    source.write_text("\\id PSA Test\n\\c 23\n\\v 1 Initial text.\n", encoding="utf-8")
    translation_id = database.import_usfm(
        source,
        {
            "abbreviation": "REPAIR",
            "name": "Repair Test",
            "language": "English",
            "rights_status": "public_domain",
        },
    )
    with closing(database.connect()) as connection, connection:
        connection.execute(
            "UPDATE verses SET text = ? WHERE translation_id = ? AND book_code = 'PSA' AND chapter = 23 AND verse = 1",
            (nested, translation_id),
        )
    # Stored Scripture and its identity stay intact on reopen.
    reopened = BibleDatabase(path)
    with closing(reopened.connect()) as connection:
        assert connection.execute("SELECT text FROM verses").fetchone()["text"] == nested
    verse = reopened.passage(translation_id, "PSA", 23, 1, 1)["verses"][0]["text"]
    assert verse == "Because thou hast made the LORD, which is my refuge."




def test_bible_package_metadata_detection(project_root: Path, temp_root: Path) -> None:
    package = temp_root / "spaRV1909_usfx.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr(
            "spaRV1909.usfx",
            '<usfx><languageCode>spa</languageCode><book id="GEN"/><c id="1"/><v id="1"/>Texto.</usfx>',
        )
    detected = detect_bible_package_metadata(package, TEST_BIBLE_CATALOG)
    assert detected["format"] == "USFX"
    assert detected["abbreviation"] == "RV1909"
    assert detected["name"] == "Santa Biblia — Reina Valera 1909"
    assert detected["language"] == "Spanish"
    assert detected["language_code"] == "spa"
    assert detected["rights_status"] == "public_domain"
    assert detected["source_id"] == "spaRV1909"

    generic = temp_root / "fraStudy_usfm.zip"
    with zipfile.ZipFile(generic, "w") as archive:
        archive.writestr("01GEN.usfm", "\\id GEN Sample\n\\c 1\n\\v 1 Texte.\n")
    fallback = detect_bible_package_metadata(generic, [])
    assert fallback["format"] == "USFM"
    assert fallback["abbreviation"] == "STUDY"
    assert fallback["language"] == "French"

    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "def _detect_manual_bible_metadata" in source
    assert "refresh_parallel_requirements" not in source


def test_bible_duplicate_detection_and_safe_replacement(project_root: Path, temp_root: Path) -> None:
    database = BibleDatabase(temp_root / "duplicates.sqlite")
    source = temp_root / "duplicate.usfm"
    source.write_text(
        "\\id JHN Test\n\\c 3\n\\v 16 Original verse.\n",
        encoding="utf-8",
    )
    checksum = package_sha256(source)
    metadata = {
        "abbreviation": "DUP",
        "name": "Duplicate Test Bible",
        "language": "English",
        "language_code": "eng",
        "source_id": "duplicate-test",
        "source": "test",
        "license": "Public domain test text",
        "rights_status": "public_domain",
        "scope": "Custom portions",
        "user_supplied": True,
    }
    translation_id = database.import_manual(source, "USFM", metadata, checksum=checksum)
    summary = database.translation_summary(translation_id)
    assert summary["package_checksum"] == checksum

    exact = database.find_install_conflict(metadata, checksum)
    assert exact and exact["kind"] == "exact"
    assert exact["matched_by"] in {"checksum", "source_id", "abbreviation"}

    installed_catalog_ids = database.installed_catalog_entry_ids(
        [
            {
                "id": "duplicate-test",
                "abbreviation": "DUP",
                "name": "Duplicate Test Bible",
                "language": "English",
                "sha256": checksum,
            },
            {
                "id": "not-installed",
                "abbreviation": "MISS",
                "name": "Not Installed",
                "language": "English",
            },
        ]
    )
    assert installed_catalog_ids == {"duplicate-test"}
    summaries = database.translation_summaries()
    assert len(summaries) == 1
    assert summaries[0]["abbreviation"] == "DUP"
    assert summaries[0]["verse_count"] == 1

    conflict_metadata = dict(metadata, name="Different Translation", language="Spanish")
    conflict_metadata["source_id"] = "different-source"
    conflict = database.find_install_conflict(conflict_metadata, "")
    assert conflict and conflict["kind"] == "abbreviation_conflict"

    source.write_text(
        "\\id JHN Test\n\\c 3\n\\v 16 Replacement verse.\n",
        encoding="utf-8",
    )
    try:
        database.import_manual(source, "USFM", metadata)
    except ValueError as error:
        assert "already installed" in str(error)
    else:
        raise AssertionError("Duplicate abbreviation must not overwrite silently")
    unchanged = database.passage(translation_id, "JHN", 3, 16, 16)
    assert unchanged["verses"][0]["text"] == "Original verse."

    new_checksum = package_sha256(source)
    database.import_manual(
        source, "USFM", metadata,
        replace_translation_id=translation_id, checksum=new_checksum,
    )
    replaced = database.passage(translation_id, "JHN", 3, 16, 16)
    assert replaced["verses"][0]["text"] == "Replacement verse."

    before_count = database.translation_summary(translation_id)["verse_count"]
    metadata_update = dict(metadata, name="Updated Metadata Name", license="Updated rights note")
    database.update_translation_metadata(translation_id, metadata_update, new_checksum)
    after = database.translation_summary(translation_id)
    assert after["name"] == "Updated Metadata Name"
    assert after["license"] == "Updated rights note"
    assert after["verse_count"] == before_count

    main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "def _prompt_exact_bible_action" in main_source
    assert "Update Metadata Only" in main_source
    assert "Choose Another Abbreviation" in main_source
    assert "Replace Existing…" in main_source
    assert "Reinstall / Repair" in main_source


def test_database(temp_root: Path) -> None:
    database = BibleDatabase(temp_root / "bibles.sqlite")
    assert database.translations() == []

    source = temp_root / "database-test.usfm"
    source.write_text(
        "\\id PSA Test\n\\c 23\n\\v 1 The LORD is my shepherd.\n\\v 2 He leadeth me.\n\\v 3 He restoreth my soul.\n\\v 4 I will fear no evil.\n\\v 5 Thou art with me.\n",
        encoding="utf-8",
    )
    translation_id = database.import_usfm(
        source,
        {
            "abbreviation": "TEST",
            "name": "Database Test",
            "language": "English",
            "rights_status": "public_domain",
        },
    )
    passage = database.passage(translation_id, "PSA", 23, 1, 2)
    assert passage["reference"] == "Psalms 23:1–2"
    assert len(passage["verses"]) == 2

    planned = database.passage(translation_id, "PSA", 23, 3, 4)
    expanded = database.expand_passage_for_navigation(planned)
    assert planned["reference"] == "Psalms 23:3–4"
    assert expanded["reference"] == "Psalms 23:3–4"
    assert [verse["verse"] for verse in expanded["verses"]] == [1, 2, 3, 4, 5]
    assert expanded["navigation_home_index"] == 2
    assert expanded["navigation_verse_start"] == 1
    assert expanded["navigation_verse_end"] == 5

    preview = database.preview_passage("TEST", verse_limit=7)
    assert preview and preview["reference"] == "Psalms 23:1–5"
    assert len(preview["verses"]) == 5
    database.remove_translation(translation_id)
    assert database.translations() == []
    assert database.preview_passage("", verse_limit=7) is None



def test_importers_and_parallel(temp_root: Path) -> None:
    database = BibleDatabase(temp_root / "importers.sqlite")
    metadata = {
        "abbreviation": "TEST",
        "name": "Test Portions",
        "language": "English",
        "language_code": "eng",
        "direction": "ltr",
        "source": "test",
        "license": "Public domain test text",
        "rights_status": "public_domain",
        "scope": "Custom portions",
        "user_supplied": True,
    }
    usfm = temp_root / "test.usfm"
    usfm.write_text(
        "\\id JHN Test\n\\c 3\n\\p\n\\v 16 Test verse sixteen.\n\\v 17 Test verse seventeen.\n",
        encoding="utf-8",
    )
    translation_id = database.import_usfm(usfm, metadata)
    passage = database.passage(translation_id, "JHN", 3, 16, 17)
    assert passage["book_code"] == "JHN"
    assert passage["verse_start"] == 16

    vpl = temp_root / "parallel.vpl"
    vpl.write_text("John 3:16 Texto paralelo.\nJohn 3:17 Segundo texto.\n", encoding="utf-8")
    parallel_meta = dict(metadata, abbreviation="PAR", name="Parallel", language="Spanish", language_code="spa")
    database.import_vpl(vpl, parallel_meta)
    parallel = database.parallel_passage(passage, "PAR")
    assert parallel and parallel["verses"][0]["text"] == "Texto paralelo."

    usfx = temp_root / "sample.usfx"
    usfx.write_text(
        '<usfx><book id="GEN"/><c id="1"/><p/><v id="1"/>USFX verse one.<v id="2"/>USFX verse two.</usfx>',
        encoding="utf-8",
    )
    usfx_meta = dict(metadata, abbreviation="USFX", name="USFX Portions")
    usfx_id = database.import_usfx(usfx, usfx_meta)
    assert database.passage(usfx_id, "GEN", 1, 1, 2)["verses"][1]["text"] == "USFX verse two."



def test_hymn_database(temp_root: Path) -> None:
    markdown = """---
title: Test Hymn
author: Example Author
hymnal: Church Book
number: 42
rights: public-domain
---

# Verse 1

First remembered line.
Second line.

# Chorus

Sing the chorus here.
"""
    parsed = parse_hymn_markdown(markdown)
    assert parsed["title"] == "Test Hymn"
    assert parsed["number"] == "42"
    assert [section["label"] for section in parsed["sections"]] == ["Verse 1", "Chorus"]

    database = HymnDatabase(temp_root / "hymns.sqlite")
    hymn_id = database.save(parsed)
    hymn = database.get(hymn_id)
    assert hymn and hymn["author"] == "Example Author"
    assert len(hymn["sections"]) == 2
    assert database.search("42")[0]["id"] == hymn_id
    assert database.search("remembered line")[0]["id"] == hymn_id

    hymnal_only_id = database.save(
        {
            "title": "Hymnal Only",
            "hymnal": "Olney Hymns in Three Books",
            "language": "Metadata Test",
            "sections": [{"label": "Verse 1", "text": "Hymnal-only metadata test."}],
        }
    )
    hymnal_only = database.get(hymnal_only_id)
    assert hymnal_only and hymnal_only["hymnal"] == "Olney Hymns in Three Books"
    assert hymnal_only["number"] == ""

    number_only_id = database.save(
        {
            "title": "Number Only",
            "number": "41",
            "language": "Metadata Test",
            "sections": [{"label": "Verse 1", "text": "Number-only metadata test."}],
        }
    )
    number_only = database.get(number_only_id)
    assert number_only and number_only["number"] == "41"
    assert number_only["hymnal"] == ""

    multilingual_id = database.save(
        {
            "title": "Straße der Gnade",
            "author": "Иван Петров",
            "language": "Deutsch",
            "sections": [
                {
                    "label": "Verse 1",
                    "section_type": "verse",
                    "text": "Χάρις и благодать. Français.",
                }
            ],
        }
    )
    assert database.search("STRASSE")[0]["id"] == multilingual_id
    assert database.search("иван")[0]["id"] == multilingual_id
    assert database.search("χαρις")[0]["id"] == multilingual_id
    assert database.search("francais")[0]["id"] == multilingual_id

    preview = database.preview_hymn(["english"], section_limit=5)
    assert preview and preview["id"] == hymn_id
    assert [section["label"] for section in preview["sections"]] == ["Verse 1", "Chorus"]
    exported = export_hymn_markdown(hymn)
    assert "# Verse 1" in exported
    assert "Number: 42" in exported

    path = temp_root / "exported_hymn.md"
    database.export_markdown(hymn_id, path)
    imported_id = database.import_markdown(path)
    assert database.get(imported_id)["title"] == "Test Hymn"

def test_media_library(temp_root: Path) -> None:
    root = temp_root / "media-library-test"
    library = MediaLibrary(root)
    assert library.index_path.is_file()
    initial = json.loads(library.index_path.read_text(encoding="utf-8"))
    assert initial == {
        "format": MEDIA_LIBRARY_FORMAT,
        "schema_version": 1,
        "items": [],
    }

    source_root = temp_root / "media-library-sources"
    source_root.mkdir()
    video_source = source_root / "Sunday Announce.mp4"
    video_source.write_bytes(b"sample-video")
    image_source = source_root / "Church Logo.png"
    image_source.write_bytes(b"sample-image")
    html_root = source_root / "Tithes Scene"
    html_root.mkdir()
    html_entry = html_root / "index page.html"
    html_entry.write_text(
        '<!doctype html><link rel="stylesheet" href="style.css"><h1>Tithes</h1>',
        encoding="utf-8",
    )
    (html_root / "style.css").write_text("h1 { font-size: 4rem; }", encoding="utf-8")

    video = library.import_file(video_source, "video", "Announce")
    image = library.import_file(image_source, "image", "Church Logo")
    html = library.import_html(html_entry, "Tithes")
    assert len({video["id"], image["id"], html["id"]}) == 3
    assert MediaLibrary.display_label(video) == "[Video] Announce"
    assert MediaLibrary.display_label(image) == "[Image] Church Logo"
    assert MediaLibrary.display_label(html) == "[HTML] Tithes"
    assert "display" not in image
    assert video["title"] == "Announce"
    assert video["original_filename"] == "Sunday Announce.mp4"
    assert video["playback_defaults"] == {
        "muted": False,
        "loop": False,
        "output_volume": 100,
    }
    updated_defaults = library.update_video_defaults(
        video["id"],
        muted=True,
        loop=True,
        output_volume=62,
    )
    assert updated_defaults["playback_defaults"] == {
        "muted": True,
        "loop": True,
        "output_volume": 62,
    }
    reloaded_library = MediaLibrary(root)
    assert reloaded_library.get(video["id"])["playback_defaults"] == updated_defaults["playback_defaults"]
    assert library.source_path(video).read_bytes() == b"sample-video"
    assert library.source_path(image).read_bytes() == b"sample-image"
    assert library.source_path(html).read_text(encoding="utf-8").startswith("<!doctype")
    assert library.source_url(html).endswith("/index%20page.html")

    payload = json.loads(library.index_path.read_text(encoding="utf-8"))
    assert payload["format"] == MEDIA_LIBRARY_FORMAT
    assert payload["schema_version"] == 1
    assert len(payload["items"]) == 3
    for item in payload["items"]:
        source = item["source"]
        for key in ("path", "root", "entry_point"):
            if source.get(key):
                assert not Path(source[key]).is_absolute()
                assert ".." not in Path(source[key]).parts

    # Missing items stay indexed and can be repaired without changing their ID.
    image_id = image["id"]
    library.source_path(image).unlink()
    missing = {item["id"]: item for item in library.list_items()}[image_id]
    assert missing["missing"] is True
    repaired_source = source_root / "Church Logo New.webp"
    repaired_source.write_bytes(b"replacement-image")
    repaired = library.relink(image_id, repaired_source)
    assert repaired["id"] == image_id
    assert repaired["title"] == "Church Logo"
    assert library.source_path(repaired).read_bytes() == b"replacement-image"

    # Removing the library record retains managed media for existing queue items.
    video_path = library.source_path(video)
    assert library.remove(video["id"], delete_files=False)
    assert library.get(video["id"]) is None
    assert video_path.is_file()

    # Saved 0.14.8 announcement URLs migrate into stable Media video records.
    legacy_dir = root / "announcements"
    legacy_dir.mkdir()
    legacy_file = legacy_dir / "Legacy Welcome.mp4"
    legacy_file.write_bytes(b"legacy-video")
    legacy = library.register_legacy_video(
        "/user-assets/announcements/Legacy%20Welcome.mp4",
        "Legacy Welcome",
        legacy_file.name,
    )
    assert legacy and legacy["kind"] == "video"
    assert legacy["id"].startswith("legacy-")
    assert library.source_path(legacy) == legacy_file.resolve()
    assert library.register_legacy_video(
        "/user-assets/announcements/Legacy%20Welcome.mp4",
        "Different title",
    )["id"] == legacy["id"]

    # A broken index is preserved and replaced by a valid empty index.
    broken_root = temp_root / "broken-media-library"
    broken_root.mkdir()
    (broken_root / "media_library.json").write_text("{broken", encoding="utf-8")
    recovered = MediaLibrary(broken_root)
    assert recovered.load_warning
    assert recovered.list_items() == []
    assert json.loads(recovered.index_path.read_text(encoding="utf-8"))["items"] == []
    assert list(broken_root.glob("media_library.json.invalid-*"))


def test_catalog_and_i18n(project_root: Path, temp_root: Path) -> None:
    cache_path = temp_root / "catalog.json"
    catalog = BibleCatalog(cache_path)
    assert catalog.entries() == []
    assert not cache_path.exists()
    catalog.save_entries(
        TEST_BIBLE_CATALOG,
        source_url="https://example.invalid/catalogs/bible-catalog.json",
    )
    entries = catalog.entries()
    abbreviations = {entry["abbreviation"] for entry in entries}
    assert {"KJV", "RV1909"} <= abbreviations
    assert all(entry.get("rights_status") for entry in entries)
    assert cache_path.exists()
    i18n_root = temp_root / "i18n-locales"
    i18n_root.mkdir(exist_ok=True)
    (i18n_root / "en-US.json").write_bytes((project_root / "locales" / "en-US.json").read_bytes())
    (i18n_root / "es-US.json").write_bytes((project_root / "tests" / "fixtures" / "locales" / "es-US.json").read_bytes())
    translator = TranslationManager(i18n_root, "es-US")
    assert translator.tr("bible.add_next") == "Agregar siguiente"
    assert translator.tr("settings.bibles.download_install") == "Descargar e instalar Biblia"
    assert translator.tr("settings.templates.install_background") == "Instalar fondo…"
    assert translator.tr("settings.styles.card_settings") == "Configuración de tarjeta"
    assert translator.tr("settings.themes.presentation_theme") == "Tema de presentación"
    assert translator.tr("settings.navigation.scene_styles") == "Estilos de escena"
    assert translator.tr("settings.presentation.note").startswith("La presentación")
    assert translator.tr("selection.media_tab") == "Medios"
    assert translator.tr("media.library") == "Biblioteca de medios"
    assert translator.tr("media.manage_library") == "Administrar biblioteca de medios…"
    assert translator.tr("main.transparent_blank") == "Transparencia total"
    assert translator.tr("selection.title") == "Selección de contenido"
    assert translator.tr("queue.title") == "Cola del servicio"
    assert translator.tr("preview.open") == "Abrir presentación"
    assert translator.tr("main.take_next") == "SIGUIENTE ELEMENTO ▶▶"
    assert translator.tr("preview.end_button") == "Fin del pasaje"
    assert translator.tr("settings.appearance.scene_theme") == "Tema de escena"
    assert translator.tr("settings.appearance.scroll_mode") == "Modo de desplazamiento"
    assert translator.tr("settings.appearance.context_opacity") == "Opacidad del contexto"
    assert "versículo inicial planificado" in translator.tr("settings.shortcuts.output_home")
    assert "versículo inicial planificado" in translator.tr("preview.verse_note")
    assert translator.tr("hymns.library") == "Biblioteca de himnos"
    assert translator.tr("hymns.manage_library") == "Administrar himnos…"
    assert translator.tr("hymns.database_location") == "Base de datos de la biblioteca"
    assert translator.tr("queue.up_next") == " — SIGUIENTE"
    assert translator.tr("missing.key", "Fallback") == "Fallback"

    english = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))
    spanish = json.loads((project_root / "tests" / "fixtures" / "locales" / "es-US.json").read_text(encoding="utf-8"))

    def leaf_keys(value, prefix=""):
        result = set()
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(child, dict):
                result |= leaf_keys(child, path)
            else:
                result.add(path)
        return result

    # Optional locale files may intentionally lag the canonical English schema;
    # missing keys fall back through TranslationManager.  They must not invent
    # keys outside the canonical schema.
    assert leaf_keys(spanish) <= leaf_keys(english)




def test_remote_bible_catalog(project_root: Path, temp_root: Path) -> None:
    server_root = temp_root / "catalog-server"
    packages = server_root / "packages"
    packages.mkdir(parents=True)
    (packages / "test.zip").write_bytes(b"catalog package placeholder")
    remote_path = server_root / "bible-catalog.json"
    remote_path.write_text(
        json.dumps(
            {
                "format_version": 4,
                "catalog_name": "Local Test Catalog",
                "entries": [
                    {
                        "id": "test-eng",
                        "name": "Test English Bible",
                        "abbreviation": "TENG",
                        "language": "English",
                        "language_code": "eng",
                        "format": "USFM",
                        "download_url": "https://ebible.org/Scriptures/test-eng_usfm.zip",
                        "downloadable": True,
                        "rights_status": "public_domain",
                        "license": "Public domain.",
                    },
                    {
                        "id": "test-fra",
                        "name": "Test French Bible",
                        "abbreviation": "TFRA",
                        "language": "French",
                        "language_code": "fra",
                        "format": "USFM",
                        "download_url": "packages/test.zip",
                        "downloadable": True,
                        "rights_status": "public_domain",
                        "license": "Public domain.",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    catalog = BibleCatalog(temp_root / "remote-cache.json")
    summary = catalog.refresh_from_url(remote_path.as_uri())
    assert summary["count"] == 2
    assert summary["added"] == 2
    entry = catalog.entry("test-eng")
    assert entry["download_url"] == "https://ebible.org/Scriptures/test-eng_usfm.zip"
    assert catalog.entry("test-fra")["download_url"] == (packages / "test.zip").as_uri()
    assert [item["id"] for item in catalog.filtered_entries(["fra"])] == ["test-fra"]
    assert len(catalog.filtered_entries([], show_all=True)) == 2
    catalog_languages = dict(catalog.available_languages())
    assert catalog_languages["eng"] == "English"
    assert catalog_languages["fra"] == "Français"
    preferred = preferred_catalog_language_codes(
        [("en-US", "English"), ("es-US", "Español"), ("ru-RU", "Русский")]
    )
    assert {"eng", "spa", "rus", "heb", "grc"} <= set(preferred)
    assert DEFAULT_REMOTE_CATALOG_URL == PUBLISHED_REMOTE_CATALOG_URL
    assert PUBLISHED_REMOTE_CATALOG_URL == (
        "https://raw.githubusercontent.com/OSHGP/Chi-Rho-Studio-DLC/main/catalogs/bible-catalog.json"
    )
    catalog_source = (project_root / "chi_rho_studio" / "bible_catalog.py").read_text(encoding="utf-8")
    assert "BIBLE_CATALOG =" not in catalog_source
    assert 'source_url="bundled"' not in catalog_source

    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    settings = source.split("class SettingsDialog", 1)[1].split("class MainWindow", 1)[0]
    assert 'self.catalog_refresh_button = QPushButton' in settings
    assert 'self.catalog_default_address_label = QLabel(PUBLISHED_REMOTE_CATALOG_URL)' in settings
    assert 'self.catalog_default_address_label.setWordWrap(False)' in settings
    assert 'self.language_catalog_default_label.setWordWrap(False)' in settings
    assert 'self.catalog_language_list = QListWidget()' in settings
    assert 'self.catalog_entries: list[dict] = []' in settings
    assert 'def _ensure_bibles_data_loaded' in settings
    assert 'QTimer.singleShot(0, self._ensure_bibles_data_loaded)' in settings
    assert 'self._catalog_installed_entry_ids(visible_entries)' in settings
    assert 'return self._bible_install_database().installed_catalog_entry_ids(entries)' in settings
    catalog_label_body = settings.split("def _catalog_item_label", 1)[1].split(
        "def _selected_catalog_language_codes", 1
    )[0]
    assert "find_install_conflict" not in catalog_label_body
    assert 'PROJECT_REPOSITORY_URL = "https://github.com/OSHGP/Chi-Rho-Studio-APP"' in source
    assert 'def open_project_repository' in source
    assert 'menu.project_repository' in source
    assert 'def _configure_combo_box_popups' in source
    assert 'QComboBox { combobox-popup: 0; }' in source
    assert '_configure_combo_box_popups(app)' in source
    assert 'def _configure_long_settings_combo' in source
    assert 'combo.setMaxVisibleItems' in source
    assert 'combo.setView(' not in source
    helper = source.split('def _configure_long_settings_combo', 1)[1].split('def _configure_compact_button', 1)[0]
    assert 'combo.setStyleSheet' not in helper
    assert 'def showPopup' not in helper
    assert '.setGeometry(' not in helper
    assert '.setFixedHeight(' not in helper
    assert '.setMaximumHeight(' not in helper
    assert 'self.book_combo.setMaxVisibleItems(14)' in source
    assert 'translations_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)' in source
    assert 'QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow' in source
    assert '_configure_long_settings_combo(' in settings
    assert 'self.available_bible_combo, minimum_contents_length=42' in settings
    assert 'self.catalog_search_entry = QLineEdit()' in settings
    assert 'self.catalog_search_entry.textChanged.connect(self._schedule_catalog_label_refresh)' in settings
    assert 'settings.bibles.catalog_search_placeholder' in settings
    assert 'QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow' in settings
    assert 'self.available_bible_combo.setSizePolicy(' in settings
    assert 'catalog_entry_matches_search(entry, search_text)' in settings
    assert 'def _catalog_toggle_all' in settings
    assert 'def _sync_catalog_filter_controls' in settings
    assert 'def _matching_catalog_filter_mode' in settings
    assert 'self.catalog_toggle_all_button = QPushButton' in settings
    assert 'settings.bibles.catalog_check_all' in settings
    assert 'settings.bibles.catalog_uncheck_all' in settings
    assert 'tr("settings.bibles.catalog_filter_custom", "Custom")' in settings
    assert '"custom"' in settings
    assert 'self.catalog_mode_custom = QRadioButton' in settings
    assert 'self.catalog_mode_custom.clicked.connect(self._sync_catalog_filter_controls)' in settings
    assert 'preferred_mode="all" if check_all else None' not in settings
    assert 'self._catalog_filter_debounce = QTimer(self)' in settings
    assert 'self._catalog_filter_debounce.setInterval(180)' in settings
    assert 'def _schedule_catalog_label_refresh' in settings
    assert 'self.catalog_show_all_check = MasterToggleCheckBox' not in settings
    assert 'self.catalog_details.setMinimumHeight' in settings
    assert 'language=""' in settings
    assert 'scope=""' in settings
    assert 'self.translator.tr("settings_messages.no_bible", "No Bible selected.")' not in settings
    assert 'settings.bibles.catalog_download_note' in settings
    assert 'self.catalog.refresh_from_url(url)' in settings
    assert '"bible_catalog_url"' in source
    assert '"bible_catalog_languages"' in source
    assert '"bible_catalog_show_all"' in source
    database_source = (project_root / "chi_rho_studio" / "database.py").read_text(encoding="utf-8")
    # Remote Bible provider archives may be rebuilt without changing the
    # Scripture. Package SHA/size are advisory; canonical Bible Fingerprint is
    # the durable content identity used after the download is parsed.
    assert "checksum_changed = bool(" in database_source
    assert "size_changed = False" in database_source
    assert "checking Scripture content identity" in database_source
    assert "failed SHA-256 verification" not in database_source
    assert "TemporaryDirectory" in database_source


def test_workspace_manager(project_root: Path, temp_root: Path) -> None:
    application_root = temp_root / "portable-app"
    application_root.mkdir()

    manager = WorkspaceManager(application_root)
    paths = manager.open()
    assert paths.root == (application_root / "workspace").resolve()
    assert (paths.root / WORKSPACE_MARKER).is_file()
    default_location = json.loads((application_root / "workspace-location.json").read_text(encoding="utf-8"))
    assert default_location["path"] == "workspace"
    assert default_location["relative_to_application"] is True
    assert not paths.session.exists()
    assert not paths.bibles_db.exists()
    assert not paths.hymns_db.exists()
    assert BibleDatabase(paths.bibles_db).translations() == []

    paths.session.write_text('{"queue": []}', encoding="utf-8")
    (paths.backgrounds / "sample").mkdir()
    (paths.backgrounds / "sample" / "manifest.json").write_text("{}", encoding="utf-8")

    legacy_card = paths.root / "templates" / "cards" / "legacy-card"
    legacy_card.mkdir(parents=True)
    (legacy_card / "manifest.json").write_text('{"id": "legacy-card"}', encoding="utf-8")
    migrated_paths = manager.open()
    assert (migrated_paths.cards / "legacy-card" / "manifest.json").is_file()
    assert not (migrated_paths.root / "templates" / "cards" / "legacy-card").exists()

    copied = temp_root / "copied-workspace"
    manager.copy_to(copied)
    assert WorkspaceManager.is_workspace(copied)
    assert (copied / "session.json").is_file()
    manager.activate(copied)

    location = json.loads((application_root / "workspace-location.json").read_text(encoding="utf-8"))
    assert location["format"] == "chi-rho-workspace-location"
    assert Path(location["path"]) == copied.resolve()

    reopened = WorkspaceManager(application_root)
    assert reopened.open().root == copied.resolve()

    reopened.activate(application_root / "workspace")
    default_location = json.loads((application_root / "workspace-location.json").read_text(encoding="utf-8"))
    assert default_location["path"] == "workspace"
    assert default_location["relative_to_application"] is True

    empty = temp_root / "empty-workspace"
    manager.create_empty(empty)
    assert WorkspaceManager.is_workspace(empty)
    assert (empty / "component_packages" / "installed" / "backgrounds").is_dir()
    assert (empty / "component_packages" / "installed" / "cards").is_dir()
    assert (empty / "component_packages" / "installed" / "layouts").is_dir()


def test_workspace_ui_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'self.sidebar_tree = QTreeWidget()' in source
    assert 'def _workspace_page' in source
    assert 'def _settings_location_row' in source
    assert 'def _workspace_location_paths' in source
    assert 'def _application_location_paths' in source
    assert 'def _refresh_workspace_location_rows' in source
    assert '"Workspace Locations"' in source
    assert '"Application Locations"' in source
    assert '"installed_components": root / "component_packages" / "installed"' in source
    assert '"application_root": self.workspace.application_root' in source
    assert '"locales": self.translator.locales_dir' in source
    assert 'self._maintenance_page()' in source
    assert 'def _maintenance_page' in source
    assert 'def _choose_workspace_location' in source
    assert 'def _change_workspace' in source
    assert 'parser.add_argument("--workspace")' not in source
    startup = (project_root / "chi_rho_studio" / "workspace_startup.py").read_text(encoding="utf-8")
    assert 'from .workspace_startup import open_startup_workspace' in source
    assert 'manager.default_root' in startup
    assert 'workspace.paths.bibles_db' in source
    assert 'workspace.paths.hymns_db' in source
    assert 'workspace.paths.installed_components' in source
    assert 'component_packages" / "bundled' in source


def test_reference_parser() -> None:
    books = ["Genesis", "Psalms", "John", "1 John", "2 John", "3 John"]
    assert split_reference("gen", books).book_name == "Genesis"
    assert split_reference("gen 1", books).passage_text == "1"
    assert split_reference("1 j 3:16", books).book_name == "1 John"
    assert split_reference("jn 3:16", books).book_name == "John"
    assert split_reference("JHN 3:16", books).book_name == "John"
    assert split_reference("ps 23", books).book_name == "Psalms"
    assert split_reference("jn 3.16", books).passage_text == "3:16"
    assert split_reference("1 j 3.16-18", books).passage_text == "3:16-18"
    chapter = list(range(1, 32))
    whole = parse_passage_range("1", chapter)
    assert (whole.verse_start, whole.verse_end, whole.whole_chapter) == (1, 31, True)
    assert parse_passage_range("1:20-", chapter).verse_end == 31
    assert parse_passage_range("1:20-99", chapter).verse_end == 31
    exact = parse_passage_range("1:20-22", chapter)
    assert (exact.verse_start, exact.verse_end) == (20, 22)
    dotted = parse_passage_range("1.20-22", chapter)
    assert (dotted.verse_start, dotted.verse_end) == (20, 22)


def test_bible_reference_import_parser(temp_root: Path) -> None:
    plain = temp_root / "sermon-verses.txt"
    plain.write_text(
        "# Sunday sermon\nJohn 3:16\nRomans 8:28-30, KJV\nPsalm 23, KJV, ES1909, side_by_side, Closing reading\n",
        encoding="utf-8",
    )
    parsed = parse_bible_reference_file(plain)
    assert parsed["ignored_lines"] == 1
    assert parsed["delimiter"] == "comma"
    assert [entry["reference"] for entry in parsed["entries"]] == [
        "John 3:16",
        "Romans 8:28-30",
        "Psalm 23",
    ]
    assert parsed["entries"][0]["translation"] == ""
    assert parsed["entries"][1]["translation"] == "KJV"
    assert parsed["entries"][2]["translation_2"] == "ES1909"
    assert parsed["entries"][2]["layout"] == "side_by_side"
    assert parsed["entries"][2]["notes"] == "Closing reading"

    single_row = temp_root / "single-row.csv"
    single_row.write_text(
        "John 3:16,KJV,ES1909,side_by_side,note\n", encoding="utf-8"
    )
    parsed = parse_bible_reference_file(single_row)
    assert parsed["had_header"] is False
    assert len(parsed["entries"]) == 1
    assert parsed["entries"][0]["notes"] == "note"

    split_columns = temp_root / "split-columns.txt"
    split_columns.write_text(
        "John,3:16,KJV,ES1909,stacked,Opening\n"
        "Romans,8,28-30,KJV\n",
        encoding="utf-8",
    )
    parsed = parse_bible_reference_file(split_columns)
    assert parsed["entries"][0]["reference"] == "John 3:16"
    assert parsed["entries"][0]["translation"] == "KJV"
    assert parsed["entries"][0]["translation_2"] == "ES1909"
    assert parsed["entries"][1]["reference"] == "Romans 8:28-30"

    headed = temp_root / "headed.csv"
    headed.write_text(
        "Bible Book,Chapter,Verse,Translation,Translation 2,Parallel Layout,Notes\n"
        "John,3,16,KJV,ES1909,stacked,Gospel\n"
        "Romans,8,28-30,KJV,,,Promise\n",
        encoding="utf-8-sig",
    )
    parsed = parse_bible_reference_file(headed)
    assert parsed["had_header"] is True
    assert parsed["entries"][0]["reference"] == "John 3:16"
    assert parsed["entries"][0]["translation_2"] == "ES1909"
    assert parsed["entries"][1]["reference"] == "Romans 8:28-30"

    mixed = temp_root / "queue-export.csv"
    mixed.write_text(
        "type,reference,translation\n"
        "bible,John 3:16,KJV\n"
        "hymn,Amazing Grace,\n",
        encoding="utf-8",
    )
    parsed = parse_bible_reference_file(mixed)
    assert len(parsed["entries"]) == 1
    assert parsed["skipped_non_bible"] == 1

    exported = export_bible_references_csv(
        temp_root / "pastor-export",
        [
            {
                "type": "bible",
                "reference": "John 3:16",
                "translation": "KJV",
                "display_mode": "single",
                "notes": "Opening",
            },
            {"type": "hymn", "reference": "Amazing Grace"},
            {
                "type": "bible",
                "reference": "Romans 8:28–30",
                "translation": "KJV",
                "display_mode": "parallel",
                "parallel_source": "ES1909",
                "parallel_layout": "side_by_side",
            },
            {"type": "transparent_blank", "reference": "Transparent Blank"},
            {
                "type": "bible",
                "reference": "Psalm 23",
                "translation": "KJV",
                "display_mode": "original",
                "parallel_source": "ORIGINAL",
                "parallel_layout": "stacked",
                "notes": "Closing",
            },
        ],
    )
    assert exported["path"].suffix == ".csv"
    assert exported["exported"] == 3
    assert exported["skipped"] == 2
    exported_parsed = parse_bible_reference_file(exported["path"])
    assert [entry["reference"] for entry in exported_parsed["entries"]] == [
        "John 3:16",
        "Romans 8:28–30",
        "Psalm 23",
    ]
    assert exported_parsed["entries"][0]["notes"] == "Opening"
    assert exported_parsed["entries"][1]["translation_2"] == "ES1909"
    assert exported_parsed["entries"][1]["layout"] == "side_by_side"
    assert exported_parsed["entries"][2]["translation_2"] == "ORIGINAL"

    empty_export = temp_root / "no-bible.csv"
    try:
        export_bible_references_csv(
            empty_export,
            [{"type": "hymn", "reference": "Amazing Grace"}],
        )
    except BibleReferenceImportError as error:
        assert "does not contain any Bible passages" in str(error)
    else:
        raise AssertionError("A Bible-reference export must not create an empty file")
    assert not empty_export.exists()

    utf16 = temp_root / "utf16.txt"
    utf16.write_text("John 1:1 | KJV | ES1909 | stacked\n", encoding="utf-16")
    parsed = parse_bible_reference_file(utf16)
    assert parsed["encoding"] == "UTF-16"
    assert parsed["delimiter"] == "pipe"
    assert parsed["entries"][0]["translation_2"] == "ES1909"

    utf16_no_bom = temp_root / "utf16-no-bom.txt"
    utf16_no_bom.write_bytes("John 1:1 | KJV\n".encode("utf-16-le"))
    parsed = parse_bible_reference_file(utf16_no_bom)
    assert parsed["encoding"] == "UTF-16 LE"
    assert parsed["entries"][0]["reference"] == "John 1:1"

    windows_text = temp_root / "windows-text.txt"
    windows_text.write_bytes(
        "John 3:16,KJV,,,Pastor’s reading\n".encode("cp1252")
    )
    parsed = parse_bible_reference_file(windows_text)
    assert parsed["encoding"] == "Windows-1252"
    assert parsed["entries"][0]["notes"] == "Pastor’s reading"

    invalid = temp_root / "invalid.txt"
    invalid.write_text("John 3:16, KJV, ES1909, diagonal\n", encoding="utf-8")
    try:
        parse_bible_reference_file(invalid)
    except BibleReferenceImportError as error:
        assert "Unsupported parallel layout" in str(error)
    else:
        raise AssertionError("Unsupported import layouts must be rejected")


def test_bible_reference_import_resolution(temp_root: Path) -> None:
    database = BibleDatabase(temp_root / "pastor-import.sqlite")
    metadata = {
        "abbreviation": "KJV",
        "name": "King James Version",
        "language": "English",
        "language_code": "eng",
        "direction": "ltr",
        "source": "test",
        "license": "Public domain test text",
        "rights_status": "public_domain",
        "scope": "Custom portions",
        "user_supplied": True,
    }
    kjv = temp_root / "pastor-kjv"
    kjv.mkdir()
    (kjv / "john.usfm").write_text(
        "\\id JHN Test\n\\c 3\n\\p\n\\v 16 For God so loved the world.\n",
        encoding="utf-8",
    )
    (kjv / "romans.usfm").write_text(
        "\\id ROM Test\n\\c 8\n\\p\n\\v 28 All things work together for good.\n"
        "\\v 29 Whom he did foreknow.\n\\v 30 Whom he predestinated.\n",
        encoding="utf-8",
    )
    database.import_usfm(kjv, metadata)

    es = temp_root / "pastor-es.vpl"
    es.write_text(
        "John 3:16 Porque de tal manera amó Dios al mundo.\n"
        "Romans 8:28 Todas las cosas ayudan a bien.\n"
        "Romans 8:29 A los que antes conoció.\n"
        "Romans 8:30 A los que predestinó.\n",
        encoding="utf-8",
    )
    database.import_vpl(
        es,
        dict(metadata, abbreviation="ES1909", name="Reina-Valera 1909", language="Spanish", language_code="spa"),
    )
    tr = temp_root / "pastor-tr.vpl"
    tr.write_text(
        "John 3:16 Original-language test text.\n",
        encoding="utf-8",
    )
    database.import_vpl(
        tr,
        dict(metadata, abbreviation="TR", name="Textus Receptus", language="Greek", language_code="grc"),
    )

    resolved = resolve_bible_reference_entries(
        database,
        [
            {
                "line": 1,
                "reference": "jn 3:16",
                "translation": "",
                "translation_2": "ES1909",
                "layout": "side_by_side",
                "notes": "Opening",
            },
            {
                "line": 2,
                "reference": "Romans 8:28-30",
                "translation": "KJV",
                "translation_2": "",
                "layout": "",
                "notes": "",
            },
            {
                "line": 3,
                "reference": "John 3:16",
                "translation": "KJV",
                "translation_2": "ORIGINAL",
                "layout": "stacked",
                "notes": "Original languages",
            },
        ],
        default_translation="KJV",
        default_parallel_layout="stacked",
    )
    assert resolved["default_used"] == 1
    assert len(resolved["items"]) == 3
    first = resolved["items"][0]
    assert first["translation"] == "KJV"
    assert first["display_mode"] == "parallel"
    assert first["parallel_source"] == "ES1909"
    assert first["parallel_layout"] == "side_by_side"
    assert first["notes"] == "Opening"
    second = resolved["items"][1]
    assert second["verse_start"] == 28 and second["verse_end"] == 30
    assert second["display_mode"] == "single"
    original = resolved["items"][2]
    assert original["display_mode"] == "original"
    assert original["parallel_source"] == "ORIGINAL"
    assert original["notes"] == "Original languages"

    try:
        resolve_bible_reference_entries(
            database,
            [
                {"line": 1, "reference": "John 3:16", "translation": "MISSING"},
                {"line": 2, "reference": "John", "translation": "KJV"},
            ],
            default_translation="KJV",
        )
    except BibleReferenceImportError as error:
        message = str(error)
        assert "MISSING is not installed" in message
        assert "Line 2" in message
    else:
        raise AssertionError("All invalid pastor-import rows must be reported before queue changes")


def test_bible_reference_import_ui_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert 'tr("bible_reference_import.menu", "Import Bible References…")' in source
    assert 'self.import_bible_references_dialog' in source
    assert 'tr("bible_reference_export.menu", "Export Bible References…")' in source
    assert 'self.export_bible_references_dialog' in source
    assert 'export_queue_csv_dialog' not in source
    assert '"Bible Reference Files (*.csv *.txt)' in source
    assert 'class ScrollableMessageDialog' in source
    assert 'self.queue.extend(imported)' in source
    assert '"Added {count} Bible passages to the end of the queue."' in source
    importer = source.split('def import_bible_references_dialog', 1)[1].split('def _build_ui', 1)[0]
    assert '_replace_queue_contents(' not in importer
    assert '_confirm_service_plan_change(' not in importer
    assert '_show_item(' not in importer
    assert 'setCurrentRow(' not in importer
    assert 'set_default.clicked.connect(self._set_default_bible)' in source
    default = _python_method_source(source, "SettingsDialog", "_set_default_bible")
    assert 'self._selected_translation_ref()' in default
    assert 'if source == "guest":' in default
    assert 'return' in default.split('if source == "guest":', 1)[1].split('info =', 1)[0]
    assert 'self._default_bible = str(info["abbreviation"])' in default
    translation_changed = source.split('def _translation_changed', 1)[1].split('def _display_mode_changed', 1)[0]
    assert 'self.default_bible =' not in translation_changed
    assert 'def _current_bible_abbreviation' in source
    assert 'export_bible_references_csv(Path(selected), self.queue)' in source
    assert '"Skipped {count} Hymn, Media, or Transparent Blank queue items."' in source
    assert (project_root / "docs" / "BIBLE_REFERENCE_IMPORTS.md").is_file()


def make_passage() -> dict:
    return {
        "type": "bible",
        "reference": "Psalms 23:1–3",
        "translation": "KJV",
        "verses": [
            {
                "book_name": "Psalms",
                "chapter": 23,
                "verse": number,
                "verse_label": str(number),
                "text": f"Verse {number}",
                "paragraph_start": number == 1,
            }
            for number in (1, 2, 3)
        ],
    }


def test_state() -> None:
    state = OutputState()
    initial = state.snapshot()
    state.set_local_html_memory_block("/user-assets/items/test/index.html")
    blocked = state.snapshot()
    assert blocked["local_html_memory_blocked_url"] == "/user-assets/items/test/index.html"
    assert blocked["revision"] == initial["revision"] + 1
    assert blocked["content_revision"] == initial["content_revision"]
    state.set_local_html_memory_block("")
    assert state.snapshot()["local_html_memory_blocked_url"] == ""
    state.set_ui_strings("Versículo no disponible.", "Seleccione un pasaje.")
    assert "preview_badge" not in state.snapshot()
    assert state.snapshot()["verses"][0]["text"] == "Seleccione un pasaje."
    state.set_scroll_mode("verse_by_verse")
    state.show(make_passage(), "clean_frame", "builtin_standard", "")
    assert state.step_verse(1)
    assert state.snapshot()["active_verse_index"] == 1
    assert state.step_verse(1)
    assert not state.step_verse(1)
    assert state.set_active_verse_index(0)
    assert state.snapshot()["active_verse_index"] == 0
    assert not state.set_active_verse_index(0)

    expanded_passage = make_passage()
    expanded_passage["navigation_home_index"] = 1
    state.show(expanded_passage)
    assert state.snapshot()["active_verse_index"] == 1
    assert state.step_verse(-1)
    assert state.snapshot()["active_verse_index"] == 0
    assert state.return_to_navigation_home()
    assert state.snapshot()["active_verse_index"] == 1

    state.set_scroll_mode("continuous")
    state.show(make_passage(), "clean_frame", "builtin_standard", "")
    content_revision = state.snapshot()["content_revision"]
    assert state.step_continuous_focus(1)
    scroll_snapshot = state.snapshot()
    assert scroll_snapshot["active_verse_index"] == 1
    assert scroll_snapshot["content_revision"] == content_revision
    assert state.step_continuous_focus(1)
    assert not state.step_continuous_focus(1)
    assert state.set_continuous_focus_index(0)
    assert state.snapshot()["active_verse_index"] == 0
    assert not state.set_continuous_focus_index(0)
    state.set_presentation_matte("light")
    state.set_presentation_aspect_ratio("4:3")
    state.set_presentation_transparent_blank(
        "image", "/user-assets/media/items/logo/logo.png", "cover"
    )
    state.set_parallel_options(True, "ORIGINAL", "side_by_side")
    state.set_layout_options("text_left", "bottom", "center", "clean", "scene")
    state.set_scene_style(
        {
            "card_position": "right",
            "card_size": "custom",
            "card_width": 65,
            "card_height": 100,
            "card_fill_edge": True,
            "content_anchor": "bottom",
            "text_alignment": "center",
            "font_size": 52,
            "line_spacing": 130,
            "aspect_ratio": "4:3",
            "background_animate": False,
            "background_motion_mode": "scroll",
            "background_motion_direction": "left_to_right",
            "background_motion_angle": 12,
            "background_motion_speed": 44,
            "background_reduced_motion": True,
            "background_intensity": 64,
            "background_auto_dim": True,
            "background_dim_strength": 28,
        },
        {"id": "transparent", "stylesheet_url": "", "fragment_url": "", "script_url": "", "capabilities": {"transparent": True}},
        {"id": "rounded_corner", "stylesheet_url": "", "fragment_url": "", "script_url": ""},
    )
    state.set_presentation_appearance(
        {
            "card_mode": "fixed",
            "background_mode": "fixed",
            "background_animate": False,
            "background_motion_mode": "orbital",
            "background_motion_direction": "clockwise",
            "background_motion_angle": 8,
            "background_motion_speed": 22,
            "background_reduced_motion": True,
            "background_intensity": 36,
            "background_auto_dim": True,
            "background_dim_strength": 14,
        },
        {
            "id": "gradient",
            "stylesheet_url": "",
            "fragment_url": "",
            "script_url": "",
            "capabilities": {"animation": True, "reduced_motion": True},
        },
        {
            "id": "plain_panel",
            "stylesheet_url": "",
            "fragment_url": "",
            "script_url": "",
        },
    )
    state.set_church_theme(DEFAULT_THEMES["royal"])
    state.set_idle_config(
        "Welcome",
        "Service begins soon",
        "/user-assets/logo.png",
        "text_only",
        "fullscreen_logo",
        "cover",
        False,
        False,
    )
    state.set_idle(True)
    snapshot = state.snapshot()
    assert snapshot["idle"]
    assert snapshot["idle_layout"] == "fullscreen_logo"
    assert snapshot["church_theme"]["accent"] == "#C3A15C"
    assert snapshot["parallel_layout"] == "side_by_side"
    assert snapshot["text_layout"] == "text_right"
    assert snapshot["card_position"] == "right"
    assert snapshot["card_width"] == 65
    assert snapshot["card_height"] == 100
    assert snapshot["card_fill_edge"] is True
    assert snapshot["presentation_aspect_ratio"] == "4:3"
    assert snapshot["presentation_card_mode"] == "fixed"
    assert snapshot["presentation_card_id"] == "plain_panel"
    assert snapshot["presentation_background_mode"] == "fixed"
    assert snapshot["presentation_background_id"] == "gradient"
    assert snapshot["presentation_background_motion_mode"] == "orbital"
    assert snapshot["presentation_background_intensity"] == 36
    assert snapshot["presentation_transparent_blank_mode"] == "image"
    assert snapshot["presentation_transparent_blank_image_url"].endswith(
        "/logo.png"
    )
    assert snapshot["presentation_transparent_blank_image_fit"] == "cover"
    assert snapshot["aspect_ratio"] == "16:9"
    assert snapshot["content_anchor"] == "bottom"
    assert snapshot["text_alignment"] == "center"
    assert snapshot["background_id"] == "transparent"
    assert snapshot["card_id"] == "rounded_corner"
    assert snapshot["background_animate"] is False
    assert snapshot["background_reduced_motion"] is True
    assert snapshot["background_intensity"] == 64
    assert snapshot["background_auto_dim"] is True
    assert snapshot["background_dim_strength"] == 28

    hymn = {
        "type": "hymn",
        "reference": "Test Hymn",
        "translation": "#42 · Example Author",
        "verses": [
            {"verse": 1, "verse_label": "Verse 1", "text": "First line", "paragraph_start": 1},
            {"verse": 2, "verse_label": "Chorus", "text": "Chorus line", "paragraph_start": 1},
        ],
    }
    state.set_idle(False)
    state.set_scroll_mode("verse_by_verse")
    state.show(hymn)
    assert state.snapshot()["content_type"] == "hymn"
    assert state.step_verse(1)
    assert not state.step_verse(1)

    state.set_scene_style(
        normalize_scene_style(
            "announcement",
            {
                "video_mode": "framed",
                "video_fit": "cover",
                # Legacy Scene Style values must no longer control a queued video.
                "video_loop": True,
                "video_muted": False,
            },
        ),
        {"id": "gradient", "stylesheet_url": "", "fragment_url": "", "script_url": "", "capabilities": {}},
        {"id": "simple_frame", "stylesheet_url": "", "fragment_url": "", "script_url": ""},
    )
    state.show({
        "type": "announcement",
        "media_kind": "video",
        "media_url": "/user-assets/items/test/test.mp4",
        "reference": "Welcome",
        "video_url": "/user-assets/items/test/test.mp4",
        "video_loop": False,
        "video_muted": True,
        "video_volume_linked": False,
        "video_output_volume": 60,
        "video_presentation_volume": 82,
        "verses": [],
    })
    announcement = state.snapshot()
    assert announcement["content_type"] == "announcement"
    assert announcement["video_mode"] == "framed"
    assert announcement["video_fit"] == "cover"
    assert announcement["video_loop"] is False
    assert announcement["video_muted"] is True
    # Legacy destination-volume fields must not reintroduce separate live gains.
    assert "video_volume_linked" not in announcement
    assert announcement["video_output_volume"] == 60
    assert "video_presentation_volume" not in announcement
    assert announcement["announcement_playback_state"] == "playing"
    playback_revision = announcement["announcement_playback_revision"]
    assert state.report_announcement_metadata(playback_revision, 30.0)
    assert state.announcement_pause()
    assert state.snapshot()["announcement_playback_state"] == "paused"
    assert state.announcement_seek(12.0)
    assert abs(state.snapshot()["announcement_playback_position"] - 12.0) < 0.05
    assert state.announcement_play()
    playing = state.snapshot()
    assert playing["announcement_playback_state"] == "playing"
    assert state.mark_announcement_ended(playing["announcement_playback_revision"], 30.0)
    assert state.snapshot()["announcement_playback_state"] == "ended"
    assert state.announcement_restart()
    assert state.snapshot()["announcement_playback_state"] == "playing"
    state.set_transparent_blank(True)
    transparent_pause = state.snapshot()
    assert transparent_pause["transparent_blank"] is True
    assert transparent_pause["announcement_playback_state"] == "paused"
    state.set_transparent_blank(False)
    assert state.snapshot()["announcement_playback_state"] == "playing"
    assert state.announcement_stop()
    assert state.snapshot()["announcement_playback_position"] == 0.0
    assert not state.step_verse(1)

    state.show({
        "type": "announcement",
        "media_kind": "video",
        "media_url": "/user-assets/items/loop/loop.mp4",
        "video_url": "/user-assets/items/loop/loop.mp4",
        "video_loop": True,
        "video_muted": False,
        "video_volume_linked": True,
        "video_output_volume": 74,
        "video_presentation_volume": 22,
        "reference": "Loop Test",
        "verses": [],
    })
    loop_video = state.snapshot()
    assert loop_video["video_loop"] is True
    assert loop_video["video_muted"] is False
    assert "video_volume_linked" not in loop_video
    assert loop_video["video_output_volume"] == 74
    assert "video_presentation_volume" not in loop_video
    assert not state.mark_announcement_ended(
        loop_video["announcement_playback_revision"], 10.0
    )

    state.show({
        "type": "announcement",
        "video_url": "/user-assets/items/legacy/legacy.mp4",
        "reference": "Legacy Video",
        "verses": [],
    })
    legacy_video = state.snapshot()
    assert legacy_video["media_kind"] == "video"
    assert legacy_video["announcement_playback_state"] == "playing"

    state.show({
        "type": "announcement",
        "media_kind": "image",
        "media_url": "/user-assets/items/logo/logo.png",
        "image_url": "/user-assets/items/logo/logo.png",
        "media_fit": "cover",
        "reference": "Church Logo",
        "verses": [],
    })
    image_state = state.snapshot()
    assert image_state["media_kind"] == "image"
    assert image_state["image_url"].endswith("logo.png")
    assert image_state["media_fit"] == "cover"
    assert image_state["announcement_playback_state"] == "stopped"

    state.show({
        "type": "announcement",
        "media_kind": "html",
        "media_url": "/user-assets/items/tithes/index.html",
        "html_url": "/user-assets/items/tithes/index.html",
        "reference": "Tithes",
        "verses": [],
    })
    html_state = state.snapshot()
    assert html_state["media_kind"] == "html"
    assert html_state["html_url"].endswith("index.html")
    assert html_state["announcement_playback_state"] == "stopped"

    state.show({"type": "transparent_blank", "reference": "Transparent Blank", "verses": []})
    blank_state = state.snapshot()
    assert blank_state["content_type"] == "transparent_blank"
    assert blank_state["transparent_blank"] is True
    assert blank_state["media_kind"] == ""


def test_template_manager(project_root: Path, temp_root: Path) -> None:
    root = temp_root / "component_packages" / "installed"
    bundled_root = project_root / "chi_rho_studio" / "component_packages" / "bundled"
    manager = TemplateManager(root, bundled_root)
    assert {item["id"] for item in manager.list_backgrounds()} == {
        "transparent", "single_color", "two_color_gradient", "gradient", "stars"
    }
    gradient = manager.get_background("gradient")
    stars = manager.get_background("stars")
    assert gradient["capabilities"]["safe_region"] == "center-wide"
    assert {"left_to_right", "right_to_left", "up_to_down", "down_to_up"} <= set(gradient["capabilities"]["directions"])
    assert stars["capabilities"]["safe_region"] == "full-frame-safe"
    assert stars["capabilities"]["animation"] is True
    assert stars["worker_script"] == "worker.js"
    assert manager.get_card("soft_glass")["built_in"] is True
    assert manager.get_card("linen_card")["built_in"] is True
    assert manager.get_card("linen_card")["source"] == "bundled"
    assert gradient["native_renderer"] is True
    assert (bundled_root / "backgrounds" / "stars" / "worker.js").is_file()
    background_package = temp_root / "sample.chirho-background"
    manifest = {
        "format_version": 1,
        "package_type": "background",
        "id": "example.clouds",
        "name": "Example Clouds",
        "render_mode": "html_css",
        "version": "1.0.0",
        "author": "Test",
        "stylesheet": "style.css",
        "fragment": "fragment.html",
        "capabilities": {
            "animation": True,
            "static_mode": True,
            "reduced_motion": True,
            "intensity": True,
            "theme_colors": True,
            "automatic_dimming": True,
            "recommended_dimming": 24,
            "safe_region": "center-wide",
            "motion_modes": ["scroll"],
            "directions": ["left_to_right", "right_to_left"],
            "angle": True,
            "speed": True,
        },
    }
    with zipfile.ZipFile(background_package, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr("style.css", "#backgroundHost { color: var(--crs-primary); opacity: .8; }")
        archive.writestr("fragment.html", '<div class="cloud"></div>')
    installed = manager.install(background_package, "background")
    assert installed["id"] == "example.clouds"
    assert installed["theme_compatibility"] == "full"
    assert installed["capabilities"]["reduced_motion"] is True
    assert installed["capabilities"]["intensity"] is True
    assert installed["capabilities"]["automatic_dimming"] is True
    assert installed["capabilities"]["recommended_dimming"] == 24
    assert installed["capabilities"]["safe_region"] == "center-wide"
    urls = manager.component_urls("background", "example.clouds")
    assert urls["stylesheet_url"] == ""
    assert urls["fragment_url"] == ""
    assert urls["script_url"] == "/component-html/installed/backgrounds/example.clouds"
    assert {item["id"] for item in manager.list_backgrounds()} >= {"transparent", "single_color", "two_color_gradient", "gradient", "stars", "example.clouds"}
    assert {item["id"] for item in manager.list_cards()} >= {"none", "plain_panel", "simple_frame", "rounded_corner", "soft_glass", "linen_card"}
    try:
        manager.install(background_package, "background")
    except FileExistsError:
        pass
    else:
        raise AssertionError("Existing package ids must not be replaced silently")
    copied = manager.install(
        background_package,
        "background",
        component_id_override="example.clouds.copy",
    )
    assert copied["id"] == "example.clouds.copy"
    replaced = manager.install(background_package, "background", replace=True)
    assert replaced["id"] == "example.clouds"

    manager.remove("background", "example.clouds")
    manager.remove("background", "example.clouds.copy")
    assert "example.clouds" not in {item["id"] for item in manager.list_backgrounds()}

    bundled_collision = temp_root / "bundled-collision.chirho-background"
    collision_manifest = dict(manifest)
    collision_manifest["id"] = "gradient"
    with zipfile.ZipFile(bundled_collision, "w") as archive:
        archive.writestr("manifest.json", json.dumps(collision_manifest))
        archive.writestr("style.css", "#backgroundHost { color: var(--crs-primary); }")
        archive.writestr("fragment.html", '<div class="rain"></div>')
    try:
        manager.install(bundled_collision, "background")
    except ValueError as error:
        assert "bundled component id" in str(error)
    else:
        raise AssertionError("Installed packages must not replace bundled ids")

    unsafe = temp_root / "unsafe.chirho-card"
    unsafe_manifest = {
        "format_version": 1,
        "package_type": "card",
        "id": "unsafe.card",
        "name": "Unsafe",
        "render_mode": "html_css",
        "stylesheet": "style.css",
    }
    with zipfile.ZipFile(unsafe, "w") as archive:
        archive.writestr("manifest.json", json.dumps(unsafe_manifest))
        archive.writestr("style.css", "#stage {}")
        archive.writestr("assets/run.exe", b"bad")
    try:
        manager.install(unsafe, "card")
    except ValueError as error:
        assert "not allowed" in str(error)
    else:
        raise AssertionError("Executable package assets must be rejected")

    hidden_script = temp_root / "hidden-script.chirho-card"
    hidden_manifest = {
        "format_version": 1,
        "package_type": "card",
        "id": "unsafe.fragment",
        "name": "Unsafe Fragment",
        "render_mode": "html_css",
        "stylesheet": "style.css",
        "fragment": "fragment.html",
    }
    with zipfile.ZipFile(hidden_script, "w") as archive:
        archive.writestr("manifest.json", json.dumps(hidden_manifest))
        archive.writestr("style.css", ".unsafe { color: var(--crs-primary); }")
        archive.writestr("fragment.html", '<div onclick="alert(1)">Bad</div>')
    try:
        manager.install(hidden_script, "card")
    except ValueError as error:
        assert "inline event handlers" in str(error)
    else:
        raise AssertionError("Scripts hidden in HTML fragments must be rejected")



def test_service_plans(temp_root: Path) -> None:
    source_library = MediaLibrary(temp_root / "service-plan-source-media")
    sources = temp_root / "service-plan-sources"
    sources.mkdir()
    video_source = sources / "welcome.mp4"
    video_source.write_bytes(b"portable-video")
    image_source = sources / "church-logo.png"
    image_source.write_bytes(b"portable-image")
    html_root = sources / "offering-scene"
    html_root.mkdir()
    html_entry = html_root / "index.html"
    html_entry.write_text("<h1>Offering</h1>", encoding="utf-8")
    (html_root / "style.css").write_text("h1 { font-size: 4rem; }", encoding="utf-8")

    video = source_library.import_file(video_source, "video", "Welcome Video")
    image = source_library.import_file(image_source, "image", "Church Logo")
    html = source_library.import_html(html_entry, "Offering Scene")
    video_url = source_library.source_url(video)
    image_url = source_library.source_url(image)
    html_url = source_library.source_url(html)
    queue = [
        make_passage(),
        {
            "type": "media",
            "media_id": video["id"],
            "media_kind": "video",
            "reference": "Welcome Video",
            "translation": "",
            "direction": "ltr",
            "verses": [],
            "media_url": video_url,
            "video_url": video_url,
            "video_filename": "welcome.mp4",
            "video_muted": False,
            "video_loop": True,
            "video_volume_linked": False,
            "video_output_volume": 47,
            "video_presentation_volume": 76,
            "source_snapshot": video["source"],
        },
        {
            "type": "media",
            "media_id": image["id"],
            "media_kind": "image",
            "reference": "Church Logo",
            "translation": "",
            "direction": "ltr",
            "verses": [],
            "media_url": image_url,
            "image_url": image_url,
            "source_snapshot": image["source"],
        },
        {
            "type": "media",
            "media_id": html["id"],
            "media_kind": "html",
            "reference": "Offering Scene",
            "translation": "",
            "direction": "ltr",
            "verses": [],
            "media_url": html_url,
            "html_url": html_url,
            "source_snapshot": html["source"],
        },
        {
            "type": "transparent_blank",
            "reference": "Transparent Blank",
            "translation": "",
            "direction": "ltr",
            "verses": [],
        },
    ]
    queue.append(
        {
            "type": "hymn",
            "reference": "Test Hymn",
            "translation": "Test Hymnal #101  ·  Test Author",
            "direction": "ltr",
            "hymn_id": 101,
            "hymn_title": "Test Hymn",
            "hymn_number": "101",
            "hymnal": "Test Hymnal",
            "author": "Test Author",
            "hymn_title_page_mode": "title_and_number",
            "language": "English",
            "arrangement": ["Verse 1", "Chorus", "Chorus"],
            "arrangement_items": [
                {
                    "checked": True,
                    "section": {
                        "label": "Verse 1",
                        "text": "First verse",
                        "section_type": "verse",
                    },
                },
                {
                    "checked": False,
                    "section": {
                        "label": "Verse 2",
                        "text": "Omitted verse",
                        "section_type": "verse",
                    },
                },
                {
                    "checked": True,
                    "section": {
                        "label": "Chorus",
                        "text": "Sing the chorus",
                        "section_type": "chorus",
                    },
                },
                {
                    "checked": True,
                    "section": {
                        "label": "Chorus",
                        "text": "Sing the chorus",
                        "section_type": "chorus",
                    },
                },
            ],
            "verses": [
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 0,
                    "verse_label": "",
                    "text": "",
                    "paragraph_start": 1,
                    "section_type": "title_page",
                    "hymn_title_page": True,
                },
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 1,
                    "verse_label": "Verse 1",
                    "text": "First verse",
                    "paragraph_start": 1,
                    "section_type": "verse",
                },
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 2,
                    "verse_label": "Chorus",
                    "text": "Sing the chorus",
                    "paragraph_start": 1,
                    "section_type": "chorus",
                },
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 3,
                    "verse_label": "Chorus",
                    "text": "Sing the chorus",
                    "paragraph_start": 1,
                    "section_type": "chorus",
                },
            ],
        }
    )
    queue[0].update(
        {
            "book_code": "PSA",
            "chapter": 23,
            "verse_start": 1,
            "verse_end": 3,
            "display_mode": "single",
            "parallel_source": "",
            "parallel_layout": "stacked",
        }
    )

    plan_path = temp_root / "Sunday Morning.chirho"
    save_events: list[dict] = []
    result = save_service_plan(
        plan_path,
        name="Sunday Morning",
        queue=queue,
        app_version=__version__,
        media_library=source_library,
        progress=save_events.append,
    )
    assert save_events[0]["phase"] == "preparing"
    assert save_events[-1]["phase"] == "complete"
    media_events = [event for event in save_events if event["phase"] == "media"]
    assert media_events
    assert media_events[-1]["bytes_total"] > 0
    assert media_events[-1]["bytes_done"] == media_events[-1]["bytes_total"]
    assert [event["bytes_done"] for event in media_events] == sorted(
        event["bytes_done"] for event in media_events
    )
    assert any(event["label"] == "Welcome Video" for event in media_events)
    assert result["path"] == plan_path.resolve()
    assert result["asset_count"] == 3
    assert result["missing_assets"] == []
    assert queue_digest(queue) == queue_digest(json.loads(json.dumps(queue)))
    info = read_service_plan_info(plan_path)
    assert info["name"] == "Sunday Morning"
    assert info["queue_count"] == 6
    assert info["required_translations"] == ["KJV"]
    with zipfile.ZipFile(plan_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == SERVICE_PLAN_FORMAT
        assert manifest["schema_version"] == 1
        assert "queue.json" in archive.namelist()
        assert any(name.startswith("assets/media/") for name in archive.namelist())

    destination_library = MediaLibrary(temp_root / "service-plan-destination-media")
    conflicting_video = sources / "conflicting-welcome.mp4"
    conflicting_video.write_bytes(b"different-video")
    occupied = destination_library.import_packaged_file(
        conflicting_video,
        kind="video",
        preferred_id=video["id"],
        title="Conflicting Welcome",
    )
    assert occupied["id"] == video["id"]
    loaded = load_service_plan(plan_path, media_library=destination_library)
    assert loaded["name"] == "Sunday Morning"
    assert loaded["queue_count"] == 6
    assert loaded["warnings"] == []
    loaded_video = loaded["queue"][1]
    assert loaded_video["media_id"] != occupied["id"]
    assert loaded_video["video_loop"] is True
    assert loaded_video["video_volume_linked"] is False
    assert loaded_video["video_output_volume"] == 47
    assert loaded_video["video_presentation_volume"] == 76
    assert destination_library.source_path(loaded_video["media_id"]).read_bytes() == b"portable-video"
    assert destination_library.source_path(occupied).read_bytes() == b"different-video"
    loaded_image = loaded["queue"][2]
    assert destination_library.source_path(loaded_image["media_id"]).read_bytes() == b"portable-image"
    loaded_html = loaded["queue"][3]
    assert destination_library.source_path(loaded_html["media_id"]).read_text(encoding="utf-8") == "<h1>Offering</h1>"
    loaded_hymn = loaded["queue"][5]
    assert loaded_hymn["reference"] == "Test Hymn"
    assert loaded_hymn["hymn_title"] == "Test Hymn"
    assert loaded_hymn["hymn_number"] == "101"
    assert loaded_hymn["hymn_title_page_mode"] == "title_and_number"
    assert loaded_hymn["verses"][0]["hymn_title_page"] is True
    assert loaded_hymn["arrangement"] == ["Verse 1", "Chorus", "Chorus"]
    assert [entry["checked"] for entry in loaded_hymn["arrangement_items"]] == [
        True,
        False,
        True,
        True,
    ]
    assert loaded_hymn["arrangement_items"][2]["section"] == loaded_hymn["arrangement_items"][3]["section"]
    item_count = len(destination_library.list_items())
    loaded_again = load_service_plan(plan_path, media_library=destination_library)
    assert len(destination_library.list_items()) == item_count
    assert loaded_again["queue"][1]["media_id"] == loaded_video["media_id"]

    original_created_at = info["created_at"]
    save_service_plan(
        plan_path,
        name="Sunday Morning",
        queue=queue,
        app_version=__version__,
        media_library=source_library,
    )
    assert read_service_plan_info(plan_path)["created_at"] == original_created_at

    csv_path = export_queue_csv(temp_root / "queue-export.csv", queue)
    imported_csv = import_queue_csv(csv_path)
    assert imported_csv == queue

    unsafe = temp_root / "unsafe.chirho"
    with zipfile.ZipFile(unsafe, "w") as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "format": SERVICE_PLAN_FORMAT,
                    "schema_version": 1,
                    "name": "Unsafe",
                    "queue_file": "queue.json",
                    "assets": [],
                }
            ),
        )
        archive.writestr("queue.json", json.dumps({"queue": []}))
        archive.writestr("../outside.txt", "bad")
    try:
        load_service_plan(unsafe, media_library=destination_library)
    except ServicePlanError as error:
        assert "unsafe path" in str(error)
    else:
        raise AssertionError("Unsafe Service Plan paths must be rejected")


def post_json(url: str, payload: dict) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def test_server(project_root: Path, temp_root: Path) -> None:
    assets = temp_root / "assets"
    installed_components = temp_root / "component_packages" / "installed"
    bundled_components = temp_root / "component_packages" / "bundled"
    assets.mkdir()
    (installed_components / "backgrounds" / "sample").mkdir(parents=True)
    (bundled_components / "cards" / "sample").mkdir(parents=True)
    (assets / "test.txt").write_text("asset-ok", encoding="utf-8")
    (assets / "test-video.mp4").write_bytes(b"0123456789abcdef")
    (assets / "scene file.html").write_text("<h1>Custom HTML</h1>", encoding="utf-8")
    (installed_components / "backgrounds" / "sample" / "template.css").write_text("/* installed */", encoding="utf-8")
    (bundled_components / "cards" / "sample" / "style.css").write_text("/* bundled */", encoding="utf-8")
    state = OutputState()
    state.set_scroll_mode("verse_by_verse")
    server_passage = make_passage()
    server_passage["navigation_home_index"] = 1
    state.show(server_passage)
    server = OutputServer(
        project_root / "templates" / "standard_renderer",
        assets,
        installed_components,
        bundled_components,
        state,
        port=18876,
    )
    server.start()
    try:
        base = f"http://127.0.0.1:{server.port}"
        with urllib.request.urlopen(f"{base}/api/health", timeout=5) as response:
            assert json.loads(response.read().decode("utf-8")) == {"ok": True, "version": __version__}
        preview_token = server.create_settings_preview_channel()
        preview_state = {"revision": 7, "content_type": "bible", "reference": "Genesis 1:1"}
        assert server.set_settings_preview_state(preview_token, preview_state) is True
        with urllib.request.urlopen(
            f"{base}/api/settings-preview-state?token={urllib.parse.quote(preview_token)}",
            timeout=5,
        ) as response:
            assert json.loads(response.read().decode("utf-8")) == preview_state
        server.close_settings_preview_channel(preview_token)
        with urllib.request.urlopen(f"{base}/user-assets/test.txt", timeout=5) as response:
            assert response.read() == b"asset-ok"
        with urllib.request.urlopen(f"{base}/component-assets/installed/backgrounds/sample/template.css", timeout=5) as response:
            assert response.read() == b"/* installed */"
        with urllib.request.urlopen(f"{base}/component-assets/bundled/cards/sample/style.css", timeout=5) as response:
            assert response.read() == b"/* bundled */"
        with urllib.request.urlopen(f"{base}/template-assets/backgrounds/sample/template.css", timeout=5) as response:
            assert response.read() == b"/* installed */"
        with urllib.request.urlopen(f"{base}/user-assets/scene%20file.html", timeout=5) as response:
            assert response.read() == b"<h1>Custom HTML</h1>"
        range_request = urllib.request.Request(
            f"{base}/user-assets/test-video.mp4",
            headers={"Range": "bytes=4-9"},
        )
        with urllib.request.urlopen(range_request, timeout=5) as response:
            assert response.status == 206
            assert response.headers["Accept-Ranges"] == "bytes"
            assert response.headers["Content-Range"] == "bytes 4-9/16"
            assert response.read() == b"456789"
        with urllib.request.urlopen(f"{base}/output?role=output", timeout=5) as response:
            page = response.read()
            assert b"layerA" in page
            assert b"layerB" in page
            assert b"chi-rho-render-state" in page
            assert b"/renderer?role=output&embedded=1" in page
        with urllib.request.urlopen(f"{base}/renderer?role=output&embedded=1", timeout=5) as response:
            page = response.read()
            assert b"async function loadComponentAssets" in page
            assert b"startWorkerBackground(scriptUrl)" in page
            assert b"startWorkerCard(scriptUrl)" in page
            assert b"backgroundStylesheet" not in page
            assert b"cardStylesheet" not in page
            assert b"fullscreen_logo" in page
            assert b"church_theme" in page
            assert b"parallel-pair" in page
            assert b"presentation-clean" in page
            assert b"mediaImage" in page
            assert b"mediaHtml" in page
            assert b"transparent-blank" in page
        result = post_json(f"{base}/api/verse-step", {"direction": 1})
        assert result["moved"] is True
        result = post_json(f"{base}/api/verse-top", {})
        assert result["active_verse_index"] == 1
    finally:
        server.stop()



def test_native_qt_multimedia_video_output_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    native = (project_root / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    assert "NativeVideoOutput, RasterVideoBackdropController" in source
    assert 'self.cef_custom_html.create_host("preview"' in "".join(source.split())
    process = (project_root / "chi_rho_studio/presentation_process.py").read_text(encoding="utf-8")
    controller = (project_root / "chi_rho_studio/presentation_controller.py").read_text(encoding="utf-8")
    assert 'PresentationController(' in source
    assert 'CefCompositeSceneHost(' in process and 'role="presentation"' in "".join(process.split())
    assert 'QProcess(' in controller and 'chi_rho_studio.presentation_process' in controller
    assert 'native_video=1' in (project_root / "chi_rho_studio" / "cef_custom_html.py").read_text(encoding="utf-8")
    assert 'report_transport=True' in source
    audio = (project_root / "chi_rho_studio/presentation_audio.py").read_text(encoding="utf-8")
    assert 'QMediaPlayer' in native
    assert 'QAudioSink' in audio and 'QMediaDevices' in audio
    assert 'self.worker.moveToThread(self.thread)' in audio
    assert 'from PySide6.QtMultimediaWidgets import QVideoWidget' in native
    assert 'class RasterVideoBackdropController' in native
    assert 'QPixmap.fromImage(image)' in native
    assert 'self.player.setVideoOutput(self.video_widget)' in native
    assert 'self.native_video.set_media_geometry(geometry)' in native
    assert 'def _scene_frame_geometry' in native
    assert 'self._media_rect_normalized is not None' in native
    assert 'self._scene_frame_geometry()' in native
    assert 'str(snapshot.get("video_mode", "fullscreen")) == "fullscreen"' in native
    assert 'if not self.native_video.fullscreen_media:' in native
    assert 'if self.renderer_page.isVisible():' in native
    assert 'painter.fillRect(self.rect(), QColor("#000000"))' in native
    assert 'if self.role == "presentation":' in native
    assert 'self.player.setAudioOutput(None)' in native
    assert 'QMediaDevices.defaultAudioOutput()' in audio
    assert 'QMediaDevices.audioOutputs()' in audio
    assert 'audioOutputsChanged.connect' in audio
    assert 'bool(snapshot.get("video_muted", False))' in native
    assert 'self._pcm_output.set_gain(' in native
    assert '0.0 if muted else self._quick_adjusted_linear_volume(base_volume, effective_volume)' in native
    assert 'announcement_playback_updated_at' in native
    assert 'announcement_playback_revision' in native
    assert 'self._report_duration_if_available(snapshot)' in native
    assert 'self._last_reported_metadata' in native
    assert 'visual_target_ms = max(0, int(round(duration * 1000)) - 50)' in native
    assert 'str(snapshot.get("announcement_playback_state", "")) == "playing"' in native
    assert 'tolerance_ms = 120 if playback_state == "playing" else 80' in native
    assert 'const nativeVideoOutput = params.get("native_video") === "1";' in renderer
    assert 'if (nativeVideoOutput) {' in renderer
    assert 'nativeVideoOutput' in renderer


def test_obs_transition_normalization() -> None:
    transitions = normalize_transition_list(
        [
            {"transitionName": "Fade", "transitionKind": "fade_transition"},
            {"transitionName": "Cut", "transitionKind": "cut_transition"},
            {"transitionName": "Fade", "transitionKind": "fade_transition"},
        ]
    )
    assert [item["name"] for item in transitions] == ["Cut", "Fade"]
    assert transition_is_fixed(transitions, "Cut")
    assert not transition_is_fixed(transitions, "Fade")
    assert normalize_transition_duration(1) == 50
    assert normalize_transition_duration(99_999) == 20_000
    assert normalize_transition_list([])[0]["name"] == DEFAULT_OBS_TRANSITION


def test_obs_operator_controls_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    obs = (project_root / "chi_rho_studio" / "obs_control.py").read_text(encoding="utf-8")
    controls = (project_root / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")
    styles = (project_root / "chi_rho_studio" / "scene_styles.py").read_text(encoding="utf-8")
    transitions = (project_root / "chi_rho_studio" / "obs_transitions.py").read_text(encoding="utf-8")

    assert "from .obs_control import ObsWebSocketClient" in source
    assert "OperatorControlsPanel," in source
    assert "from .obs_transitions import" in source
    assert 'self.controls_position_combo.addItem' not in source
    assert 'self.controls_position = "side"' in source
    assert 'self._obs_connection_page(values)' in source
    assert 'self._obs_manual_scenes_page(values)' not in source
    assert 'self._obs_queue_items_page(values)' in source
    settings_init = _python_method_source(source, "SettingsDialog", "__init__")
    assert 'self._deferred_settings_page(' in settings_init
    assert 'self._quick_output_page(self._settings_open_values)' in settings_init
    assert 'self._operator_layout_page(values)' not in source
    quick_page = source.split('def _quick_output_page', 1)[1].split('def _', 1)[0]
    assert 'self.controls_position_combo = QComboBox()' not in quick_page
    assert 'Reload Transitions' in quick_page
    assert 'Bottom mode uses' not in quick_page
    assert 'settings.operator_controls.layout_note' in quick_page
    assert '"OBS Studio"' in source
    assert '"Content Libraries"' in source
    assert '"Operator Controls"' in source
    assert '"Function Buttons"' in source
    assert '"Browser Output"' in source
    assert 'self._startup_session_page(values)' in source
    assert 'self._audio_output_page()' in source
    assert 'self._browser_output_url()' in source
    assert 'self._copy_browser_output_url' in source
    assert 'settings.browser_output.copy' in source
    assert 'settings.audio.device_routing_note' in source
    audio_page = _python_method_source(source, "SettingsDialog", "_audio_output_page")
    assert 'self.presentation_audio_device_controls = PresentationAudioDeviceControls(' in audio_page
    assert 'self.media_preview_audio_device_controls = PresentationAudioDeviceControls(' in audio_page
    assert 'OBS uses its own audio routing.' in audio_page
    assert 'self._keyboard_shortcuts_page()' in source
    assert '"OBS Media Display"' in source
    assert 'These settings control Media in Preview and OBS/browser output.' in source
    assert 'Presentation uses its own centered Large Card size.' in source
    assert 'self.media_fit_combo = QComboBox()' not in source
    assert 'self.obs_transparent_scene_combo' in source
    assert 'self.obs_idle_scene_combo' not in source
    assert 'self.obs_transparent_transition_field' in source
    assert 'self.obs_idle_transition_field' not in source
    # Legacy scene-slot storage remains only for workspace migration; the retired Settings page is gone.
    assert 'def _obs_manual_scenes_page' not in source
    assert '"obs_scene_slot_count"' in source
    assert 'for index in range(MAX_OBS_SCENE_SLOTS)' in source
    assert 'class ColorSwatchField' in source
    assert 'self.swatch = QPushButton()' in source
    assert 'Choose Icon Color' in source
    assert 'obs_scenes=self._obs_known_scenes' in source
    assert 'obs_transitions=self._obs_known_transitions' in source
    assert '"obs_scene": self._obs_scene_value()' in source
    assert '"obs_transition": self.obs_transition_field.transition_name()' in source
    assert 'Transparent Blank OBS Scene' in source
    assert 'Sets the OBS scene used when [Blank] Transparent Blank is taken from the Service Queue or Media tab.' in source
    assert 'OBS Scene Switching' in source
    assert 'When leaving Transparent Blank' in source
    assert 'transition_label=tr("settings.obs.transition", "Transition")' in source
    assert 'Connect to OBS' in source
    assert 'Configure Function Buttons' in source
    assert 'Configure Scene Buttons' not in source
    assert 'def _toggle_obs_connection_from_settings' in source
    assert 'client.configure(' in source
    assert 'Function Buttons are configured under Operator Controls' in source
    assert 'def _refresh_function_button_media_targets' in source
    assert 'def _refresh_settings_media_dependents' in source
    assert 'self._refresh_function_button_media_targets()' in source
    assert 'self._refresh_presentation_preview_media_combo()' in source
    assert 'self._refresh_presentation_transparent_blank_images(preferred_image_id)' in source
    assert 'if self._transparent_queue_item_live:' in source
    assert 'if content_type == "transparent_blank":' in source
    assert 'return str(self.obs_transparent_scene or "").strip()' in source
    assert 'self.obs_idle_scene = ""' in source
    assert 'def _reset_obsolete_obs_scene_mappings' in source
    reset_body = source.split('def _reset_obsolete_obs_scene_mappings', 1)[1].split('def _obs_scenes_changed', 1)[0]
    assert 'slot["scene"] = ""' in reset_body
    assert 'slot["obs_scene"] = ""' in reset_body
    assert 'style["obs_scene"] = ""' in reset_body
    assert 'self.obs_transparent_scene = ""' in reset_body
    assert 'self.obs_idle_scene = ""' in reset_body
    scenes_changed = source.split('def _obs_scenes_changed', 1)[1].split('def _obs_transitions_changed', 1)[0]
    assert 'self._reset_obsolete_obs_scene_mappings(normalized)' in scenes_changed
    assert 'self._refresh_quick_recall_availability(normalized)' in scenes_changed
    assert 'self._refresh_quick_recall_availability([])' in scenes_changed
    assert 'dialog.update_obs_scenes(normalized)' in scenes_changed
    scene_style_update = source.split('class SceneStyleEditor', 1)[1].split('def update_obs_transitions', 1)[0].rsplit('def update_obs_scenes', 1)[1]
    assert 'selected in self._obs_scenes' in scene_style_update
    assert 'addItem(selected, selected)' not in scene_style_update
    settings_update = source.split('class SettingsDialog', 1)[1].split('class MainWindow', 1)[0].split('def update_obs_scenes', 1)[1].split('def update_obs_transitions', 1)[0]
    assert 'selected in self._obs_known_scenes' in settings_update
    assert 'addItem(selected, selected)' not in settings_update
    assert 'self._obs_transition_profile_for_scene' in source
    assert 'self.obs_client.current_scene' in source
    assert 'self.obs_transition_override_enabled' not in source
    assert 'self.blank_button.hide()' in source
    assert 'self.obs_client.disconnect_from_obs()' in source
    assert 'self.obs_header_widget = QWidget(central)' in source
    assert 'self.obs_header_button.clicked.connect(self._toggle_obs_connection)' in source
    assert source.index('self.obs_header_widget = QWidget(central)') < source.index('self.url_label = ClickableLabel')
    assert 'def _set_obs_connection_state' in source
    assert 'def _obs_midpoint_delay_for_scene' in source
    assert 'normalize_transition_duration(duration) // 2' in source
    assert 'def _schedule_internal_output_change' in source
    assert 'self._obs_midpoint_timer.start(midpoint_delay)' in source
    assert 'self._cancel_pending_internal_output_change()' in source
    assert 'def _show_item_now' in source
    show_now = source.split('def _show_item_now', 1)[1].split('def _scene_component_urls', 1)[0]
    assert 'self._switch_obs_scene(' not in show_now

    assert "from PySide6.QtWebSockets import QWebSocket" in obs
    assert 'SCENE_TRANSITION_OUTPUT_SUBSCRIPTIONS = (1 << 2) | (1 << 4) | (1 << 6)' in obs
    assert '"GetSceneList"' in obs
    assert '"GetSceneTransitionList"' in obs
    assert '"GetCurrentSceneTransition"' in obs
    assert '"GetStreamStatus"' in obs
    assert '"SetCurrentSceneTransition"' in obs
    assert '"SetCurrentSceneTransitionDuration"' in obs
    assert '"SetCurrentProgramScene"' in obs
    assert '"op": 8' in obs
    assert '"executionType": 0' in obs
    assert '"StartStream"' not in obs
    assert '"StopStream"' not in obs
    assert '"ToggleStream"' not in obs
    assert 'CurrentProgramSceneChanged' in obs
    assert 'CurrentSceneTransitionChanged' in obs
    assert 'CurrentSceneTransitionDurationChanged' in obs
    assert 'StreamStateChanged' in obs

    assert 'class ElidedButton' in controls
    assert 'Qt.TextElideMode.ElideRight' in controls
    assert 'class OperatorControlsPanel' in controls
    assert 'border-radius: 17px' in controls
    assert 'left = kind == "expand"' in controls
    assert 'width = 46 if self._collapsed else 190' in controls
    assert 'self.setFixedWidth(width)' in controls
    assert 'self.stack.setFixedWidth(width)' in controls
    assert 'setCollapsed' in controls
    # Scene controls survive only as hidden compatibility proxies.
    assert 'configureSceneSlots' in controls
    assert 'MIN_OBS_SCENE_SLOTS = 0' in controls
    assert 'DEFAULT_OBS_SCENE_SLOT_COUNT = 4' in controls
    assert 'MAX_OBS_SCENE_SLOTS = 8' in controls
    assert 'OBS_SCENE_ICON_OPTIONS' in controls
    assert 'normalize_obs_scene_icon_color' in controls
    assert 'Legacy Scene Button widgets remain as hidden compatibility proxies' in controls
    assert 'button.hide()' in controls
    assert 'self._side_obs = QVBoxLayout()  # legacy compatibility; intentionally empty' in controls
    assert 'Bottom Operator Controls were retired in 0.15.1eh' in controls
    set_mode = controls.split('def setMode', 1)[1].split('def _apply_side_width', 1)[0]
    assert 'self._mode = "side"' in set_mode
    assert 'self.stack.setCurrentWidget(' in set_mode
    assert 'self.bottom_connection_status' not in controls
    assert 'self.bottom_connection_dot' not in controls
    assert 'self.bottom_connection_label' not in controls
    assert 'self._available_scenes: set[str] = set()' in controls
    assert 'available_scenes: list[str] | None = None' in controls
    assert 'scene in self._available_scenes' in controls
    assert 'configureTransitions' not in controls
    assert 'Override Transitions' not in controls
    assert 'transitionOverrideChanged' not in controls
    assert '_side_obs.addWidget(self.connection_button)' not in controls
    assert '_bottom_second_row.addWidget(self.connection_button)' not in controls
    assert 'self.connection_icon_button.clicked.connect' not in controls
    assert 'Status-only in the collapsed rail' in controls
    assert 'self._collapsed_function_layout = QVBoxLayout()' in controls
    assert 'def _rebuild_collapsed_function_layout' in controls
    assert 'self._collapsed_function_group_separators' in controls
    assert 'self._collapsed_function_group_markers' in controls
    assert 'custom_group_name[:1].upper()[:1]' in controls
    assert 'else str(group)' in controls
    assert 'marker.setToolTip(marker_tip)' in controls
    assert 'separator.setFixedWidth(30)' in controls
    assert '#62d45f' in controls
    assert '#e15759' in controls

    assert '"obs_scene": ""' in styles
    assert '"obs_transition": DEFAULT_OBS_TRANSITION' in styles
    assert '"obs_transition_duration": DEFAULT_OBS_TRANSITION_DURATION' in styles

    assert 'DEFAULT_OBS_TRANSITION = "Cut"' in transitions
    assert 'DEFAULT_OBS_TRANSITION_DURATION = 300' in transitions
    assert 'MIN_OBS_TRANSITION_DURATION = 50' in transitions
    assert 'MAX_OBS_TRANSITION_DURATION = 20_000' in transitions
    assert 'def transition_is_fixed' in transitions



def test_custom_quick_output_buttons_regression(project_root: Path) -> None:
    main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    controls = (project_root / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")

    # Unified F1-F12 Function Button data model.
    assert "MIN_QUICK_OUTPUT_SLOTS = 0" in controls
    assert "DEFAULT_QUICK_OUTPUT_SLOT_COUNT = 12" in controls
    assert "MAX_QUICK_OUTPUT_SLOTS = 12" in controls
    assert "QUICK_OUTPUT_ICON_OPTIONS" in controls
    assert '("play", "Play")' in controls
    assert 'elif kind == "play":' in controls
    assert "def configureQuickOutputSlots" in controls
    assert "self.quick_output_buttons = [" in controls
    assert "self.quick_output_icon_buttons = [" in controls
    assert '"Function Button {number}"' in controls
    assert '"Not Assigned"' in main_source
    assert '"Quick Action"' in main_source
    assert '"Quick Recall"' in main_source
    assert '"OBS Scene"' in main_source
    assert '"Group"' in main_source
    assert '"Button Type"' in main_source
    assert '"Recall Target"' in main_source
    assert '"On Exit"' in main_source
    assert '"Presentation Action"' in main_source
    assert '"Button Behavior"' in main_source
    assert '"Transition"' in main_source
    assert '"OBS Transition"' in main_source
    assert "self.quick_output_slot_bodies" in main_source
    assert 'body_widget.setVisible(assigned)' in main_source
    assert 'set_widgets_visible(quick, button_type == "quick_action")' in main_source
    assert 'set_widgets_visible(recall, button_type == "quick_recall")' in main_source
    assert 'set_widgets_visible(obs, button_type == "obs_scene")' in main_source
    assert "def refresh_group_ui" in main_source
    assert 'self.function_button_group_sizes = normalize_function_button_group_sizes(' in main_source
    assert 'return function_button_groups_from_sizes(self.function_button_group_sizes)' in main_source

    # Legacy workspaces migrate F1-F4 in place and old OBS Scene Buttons to F5-F12.
    assert "def _function_button_shortcut_id" in main_source
    assert "def _migrate_function_button_slots" in main_source
    assert 'if slot < 4:' in main_source
    assert 'return f"quick_output_{slot + 1}"' in main_source
    assert 'return f"obs_scene_{slot - 3}"' in main_source
    assert 'scene_index = index - 4' in main_source
    assert '"button_type": "obs_scene" if assigned else "not_assigned"' in main_source
    assert 'slot.setdefault("group", 1)' in main_source
    assert '"group": 2' in main_source

    # Settings always show twelve compact rows; live controls hide Not Assigned slots.
    assert 'for index in range(MAX_QUICK_OUTPUT_SLOTS):' in main_source
    assert 'self.quick_output_type_combos' in main_source
    assert 'self.quick_output_group_combos' in main_source
    assert 'self.quick_output_direct_scene_combos' in main_source
    assert 'self.quick_output_direct_obs_transition_fields' in main_source
    assert 'def _function_slot_assigned' in controls
    assert 'def _visible_function_indices' in controls
    assert 'get("button_type", "not_assigned")).casefold() != "not_assigned"' in controls
    assert 'self._side_function_group_separators' in controls
    assert 'separator.setFrameShape(QFrame.Shape.HLine)' in controls
    assert 'group != previous_group' in controls
    assert 'previous_group = group' in controls

    # Side-only group layout: named groups, on-demand creation, and compact rail.
    assert 'self._side_output.addSpacing(6)' in controls
    assert 'MAX_FUNCTION_BUTTONS_PER_GROUP = 11' in controls
    assert 'self._side_function_group_headings' in controls
    assert 'group_name = self._function_group_names[group - 1].strip()' in controls
    assert 'Bottom Operator Controls were retired in 0.15.1eh' in controls
    assert 'MAX_FUNCTION_BUTTONS_PER_GROUP' in main_source
    assert 'normalize_function_button_groups' in controls
    assert 'function_button_groups_from_sizes(self.function_button_group_sizes)' in main_source
    assert 'self.function_button_group_add_button.clicked.connect(add_group)' in main_source
    assert 'self.function_button_group_remove_button.clicked.connect(remove_group)' in main_source
    assert '"function_button_group_sizes": list(self.function_button_group_sizes)' in main_source
    assert 'settings.function_buttons.group_number' in main_source
    assert 'name_entry.textChanged.connect(refresh_group_ui)' in main_source
    assert 'name = self.function_button_group_name_entries[' in main_source
    assert 'self.function_button_group_name_entries' in main_source
    assert 'self.function_button_group_drag_handles' in main_source
    assert 'FunctionGroupDragHandle' in main_source
    assert 'class FunctionGroupDragHandle(QLabel)' in main_source
    assert 'self.setFocusPolicy(Qt.FocusPolicy.NoFocus)' in main_source
    assert 'FunctionGroupDropList' in main_source
    assert 'application/x-chi-rho-function-button-group' in main_source
    assert 'reorderRequested = Signal(int, int)' in main_source
    assert 'self.function_button_group_drop_list.reorderRequested.connect(move_group_to)' in main_source
    assert 'def move_assignment(index: int, delta: int)' in main_source
    assert 'def move_group_to(group_number: int, target_group: int)' in main_source
    assert 'blocks.insert(target_group - 1, moved_block)' in main_source
    assert 'sizes.insert(target_group - 1, moved_size)' in main_source
    assert 'names.insert(target_group - 1, moved_name)' in main_source
    assert 'reordered = [assignment for block in blocks for assignment in block] + no_group' in main_source
    assert 'Duplicate assignment — also used by {buttons}' in main_source
    assert 'duplicate_marker = QLabel("*", heading)' in main_source
    assert 'heading_layout.insertWidget(0, duplicate_marker)' in main_source
    assert 'recall_target = str(assignment.get("recall_data") or "").strip()' in main_source
    assert 'return (button_type, recall_target) if recall_target else None' in main_source
    assert 'scene_target = str(assignment.get("obs_scene") or "").strip()' in main_source
    assert 'return (button_type, scene_target) if scene_target else None' in main_source
    assert 'marker.setVisible(True)' in main_source
    assert 'marker.setVisible(False)' in main_source
    assert '_operator_icon_with_live_marker' not in controls
    assert 'controls.obs_scene_active' in controls

    # Operator Controls now live only beside Preview; the retired bottom host is gone.
    assert 'right_workspace = QWidget(central)' in main_source
    assert 'self._operator_workspace_splitter = QSplitter(Qt.Horizontal)' in main_source
    assert 'queue_panel = self._queue_panel()' in main_source
    assert 'preview_panel = self._preview_panel()' in main_source
    assert 'self._operator_workspace_splitter.addWidget(queue_panel)' in main_source
    assert 'self._operator_workspace_splitter.addWidget(preview_panel)' in main_source
    assert 'self._bottom_controls_host = QWidget(right_workspace)' not in main_source
    place_controls = main_source.split('def _place_operator_controls', 1)[1].split('def _operator_controls_collapsed_changed', 1)[0]
    assert 'panel.setMode("side")' in place_controls
    assert 'self._side_controls_layout.addWidget(panel)' in place_controls

    # F1-F12 all activate the unified engine while keeping historic shortcut IDs.
    assert '("quick_output_1", "settings.shortcuts.function_button_1"' in main_source
    assert '("quick_output_4", "settings.shortcuts.function_button_4"' in main_source
    assert '("obs_scene_1", "settings.shortcuts.function_button_5"' in main_source
    assert '("obs_scene_8", "settings.shortcuts.function_button_12"' in main_source
    assert '"Activate Function Button 1"' in main_source
    assert '"Activate Function Button 12"' in main_source
    for index in range(4, 12):
        legacy_scene = index - 3
        assert f'"obs_scene_{legacy_scene}": lambda: self._activate_quick_output_slot({index})' in main_source
    assert "def _activate_quick_output_slot" in main_source
    activate = main_source.split("def _activate_quick_output_slot", 1)[1].split("def _activate_function_obs_scene_slot", 1)[0]
    assert 'button_type == "not_assigned"' in activate
    assert 'button_type == "quick_recall"' in activate
    assert 'button_type == "obs_scene"' in activate
    assert 'self._activate_function_obs_scene_slot(index, slot)' in activate

    # Direct OBS Function Buttons are OBS-only and cancel temporary/toggle state.
    assert "def _activate_function_obs_scene_slot" in main_source
    direct_obs = main_source.split("def _activate_function_obs_scene_slot", 1)[1].split("def _activate_obs_scene_slot", 1)[0]
    assert 'self._remember_opening_passage_live_position()' in direct_obs
    assert 'self._clear_quick_recall()' in direct_obs
    assert 'self._cancel_pending_internal_output_change()' in direct_obs
    assert 'self._clear_quick_output_toggle()' in direct_obs
    assert 'self._switch_obs_scene(' in direct_obs
    assert '_apply_quick_output_presentation_action' not in direct_obs

    # Quick Action and Quick Recall behavior from the prior confirmed candidates remains.
    assert "def setQuickOutputActive" in controls
    assert "def setQuickOutputPresentationState" in controls
    assert "def _quick_output_slot_is_live" in controls
    assert "active_border = normalize_quick_output_icon_color(color)" in controls
    assert "presentation_changes = action in" in controls
    assert "self._connected and scene_available" in controls
    assert "def _quick_output_can_control_obs" in main_source
    assert "A different Quick Action starts a new operator action" in main_source
    assert "self._cancel_pending_internal_output_change()" in main_source
    assert 'transition = normalize_transition_name(' in main_source
    assert 'duration = normalize_transition_duration(' in main_source
    assert "def _active_quick_output_obs_exit_profile" in main_source
    assert "A queue take cancels an active Quick Action" in main_source
    assert 'quick_exit_transition if quick_obs_exit else None' in main_source
    assert 'quick_previous_scene' in main_source
    assert 'new action captures the state' in main_source
    assert '"Ctrl+R"' in main_source
    assert '"blank_restore", "settings.shortcuts.blank_restore"' not in main_source
    assert '"idle_toggle", "settings.shortcuts.idle_toggle"' not in main_source

    # New Settings serialization is authoritative; old scene-slot values are mirrors only.
    # Unopened deferred controls must preserve their captured settings.
    values = _python_method_source(main_source, "SettingsDialog", "values")
    assert 'function_slots = copy.deepcopy(' in values
    assert 'self._settings_open_values.get("quick_output_slots", [])' in values
    assert 'function_page_loaded = hasattr(self, "quick_output_type_combos")' in values
    assert 'if function_page_loaded:' in values
    assert 'range(MAX_QUICK_OUTPUT_SLOTS if function_page_loaded else 0)' in values
    assert '"quick_output_slot_count": MAX_QUICK_OUTPUT_SLOTS' in main_source
    assert '"quick_output_slots": function_slots' in main_source
    assert '"function_button_group_names"' in main_source
    assert 'legacy_scene_slots' in main_source
    assert '"obs_scene_slots":(legacy_scene_slotsiffunction_page_loadedelsecopy.deepcopy(self._settings_open_values.get("obs_scene_slots",[])))' in "".join(values.split())
    assert 'raw_quick_output_slots = _migrate_function_button_slots(settings)' in main_source
    assert 'self.quick_output_slots = self._normalize_quick_output_slots(' in main_source
    assert 'self.quick_output_slot_count = MAX_QUICK_OUTPUT_SLOTS' in main_source

    # Old visible Scene Button UI is retired, while hidden proxies keep source/API compatibility.
    assert 'self._obs_manual_scenes_page(values)' not in main_source
    assert 'Configure Function Buttons' in main_source
    assert 'Configure Scene Buttons' not in main_source
    assert 'Legacy Scene Button widgets remain as hidden compatibility proxies' in controls
    assert 'self._side_obs = QVBoxLayout()  # legacy compatibility; intentionally empty' in controls

    # Transparent Blank remains a queueable Media item in addition to a Function Button action.
    assert '"type": "transparent_blank"' in main_source
    assert 'self.i18n.tr("main.transparent_blank", "Transparent Blank")' in main_source
    legacy_toggle = main_source.split('def _toggle_transparent_blank', 1)[1].split('def _apply_transparent_blank_state', 1)[0]
    assert 'self._schedule_internal_output_change(' in legacy_toggle
    assert '"",' in legacy_toggle
    assert 'self.obs_transparent_scene' not in legacy_toggle


def test_settings_pending_output_and_bottom_actions_regression(project_root: Path) -> None:
    main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    controls = (project_root / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")

    assert 'OUTPUT_AFFECTING_SETTING_KEYS = frozenset' in main_source
    assert 'self.output_settings_notice = QWidget(panel)' in main_source
    assert 'Output changes pending — visible on the next slide' in main_source
    assert 'self.output_settings_refresh_button.clicked.connect(' in main_source
    assert 'def _refresh_pending_output_settings' in main_source
    assert 'def _apply_pending_output_settings_for_next_slide' in main_source
    assert 'self._applied_output_settings_signature' in main_source
    assert 'self._set_output_settings_pending(False)' in main_source

    settings_body = main_source.split('def _open_settings_at', 1)[1].split('def _change_workspace', 1)[0]
    assert 'settings_before = copy.deepcopy(self._settings_snapshot())' in settings_body
    assert 'changed_keys = {' in settings_body
    assert 'if changed_keys:' in settings_body
    assert 'self._refresh_output_settings_pending_state()' in settings_body
    assert 'self._apply_output_settings()' not in settings_body
    assert 'self._show_item(self.queue[self.current_queue_index])' not in settings_body

    show_item_body = main_source.split('def _show_item(self, item: dict)', 1)[1].split('def _show_item_now', 1)[0]
    assert 'self._apply_pending_output_settings_for_next_slide()' in show_item_body
    navigate_body = main_source.split('def navigate_output', 1)[1].split('def step_current_verse', 1)[0]
    assert 'self._apply_pending_output_settings_for_next_slide()' in navigate_body
    assert 'elif kind == "refresh":' in controls


def test_quick_presentation_volume_and_header_settings_regression(project_root: Path) -> None:
    main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    native_source = (project_root / "chi_rho_studio" / "native_video.py").read_text(encoding="utf-8")
    icons_source = (project_root / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")

    assert 'self.header_settings_button.setIcon(_operator_icon("settings"))' in main_source
    assert 'self.header_settings_button.clicked.connect(self.open_settings)' in main_source
    preview_body = main_source.split('def _preview_panel', 1)[1].split('def _refresh_media_results', 1)[0]
    assert 'preview.quick_volume' in preview_body
    assert 'self.quick_volume_mute_button' in preview_body
    assert 'self.quick_volume_slider = QSlider(Qt.Horizontal, panel)' in preview_body
    assert 'self.quick_volume_slider.setRange(0, 100)' in preview_body
    assert 'self.quick_volume_slider.valueChanged.connect(' in preview_body
    assert 'self._set_quick_presentation_volume' in preview_body
    assert 'self.quick_volume_mute_lock_button' in preview_body
    assert 'settings = QPushButton(self.i18n.tr("menu.settings", "Settings…"))' not in preview_body

    volume = _python_method_source(main_source, "MainWindow", "_set_quick_presentation_volume")
    mute = _python_method_source(main_source, "MainWindow", "_toggle_quick_presentation_mute")
    assert 'self.state.set_live_media_audio(volume=max(0, min(100, int(volume))))' in volume
    assert 'self.state.set_live_media_audio(muted=bool(muted))' in mute
    snapshot_body = main_source.split('def _settings_snapshot', 1)[1].split('def _set_settings', 1)[0]
    assert '_presentation_quick_volume_offset' not in snapshot_body
    assert '_presentation_quick_muted' not in snapshot_body
    assert 'window.sync_presentation_audio()' in main_source
    controller = (project_root / "chi_rho_studio/presentation_controller.py").read_text(encoding="utf-8")
    assert 'def sync_presentation_audio(self)' in controller
    assert 'self.manager.sync_presentation_audio_policy()' in controller
    assert 'self.cef_custom_html.sync_presentation_audio_policy()' in main_source

    assert 'self._pcm_output.set_gain(' in native_source
    assert 'self._apply_presentation_audio()' in native_source
    assert 'def _quick_adjusted_linear_volume(' in native_source
    # OBS and Presentation use one linear percentage; no second log conversion.
    namespace = {}
    exec(_python_method_source(native_source, "NativeVideoOutput", "_quick_adjusted_linear_volume"), namespace)
    gain = namespace["_quick_adjusted_linear_volume"]
    for percent, expected in ((-10, 0), (0, 0), (35, .35), (100, 1), (120, 1)):
        assert gain(100, percent) == expected
    assert 'self._apply_presentation_audio(snapshot)' in native_source
    assert '0.0 if muted else self._quick_adjusted_linear_volume(base_volume, effective_volume)' in native_source
    assert 'elif kind in {"volume", "muted"}:' in icons_source
    assert 'elif kind == "settings":' in icons_source



def test_settings_internal_scrolling_and_stable_geometry_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    settings = source.split("class SettingsDialog", 1)[1].split("class MainWindow", 1)[0]

    wrap = settings.split("def _wrap_settings_page", 1)[1].split("def navigation_state", 1)[0]
    assert "scroll: bool = True" in wrap
    assert "area.setWidgetResizable(True)" in wrap
    assert "Qt.ScrollBarPolicy.ScrollBarAlwaysOff" in wrap
    assert "Qt.ScrollBarPolicy.ScrollBarAsNeeded" in wrap
    assert "Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop" in wrap
    assert "QSizePolicy.Policy.Expanding" in wrap
    assert "QSizePolicy.Policy.Preferred" in wrap

    libraries = settings.split("libraries = self._add_settings_group", 1)[1].split(
        "appearance = self._add_settings_group", 1
    )[0]
    assert 'tr("settings.navigation.media", "Media")' in libraries
    assert "self._media_library_page()" in libraries

    section_change = settings.split("def _settings_section_changed", 1)[1].split(
        "def select_section", 1
    )[0]
    assert "preserve_geometry = self.isVisible()" in section_change
    assert "current_width = self.width()" in section_change
    assert "current_height = self.height()" in section_change
    assert "self.resize(current_width, current_height)" in section_change
    assert "QTimer.singleShot(" in section_change


def test_internal_browser_content_transition_regression(project_root: Path) -> None:
    main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    state_source = (project_root / "chi_rho_studio" / "state.py").read_text(encoding="utf-8")
    renderer = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    output_shell = (project_root / "templates" / "standard_renderer" / "output_shell.html").read_text(encoding="utf-8")
    server_source = (project_root / "chi_rho_studio" / "server.py").read_text(encoding="utf-8")

    crs_source = (project_root / "chi_rho_studio" / "crs_transitions.py").read_text(encoding="utf-8")
    controls_source = (project_root / "chi_rho_studio" / "operator_controls.py").read_text(encoding="utf-8")

    assert 'CRS_TRANSITION_OPTIONS: tuple[tuple[str, str, bool], ...]' in crs_source
    for label in (
        "Cut", "Fade", "Swipe Left", "Swipe Right", "Swipe Up", "Swipe Down",
        "Slide Left", "Slide Right", "Slide Up", "Slide Down",
    ):
        assert f'"{label}"' in crs_source
    assert 'def crs_transition_kind_or_cut(value: Any)' in crs_source
    assert 'def merge_crs_and_obs_transitions(obs_transitions: Any)' not in crs_source
    assert crs_transition_kind_or_cut("Swipe Left") == "swipe_left"
    assert crs_transition_kind_or_cut("slide-down") == "slide_down"
    assert crs_transition_kind_or_cut("My OBS Stinger") == "cut"
    assert split_crs_transition("Swipe Right") == ("swipe", "right")
    assert split_crs_transition("slide-down") == ("slide", "down")
    assert split_crs_transition("My OBS Stinger") == ("", "")
    assert compose_crs_transition("slide", "up") == "slide_up"
    assert crs_transition_display_name(compose_crs_transition("swipe", "left")) == "Swipe Left"
    assert 'INTERNAL_TRANSITION_MEDIA_KINDS = {"video", "image", "html"}' in main_source
    assert 'def _crs_transition_profile_for_current_context' in main_source
    assert 'obs_transition_override_enabled' not in main_source
    assert 'obs_transition_override_name' not in main_source
    assert 'style.get("obs_transition")' in main_source
    assert 'self.obs_transparent_transition' in main_source
    assert 'include_crs_styles=True' in main_source
    # CRS Scene Exit Transition is intentionally limited to CRS-native families.
    assert 'display_name = f"OBS · {name}"' not in main_source
    # OBS Scene Button / Quick Action fields still use the transitions reported by OBS.
    assert 'field = ObsTransitionField(\n            self._obs_known_transitions, selected, duration, self.translator\n        )' in main_source
    assert '"Scene Exit Transition"' in main_source
    assert '"Direction"' in main_source
    assert 'CRS_TRANSITION_FAMILY_OPTIONS' in main_source
    assert 'bottom_transition_override_direction' not in controls_source
    assert 'merge_crs_and_obs_transitions(transitions)' not in controls_source
    assert 'self.queue_transition_group = QGroupBox' not in main_source
    assert '"queue.outgoing_transition", "Outgoing Transition"' not in main_source
    assert 'item["outgoing_transition"] = transition' not in main_source
    assert 'output_transition=outgoing_transition' in main_source
    assert 'output_transition_duration=outgoing_transition_duration' in main_source
    assert 'def _obs_current_scene_is_chi_rho_content' in main_source
    assert 'self._obs_scene_for_content_type("media")' in main_source
    assert 'Ordinary OBS -> Chi Rho' in main_source
    assert 'self._show_item_now(' in main_source
    assert 'item_snapshot,' in main_source
    assert 'transition_name=quick_exit_transition if quick_obs_exit else None' in main_source
    assert 'def _obs_transition_profile_for_current_context' in main_source
    scene_profile = main_source.split('def _obs_transition_profile_for_scene', 1)[1].split('def _obs_transition_profile_for_current_context', 1)[0]
    assert 'for slot in self.obs_scene_slots' not in scene_profile
    assert 'for slot in self.quick_output_slots' not in scene_profile
    assert 'current_scene == mapped_scene' in main_source
    assert "DEFAULT_OBS_TRANSITION, DEFAULT_OBS_TRANSITION_DURATION" in main_source
    assert '"output_transition_revision": 0' in state_source
    assert 'transition_kind not in {"none", "cut"}' in state_source
    assert 'def set_temporary_scene(' in state_source
    assert 'Quick Actions use Idle and Transparent Blank as temporary utility states.' in state_source
    assert 'const embeddedOutput = role === "output" && params.get("embedded") === "1";' in renderer
    assert 'message.type === "chi-rho-render-state"' in renderer
    assert 'parent.postMessage({type: "chi-rho-render-complete", requestId}' in renderer
    assert 'if (embeddedOutput && !embeddedRendererActive) return;' in renderer
    assert 'Path("output_shell.html") if role == "output" else Path("index.html")' in server_source
    assert 'path in ("/", "/renderer", "/renderer/")' in server_source
    assert 'id="layerA"' in output_shell and 'id="layerB"' in output_shell
    assert 'id="outputCanvas"' in output_shell
    assert 'width: 1920px;' in output_shell and 'height: 1080px;' in output_shell
    assert 'function fitOutputCanvas()' in output_shell
    assert 'outputCanvas.style.transform = `translate(-50%, -50%) scale(${scale})`;' in output_shell
    assert 'const transitionRunners = {' in output_shell
    assert 'fade(nextIndex, duration, serial)' in output_shell
    assert 'swipe_left(nextIndex, duration, serial)' in output_shell
    assert 'swipe_right(nextIndex, duration, serial)' in output_shell
    assert 'swipe_up(nextIndex, duration, serial)' in output_shell
    assert 'swipe_down(nextIndex, duration, serial)' in output_shell
    assert 'runSwipe(nextIndex, duration, serial, outgoingTransform)' in output_shell
    assert 'runSlide(nextIndex, duration, serial, outgoingTransform, incomingStartTransform)' in output_shell
    assert 'slide_left(nextIndex, duration, serial)' in output_shell
    assert 'slide_right(nextIndex, duration, serial)' in output_shell
    assert 'slide_up(nextIndex, duration, serial)' in output_shell
    assert 'slide_down(nextIndex, duration, serial)' in output_shell
    assert 'runSwipe(nextIndex, duration, serial, "translate3d(-100%, 0, 0)")' in output_shell
    assert 'runSwipe(nextIndex, duration, serial, "translate3d(100%, 0, 0)")' in output_shell
    assert 'runSwipe(nextIndex, duration, serial, "translate3d(0, -100%, 0)")' in output_shell
    assert 'runSwipe(nextIndex, duration, serial, "translate3d(0, 100%, 0)")' in output_shell
    assert 'function scheduleTransportHandoff(previous, nextIndex, duration, serial)' in output_shell
    assert 'let transportHandoffTimer = null;' in output_shell
    assert 'setRendererActive(nextIndex, false);' in output_shell
    assert 'setRendererActive(previous, false);' in output_shell
    assert 'setRendererActive(nextIndex, true);' in output_shell
    assert 'Math.round(duration / 2)' in output_shell
    assert 'chi-rho-render-state' in output_shell
    assert 'chi-rho-update-state' in output_shell
    assert 'output_transition_revision' in output_shell
    assert 'output_transition_output_enabled' in output_shell
    assert 'let prepareInProgress = false;' in output_shell
    assert 'let transitionInProgress = false;' in output_shell
    assert 'let pendingTakeState = null;' in output_shell
    assert 'function queueLatestTake(state)' in output_shell
    assert 'function runPendingTake()' in output_shell
    assert 'if (prepareInProgress || transitionInProgress)' in output_shell
    assert 'if (pendingTakeState)' in output_shell
    assert 'transitionInProgress = true;' in output_shell
    assert 'transitionInProgress = false;' in output_shell
    assert 'let lastActiveVerseIndex = -1;' in output_shell
    assert 'const continuousSingleSectionStep = state.scroll_mode === "continuous"' in output_shell
    assert 'function resolvedTextCardGeometry(state, presentation = false)' in output_shell
    assert 'function continuousUsesContext(state)' in output_shell
    assert 'Math.floor(presentation.width * 0.90)' in output_shell
    assert 'Math.floor(presentation.height * 0.90)' in output_shell
    assert '&& !continuousUsesContext(state)' in output_shell
    assert 'if (continuousSingleSectionStep)' in output_shell
    assert 'beginTake(state);' in output_shell

    state = OutputState()
    first_revision = state.snapshot()["output_transition_revision"]
    state.show(
        make_passage(),
        output_transition="fade",
        output_transition_duration=1500,
    )
    snapshot = state.snapshot()
    assert snapshot["output_transition_revision"] == first_revision + 1
    assert snapshot["output_transition_kind"] == "fade"
    assert snapshot["output_transition_duration"] == 1500

    state.show(
        make_passage(),
        output_transition="slide_left",
        output_transition_duration=10_000,
    )
    long_snapshot = state.snapshot()
    assert long_snapshot["output_transition_kind"] == "slide_left"
    assert long_snapshot["output_transition_duration"] == 10_000

    cut_revision = long_snapshot["output_transition_revision"]
    state.show(
        make_passage(),
        output_transition="cut",
        output_transition_duration=900,
    )
    snapshot = state.snapshot()
    assert snapshot["output_transition_revision"] == cut_revision
    assert snapshot["output_transition_kind"] == "none"
    assert snapshot["output_transition_duration"] == 0

    # The OutputState transport is intentionally style-agnostic.  Adding a new
    # browser runner later should not require another state/schema change.
    state.show(
        make_passage(),
        output_transition="swipe-left",
        output_transition_duration=700,
    )
    snapshot = state.snapshot()
    assert snapshot["output_transition_revision"] == first_revision + 3
    assert snapshot["output_transition_kind"] == "swipe-left"
    assert snapshot["output_transition_duration"] == 700

    state.show(make_passage())
    snapshot = state.snapshot()
    assert snapshot["output_transition_revision"] == first_revision + 3
    assert snapshot["output_transition_kind"] == "none"
    assert snapshot["output_transition_duration"] == 0

    # Quick Action Presentation states are temporary CRS scenes. They use the
    # same transition revision protocol without replacing the underlying queue
    # content, so toggling back can resume the prior Bible/Hymn/Video state.
    temporary_revision = snapshot["output_transition_revision"]
    state.set_temporary_scene(
        transparent_blank=True,
        output_transition="slide_right",
        output_transition_duration=425,
    )
    temporary = state.snapshot()
    assert temporary["transparent_blank"] is True
    assert temporary["idle"] is False
    assert temporary["output_transition_revision"] == temporary_revision + 1
    assert temporary["output_transition_kind"] == "slide_right"
    assert temporary["output_transition_duration"] == 425
    assert temporary["output_transition_output_enabled"] is True

    state.set_temporary_scene(
        idle=True,
        transparent_blank=False,
        output_transition="swipe_left",
        output_transition_duration=350,
        output_transition_output_enabled=False,
    )
    local_only = state.snapshot()
    assert local_only["output_transition_kind"] == "swipe_left"
    assert local_only["output_transition_output_enabled"] is False

    state.set_temporary_scene(
        idle=False,
        transparent_blank=True,
        idle_title="Quick Idle",
        output_transition="fade",
        output_transition_duration=300,
    )
    temporary = state.snapshot()
    assert temporary["idle"] is False
    assert temporary["transparent_blank"] is True
    assert temporary["idle_title"] == "Quick Idle"
    assert temporary["output_transition_kind"] == "fade"

    state.set_temporary_scene(
        idle=False,
        transparent_blank=False,
        output_transition="cut",
        output_transition_duration=999,
    )
    temporary = state.snapshot()
    assert temporary["idle"] is False
    assert temporary["transparent_blank"] is False
    assert temporary["output_transition_kind"] == "none"
    assert temporary["output_transition_duration"] == 0



def test_opening_passage_resume_last_verse_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "Resume at Last Verse" in source
    assert "opening_passage_resume_last_verse" in source
    assert "_runtime_opening_passage_last_active_verse_index" in source
    assert "_remember_opening_passage_live_position" in source
    assert "_quick_recall_target_queue_index" in source
    # Home remains its own planned-start path; resume must not replace it.
    assert "self.state.return_to_navigation_home()" in source
    assert 'target_item["initial_active_verse_index"] = max(0, int(remembered))' in source
    from chi_rho_studio.service_plans import queue_digest
    base = [{"type": "bible", "reference": "1 Timothy 1:5-10", "opening_passage": True}]
    runtime = [dict(base[0], _runtime_opening_passage_last_active_verse_index=7)]
    assert queue_digest(base) == queue_digest(runtime)



def test_localization_schema_coverage(project_root: Path) -> None:
    import ast
    import string

    english = json.loads((project_root / "locales" / "en-US.json").read_text(encoding="utf-8"))

    def lookup(payload: dict, key: str):
        value = payload
        for part in key.split("."):
            if not isinstance(value, dict) or part not in value:
                return None
            value = value[part]
        return value

    referenced: set[str] = set()
    for path in (project_root / "chi_rho_studio").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            function = node.func
            name = (
                function.attr if isinstance(function, ast.Attribute)
                else function.id if isinstance(function, ast.Name)
                else ""
            )
            if name != "tr":
                continue
            key_node = node.args[0]
            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                key = key_node.value
                # LanguageManager.self.tr adds this namespace before delegating
                # to the application translator. Validate the effective key.
                if (
                    path.name == "language_manager.py"
                    and isinstance(function, ast.Attribute)
                    and isinstance(function.value, ast.Name)
                    and function.value.id == "self"
                ):
                    key = "settings.languages.manager." + key
                referenced.add(key)

    # Header and filter labels use variable keys in the language manager.
    referenced.update(
        "settings.languages.manager." + key for key in (
            "current", "language", "native", "code", "installed_version",
            "available_version", "status", "review", "installed", "available", "update",
        )
    )
    referenced.update(f"settings.shortcuts.function_button_{index}" for index in range(1, 13))
    referenced.update(
        {
            "obs.stream_live",
            "main.obs_label",
            *(f"settings.obs.icons.{icon}" for icon in (
                "transparent", "idle", "scripture", "scene", "camera",
                "announcements", "person", "baptism", "choir", "piano",
                "standby", "ending",
            )),
            *(f"transitions.family_{family}" for family in ("cut", "fade", "swipe", "slide")),
            *(f"transitions.direction_{direction}" for direction in ("left", "right", "up", "down")),
        }
    )
    missing = sorted(key for key in referenced if lookup(english, key) is None)
    assert not missing, f"Translation keys missing from en-US.json: {missing}"

    supplement_path = project_root / "locales" / "supplements" / "de-DE.json"
    supplement = json.loads(supplement_path.read_text(encoding="utf-8"))
    formatter = string.Formatter()

    def placeholders(text: object) -> set[str]:
        result: set[str] = set()
        for _literal, field, _spec, _conversion in formatter.parse(str(text)):
            if field:
                result.add(field.split(".", 1)[0].split("[", 1)[0])
        return result

    def walk(prefix: str, value):
        if isinstance(value, dict):
            for key, child in value.items():
                yield from walk(f"{prefix}.{key}" if prefix else key, child)
        else:
            yield prefix, value

    for key, translated in walk("", supplement):
        canonical = lookup(english, key)
        assert canonical is not None, f"German supplement key is not canonical: {key}"
        assert placeholders(translated) == placeholders(canonical), (
            key, placeholders(translated), placeholders(canonical)
        )

    # The temporary Russian/Cyrillic audit pack intentionally mirrors the
    # complete canonical schema so the live UI can be stress-tested without
    # confusing deliberate English fallback with an untranslated control.
    russian_path = project_root / "locales" / "ru-RU.json"
    russian = json.loads(russian_path.read_text(encoding="utf-8"))
    # Pack version and native review are optional release metadata.
    def translation_items(payload):
        metadata = {
            key: value for key, value in payload["meta"].items()
            if key not in {"version", "native_review"}
        }
        return dict(walk("", dict(payload, meta=metadata)))

    english_items = translation_items(english)
    russian_items = translation_items(russian)
    assert set(russian_items) == set(english_items)
    for key, translated in russian_items.items():
        assert placeholders(translated) == placeholders(english_items[key]), (
            key, placeholders(translated), placeholders(english_items[key])
        )
    assert any("А" <= char <= "я" or char in "Ёё" for value in russian_items.values() for char in str(value))


def test_custom_html_memory_recycler_regression(project_root: Path) -> None:
    main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    cef_source = (project_root / "chi_rho_studio" / "cef_custom_html.py").read_text(encoding="utf-8")
    renderer_source = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
    helper_source = (project_root / "cef_custom_html_runtime" / "src" / "crs_cef_osr_helper.cpp").read_text(encoding="utf-8")

    # QtWebEngine is retired. Live Preview/Presentation standard scenes are
    # role-specific CEF OSR sessions, imported HTML is executed once in a shared
    # CEF session, and queue-preload bookkeeping is browser-independent.
    assert "QtWebEngine" not in main_source
    assert "QWebEngine" not in main_source
    assert "LocalHtmlPreloadTracker" in main_source
    assert "CefCustomHtmlManager" in main_source
    # Ignore harmless formatting/line-wrap changes in the create_host call.
    assert 'self.cef_custom_html.create_host("preview"' in "".join(main_source.split())
    # Presentation now owns its audience host in the separate child process.
    import ast
    presentation_source = (project_root / "chi_rho_studio" / "presentation_process.py").read_text(encoding="utf-8")
    controller_source = (project_root / "chi_rho_studio" / "presentation_controller.py").read_text(encoding="utf-8")
    assert any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "PresentationController"
        for node in ast.walk(ast.parse(main_source))
    )
    assert any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "CefCompositeSceneHost"
        and any(keyword.arg == "role" and isinstance(keyword.value, ast.Constant)
                and keyword.value.value == "presentation" for keyword in node.keywords)
        for node in ast.walk(ast.parse(presentation_source))
    )
    assert any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "QProcess"
        for node in ast.walk(ast.parse(controller_source))
    )
    assert '"chi_rho_studio.presentation_process"' in controller_source
    assert "RasterVideoBackdropController" in main_source
    assert "class CefCustomHtmlSession" in cef_source
    assert "class CefCompositeSceneHost" in cef_source
    assert "preview_scene_session" in cef_source
    assert "presentation-scene-" in cef_source
    assert "media_target_geometry" in cef_source
    assert "def _scene_frame_rect" in cef_source
    assert "return _fit_rect(width, height, 16.0 / 9.0)" in cef_source
    assert "Fit the fixed 1280x720 CEF raster without distorting it" in cef_source
    assert "frame-{self._generation:04d}.bin" in cef_source
    assert "--width={self.width}" in cef_source
    assert "--height={self.height}" in cef_source
    assert "--root-cache-path={self.cache_root}" in cef_source
    assert "self._last_image = image.copy()" in cef_source
    assert "def set_audio_muted" in cef_source
    assert 'const externalLocalHtml = role === "preview" || role === "presentation";' in renderer_source
    assert 'const externalOutputHtml = role === "output";' in renderer_source
    assert "if (externalLocalHtml) return;" in renderer_source
    assert "actual foreign document is executed once in the shared CEF session" in renderer_source
    # OBS keeps its established hidden HTML/audio compatibility document, but
    # visual Custom HTML pixels come from the same canonical app-owned CEF
    # framebuffer used by Preview/Presentation.
    assert 'id="mediaHtmlMirror"' in renderer_source
    assert "/api/custom-html-frame" in renderer_source
    assert "startOutputHtmlMirror(requestedHtml)" in renderer_source
    assert 'mediaHtml.src = `${requestedHtml}?r=${state.content_revision}`;' in renderer_source
    server_source = (project_root / "chi_rho_studio" / "server.py").read_text(encoding="utf-8")
    output_shell_source = (project_root / "templates" / "standard_renderer" / "output_shell.html").read_text(encoding="utf-8")
    assert 'if path == "/api/custom-html-frame":' in server_source
    assert "def set_custom_html_mirror(" in server_source
    assert 'application/x-chirho-bgra' in server_source
    assert 'X-CRS-Stride' in server_source
    assert 'format=bgra' in renderer_source
    assert 'getContext("webgl2"' in renderer_source
    assert 'chirho-html-frame' in renderer_source
    assert 'chi-rho-set-html-mirror-active' in output_shell_source
    # Encoded-image fallback remains for hosts where WebGL2 is unavailable.
    assert 'image.save(buffer, "WEBP", 90)' in server_source
    assert "output_server=self.server" in main_source
    # Modern Linux CEF security/lifecycle requirements remain intact.
    assert "NO_STACK_PROTECTOR" in helper_source
    assert "settings.root_cache_path" in helper_source
    assert "SetAudioMuted" in helper_source
    assert "#if !defined(CEF_USE_SANDBOX)" in helper_source


def test_catalog_application_language_migration_regression(project_root: Path) -> None:
    source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "bible_catalog_known_application_languages" in source
    assert "current_application_languages - known_application_languages" in source
    assert "known_application_languages - current_application_languages" in source
    assert "self._selected_catalog_language_codes() | set(self._catalog_languages)" in source


def test_catalog_rights_status_normalization() -> None:
    regional_note = "Public domain in the United States"
    for status, note, normalized, eligible in (
        ("reviewed_redistributable", "Public domain", "public_domain", True),
        ("unknown", regional_note, "unknown", False),
        ("reviewed_redistributable", regional_note, "public_domain_with_regional_note", True),
        ("reviewed_redistributable", "Not public domain", "unknown", False),
        ("reviewed_redistributable", "Creative Commons BY-SA 4.0", "reviewed_redistributable", False),
    ):
        entry = {
            "rights_status": status, "license": note, "downloadable": True,
            "download_url": "https://example.invalid/bible.zip",
        }
        assert normalized_catalog_rights_status(status, note) == normalized, (status, note)
        assert catalog_entry_auto_download_allowed(entry) is eligible, (status, note)


def main() -> None:
    project_root = PROJECT_ROOT
    with tempfile.TemporaryDirectory(prefix="chi-rho-studio-test-") as directory:
        temp_root = Path(directory)
        test_biblical_source_texts_ui_refinement()
        test_localization_schema_coverage(PROJECT_ROOT)
        test_catalog_application_language_migration_regression(PROJECT_ROOT)
        test_custom_html_memory_recycler_regression(PROJECT_ROOT)
        test_cleanup_pass_regression(PROJECT_ROOT)
        test_version_consistency(PROJECT_ROOT)
        test_bible_catalog_multilingual_search_normalization()
        test_bible_catalog_clean_start_has_no_bundled_availability()
        test_bible_catalog_timestamp_metadata()
        test_catalog_rights_status_normalization()
        test_translation_owned_book_names_and_extended_canon()
        test_saved_passage_display_cache_refresh()
        test_parallel_missing_book_falls_back_to_primary()
        test_parallel_footer_uses_both_translation_references(PROJECT_ROOT)
        test_main_window_status_cache_initialization_regression(PROJECT_ROOT)
        test_service_plan_ui_regression(PROJECT_ROOT)
        test_manual_bible_rights_warning_regression(PROJECT_ROOT)
        test_hymn_library_double_click_add_next(PROJECT_ROOT)
        test_hymn_order_reload_and_queue_persistence(PROJECT_ROOT)
        test_media_library_double_click_add_next(PROJECT_ROOT)
        test_selection_tabs_scroll_on_short_windows(PROJECT_ROOT)
        test_audio_monitoring_localization_terminology(PROJECT_ROOT)
        test_kde_native_dialog_warning_suppression(PROJECT_ROOT)
        test_qtwebengine_retired_regression(PROJECT_ROOT)
        test_settings_color_field_regression(PROJECT_ROOT)
        test_settings_internal_scrolling_and_stable_geometry_regression(PROJECT_ROOT)
        test_language_restart_regression(PROJECT_ROOT)
        test_presentation_geometry_regression(PROJECT_ROOT)
        test_continuous_scroll_and_presentation_background_regression(PROJECT_ROOT)
        test_unified_output_navigation_regression(PROJECT_ROOT)
        test_modular_scene_style_regression(PROJECT_ROOT)
        test_native_qt_multimedia_video_output_regression(PROJECT_ROOT)
        test_quick_presentation_volume_and_header_settings_regression(PROJECT_ROOT)
        test_settings_pending_output_and_bottom_actions_regression(PROJECT_ROOT)
        test_obs_transition_normalization()
        test_internal_browser_content_transition_regression(PROJECT_ROOT)
        test_obs_operator_controls_regression(PROJECT_ROOT)
        test_custom_quick_output_buttons_regression(PROJECT_ROOT)
        test_passage_boundary_navigation_regression(PROJECT_ROOT)
        test_opening_passage_resume_last_verse_regression(PROJECT_ROOT)
        test_focus_aware_list_navigation_regression(PROJECT_ROOT)
        test_stable_completion_notice_geometry(PROJECT_ROOT)
        test_shared_queue_actions_and_hymn_order_layout(PROJECT_ROOT)
        test_queue_editing_and_bible_passage_layout(PROJECT_ROOT)
        test_bible_display_modes_and_apply_all_regression(PROJECT_ROOT)
        test_hymn_ui_and_renderer_regression(PROJECT_ROOT)
        test_hymn_title_page_and_footer_regression(PROJECT_ROOT)
        test_media_ui_and_renderer_regression(PROJECT_ROOT)
        test_background_card_library_settings_regression(PROJECT_ROOT)
        test_file_dialog_folder_memory_and_media_disconnect_regression(PROJECT_ROOT)
        test_content_specific_scene_styles()
        test_theme_foundation_and_legacy_migration()
        test_usfm_inline_marker_cleanup(temp_root)
        test_bible_package_metadata_detection(PROJECT_ROOT, temp_root)
        test_bible_duplicate_detection_and_safe_replacement(PROJECT_ROOT, temp_root)
        test_database(temp_root)
        test_importers_and_parallel(temp_root)
        test_hymn_database(temp_root)
        test_media_library(temp_root)
        test_catalog_and_i18n(project_root, temp_root)
        test_remote_bible_catalog(project_root, temp_root)
        test_workspace_manager(project_root, temp_root)
        test_workspace_ui_regression(project_root)
        test_reference_parser()
        test_bible_reference_import_parser(temp_root)
        test_bible_reference_import_resolution(temp_root)
        test_bible_reference_import_ui_regression(project_root)
        test_state()
        test_template_manager(project_root, temp_root)
        test_service_plans(temp_root)
        test_server(project_root, temp_root)
    normalized = normalize_theme({"name": "Bad", "accent": "not-a-color"})
    assert normalized["accent"].startswith("#")
    print(f"Chi Rho Studio {__version__} smoke tests passed.")


if __name__ == "__main__":
    main()
