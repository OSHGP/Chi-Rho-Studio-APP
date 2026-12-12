from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QTableWidget

from chi_rho_studio import main_window
from chi_rho_studio.html_scene_manifest import CRS_SCENE_SCHEMA, CRS_SCENE_VERSION
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.named_bakes import named_entries


SOURCE = Path(
    "chi_rho_studio/main_window.py"
).read_text(encoding="utf-8")


def class_body(name: str, next_name: str) -> str:
    start = SOURCE.find(f"class {name}(")
    assert start >= 0, f"Missing class: {name}"

    end = SOURCE.find(
        f"\nclass {next_name}(",
        start,
    )
    assert end >= 0, f"Missing following class: {next_name}"

    return SOURCE[start:end]


def method_body(name: str, *, within: str) -> str:
    marker = f"    def {name}("
    start = within.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = within.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(within)

    return within[start:end]


details = class_body(
    "MediaDetailsDialog",
    "ScenePackageDetailsDialog",
)

assert "scene_bake_status_provider:" in details
assert "scene_bake_callback:" in details
assert "self.bake_status_label" not in details
assert "self.bake_status_value" not in details
assert "self.bake_scene_button" in details

refresh = method_body(
    "_refresh_scene_bake_state",
    within=details,
)

assert "crs_scene_manifest" in refresh
assert "HTML_SCENE_BAKE_STATUS_UNBAKED" in refresh
assert "HTML_SCENE_BAKE_STATUS_CURRENT" in refresh
assert "HTML_SCENE_BAKE_STATUS_STALE" in refresh

for key in (
    "media.bake_not_baked",
    "media.bake_ready",
    "media.bake_needs_rebake",
    "media.bake_scene",
    "media.baked_scene",
    "media.rebake_scene",
):
    assert key in refresh

assert "amber_style" in refresh
assert "ready_style" in refresh
assert "background-color: #d9a441" in refresh
assert "background-color: #3f8f5f" in refresh
assert "self.bake_scene_button.setToolTip(" in refresh

assert "current_controls" in refresh
assert "!= self._loaded_scene_control_values" in refresh

schedule = method_body(
    "_schedule_scene_preview_update",
    within=details,
)
assert "self._refresh_scene_bake_state(" in schedule
assert "refresh_status=False" in schedule
assert "bake_html_scene_media(" not in schedule
assert "_scene_bake_status_provider(" not in schedule

refresh = method_body(
    "_refresh_scene_bake_state",
    within=details,
)
assert "refresh_status: bool = True" in refresh
assert "self._loaded_scene_bake_status" in refresh
assert "self._scene_bake_status_provider(" in refresh

action = method_body(
    "_bake_scene",
    within=details,
)
assert "self._scene_bake_callback(" in action
assert '"scene_control_values":' in action
assert "self._scene_control_values()" in action

# Bake does not implicitly save the edited Media title.
assert "self.values()" not in action
assert "self._validate()" not in action

navigate_details = method_body(
    "_navigate",
    within=details,
)
assert "self.values()" in navigate_details
assert "bake_html_scene_media(" not in navigate_details

settings_start = SOURCE.find(
    "class SettingsDialog("
)
assert settings_start >= 0

settings_end = SOURCE.find(
    "\nclass ",
    settings_start + 1,
)
assert settings_end > settings_start

settings = SOURCE[
    settings_start:settings_end
]

assert (
    "self._html_scene_bake_user_assets_dir = Path("
    in settings
)
assert "self.workspace.paths.media" in settings
assert "self._media_stack_index = -1" in settings
assert (
    "self._media_stack_index = self._add_settings_section("
    in settings
)

# CRS HTML Bake uses the current Settings draft rather than values
# frozen when the outer Settings dialog opened.
assert "_html_scene_bake_church_identity" not in settings
assert "_html_scene_bake_announcement_theme" not in settings

draft_theme = method_body(
    "_draft_announcement_theme_for_html_scene",
    within=settings,
)
assert "self._theme_assignments" in draft_theme
assert '"announcement"' in draft_theme
assert "self._active_theme" in draft_theme
assert "self._theme_from_editor(" in draft_theme
assert "normalize_theme(current)" in draft_theme

section_changed = method_body(
    "_settings_section_changed",
    within=settings,
)
assert "if index == self._media_stack_index:" in section_changed
assert "self._refresh_settings_media_results()" in section_changed
assert (
    section_changed.find("self._commit_settings_draft()")
    < section_changed.find("if index == self._media_stack_index:")
)
assert (
    section_changed.find("self.settings_stack.setCurrentIndex(index)")
    < section_changed.find("if index == self._media_stack_index:")
)

show_details = method_body(
    "_settings_show_media_details",
    within=settings,
)

shared_bake_status = method_body(
    "_settings_html_scene_bake_status",
    within=settings,
)
assert "html_scene_bake_status(" in shared_bake_status
assert (
    "_draft_church_identity_for_html_scene_preview()"
    in shared_bake_status
)
assert (
    "_draft_theme_for_html_scene_media("
    in shared_bake_status
)

assert "def bake_status_for(" in show_details
assert "_settings_html_scene_bake_status(" in show_details
assert "def bake_current(" in show_details
media_details_start = SOURCE.find(
    "class MediaDetailsDialog("
)
assert media_details_start >= 0

media_details_end = SOURCE.find(
    "\nclass ",
    media_details_start + 1,
)
assert media_details_end > media_details_start

media_details = SOURCE[
    media_details_start:media_details_end
]

assert "self.bake_status_label" not in media_details
assert "self.bake_status_value" not in media_details
assert "background-color: #d9a441;" in media_details
assert "background-color: #3f8f5f;" in media_details
assert 'if source_key != "host":' in show_details

save_position = show_details.find(
    "if not save_current(current_id, values):"
)
bake_position = show_details.find(
    "baked = bake_html_scene_media("
)
assert save_position >= 0
assert bake_position > save_position

assert (
    show_details.count(
        "self._draft_church_identity_for_html_scene_preview()"
    )
    >= 2
)
assert (
    show_details.count(
        "self._draft_theme_for_html_scene_media("
    )
    >= 2
)
assert "_html_scene_bake_church_identity" not in show_details
assert "_html_scene_bake_announcement_theme" not in show_details
assert (
    "self._html_scene_bake_user_assets_dir"
    in show_details
)

media_results = method_body(
    "_refresh_settings_media_results",
    within=settings,
)

assert "CheckableTableWidget(0, 7)" in settings
assert '"media.bake_status", "Bake"' in settings
assert "BakeStatusRequest.capture(" in media_results
assert "self._settings_bake_worker.submit(bake_requests)" in media_results
assert "_settings_html_scene_bake_status(" not in media_results
assert "editable_source_for(" in media_results
assert "logical_media" in media_results
assert 'logical_media.get("kind") == "html"' in media_results
assert '"crs_scene_manifest"' in media_results
assert "table.setItem(row, 5, bake_item)" in media_results
assert "table.setItem(row, 6, status_item)" in media_results

bake_status_cell = method_body("_set_settings_media_bake_status", within=settings)
for marker in (
    "HTML_SCENE_BAKE_STATUS_UNBAKED",
    "HTML_SCENE_BAKE_STATUS_CURRENT",
    "HTML_SCENE_BAKE_STATUS_STALE",
    '"media.bake_not_baked"',
    '"media.baked_scene"',
    '"media.bake_needs_rebake"',
    'QColor("#d9a441")',
    'QColor("#4FAE6A")',
):
    assert marker in bake_status_cell

bake_result = method_body("_apply_settings_bake_results", within=settings)
assert "generation != self._settings_bake_generation" in bake_result
assert 'item.data(source_role) != "host"' in bake_result

church_identity_page = method_body(
    "_church_identity_page",
    within=settings,
)
assert '"settings.church_identity.rebake_note"' in church_identity_page
assert "self._rebake_notice_widget(" in church_identity_page
rebake_notice = method_body("_rebake_notice_widget", within=settings)
assert "border: 1px solid #c88400" in rebake_notice
assert "font-weight: 700" in rebake_notice

assert "self._refresh_settings_media_results(" in show_details
assert "self._refresh_settings_media_dependents()" in show_details

assert 'if source_key == "host"' in show_details

save_start = show_details.find(
    "def save_current("
)
bake_status_start = show_details.find(
    "def bake_status_for("
)
assert save_start >= 0
assert bake_status_start > save_start

save_current = show_details[
    save_start:bake_status_start
]
assert "bake_html_scene_media(" not in save_current

navigate_start = show_details.find(
    "def navigate("
)
dialog_start = show_details.find(
    "dialog = MediaDetailsDialog("
)
assert navigate_start >= 0
assert dialog_start > navigate_start

navigate = show_details[
    navigate_start:dialog_start
]
assert "bake_html_scene_media(" not in navigate

for locale_path in (
    Path("locales/en-US.json"),
    Path("locales/ru-RU.json"),
):
    data = json.loads(
        locale_path.read_text(encoding="utf-8")
    )

    media = data["media"]
    status = data["status"]
    church_identity = data["settings"]["church_identity"]

    for key in (
        "bake_status",
        "bake_not_baked",
        "bake_ready",
        "bake_needs_rebake",
        "bake_scene",
        "baked_scene",
        "rebake_scene",
    ):
        assert str(media[key]).strip()

    assert str(status["scene_baked"]).strip()
    assert str(church_identity["rebake_note"]).strip()


class SettingsBakeRowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def exercise_bake(self, *, named):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            assets = directory / "assets"
            assets.mkdir()
            library = MediaLibrary(directory / "media")
            photo = directory / "image.png"
            photo.write_bytes(b"unrelated row")
            other = library.import_file(photo, kind="image", title="A image")
            package = directory / "package"
            package.mkdir()
            entry = package / "index.html"
            entry.write_text("<!doctype html><html><body>Map</body></html>", encoding="utf-8")
            (package / "crs-scene.json").write_text(json.dumps({
                "schema": CRS_SCENE_SCHEMA, "version": CRS_SCENE_VERSION,
                "uses": [], "package_id": "org.example.maps", "package_version": "1.0.0",
                "controls": [{"id": "place", "type": "text", "default": "Overview"}],
            }), encoding="utf-8")
            source = library.import_html(entry, title="Bible maps")
            source_id = source["id"]
            values = {"scene_control_values": {"place": "Temple"}}
            if named:
                source = library.save_named_draft(source_id, "Landmarks", {"place": "Overview"})
                preset = named_entries(source)[0]
                values.update(named_bake_name=preset["name"], named_bake_id=preset["id"])

            table = QTableWidget(0, 7)
            translator = TranslationManager(Path("locales"))
            owner = Mock()
            settings = SimpleNamespace(
                media_library=library, guest_media_library=None, parent_window=owner,
                settings_media_table=table, settings_stack=SimpleNamespace(currentIndex=lambda: 0),
                _media_stack_index=0, _settings_bake_worker=Mock(submit=Mock(return_value=None)),
                _settings_bake_poll=Mock(), _settings_media_available_type_filter_actions=lambda: {},
                _settings_media_managed_source=lambda: "host",
                _settings_media_filter_kinds=lambda: {"image", "crs_html"},
                _settings_media_search_query=lambda: "",
                _settings_media_hover_preview_path=lambda *_args: None,
                _settings_media_library_for_source=lambda _source: library,
                _settings_media_source_role=main_window.SettingsDialog._settings_media_source_role,
                _refresh_settings_media_action_states=Mock(),
                _settings_media_source_writable=lambda source: source == "host",
                _refresh_settings_media_dependents=Mock(),
                _settings_details_preview_services=lambda: (None, None),
                _html_scene_crs_theme_options=lambda: [],
                _draft_church_identity_for_html_scene_preview=lambda: None,
                _draft_theme_for_html_scene_media=lambda _media: None,
                _draft_announcement_theme_for_html_scene=lambda: None,
                _draft_html_scene_theme_profiles=lambda: None,
                _html_scene_bake_user_assets_dir=assets, settings_media_status=Mock(),
                translator=translator,
            )
            dialog_type = main_window.SettingsDialog
            for name in (
                "_settings_media_type_key", "_settings_media_visible_ids",
                "_settings_media_item_source", "_selected_settings_media_id",
                "_selected_settings_media_source", "_refresh_settings_media_results",
                "_checked_settings_media_ids", "_set_settings_media_bake_status",
            ):
                setattr(settings, name, getattr(dialog_type, name).__get__(settings))

            settings._refresh_settings_media_results(
                source_id, checked_ids={source_id, other["id"]}, preferred_source="host"
            )
            self.assertEqual(settings._settings_media_visible_ids("host"), [other["id"], source_id])
            self.assertEqual(settings._selected_settings_media_id(), source_id)
            self.assertCountEqual(settings._checked_settings_media_ids(), [source_id, other["id"]])

            def open_details(**options):
                def click_bake():
                    owner._html_scene_bake_published.assert_not_called()
                    self.assertFalse(library.get(source_id).get("crs_scene_baked_media_id"))
                    updated = options["scene_bake_callback"](options["media"], values)
                    self.assertEqual(updated["id"], source_id)
                    return QDialog.DialogCode.Rejected

                return Mock(exec=click_bake)

            try:
                with patch.object(main_window, "HtmlSceneContrastPreview"), patch.object(
                    main_window, "MediaDetailsDialog", side_effect=open_details
                ):
                    dialog_type._settings_show_media_details(settings, source_id, "host")

                owner._html_scene_bake_published.assert_called_once()
                artifact_id = owner._html_scene_bake_published.call_args.args[0]
                self.assertNotEqual(artifact_id, source_id)
                owner._remove_media_html_thumbnail.assert_called_once_with("host", artifact_id)
                artifact = library.get(artifact_id)
                self.assertEqual(artifact["crs_scene_bake"]["controls"], {"place": "Temple"})
                self.assertTrue(library.source_path(artifact).is_file())

                row_id = source_id if named else artifact_id
                self.assertCountEqual(settings._settings_media_visible_ids("host"), [other["id"], row_id])
                with self.subTest(state="selection"):
                    self.assertEqual(settings._selected_settings_media_id(), row_id)
                with self.subTest(state="checkmarks"):
                    self.assertCountEqual(settings._checked_settings_media_ids(), [row_id, other["id"]])
            finally:
                table.close()

    def test_named_bake_keeps_selected_and_checked_source_row(self):
        self.exercise_bake(named=True)

    def test_legacy_bake_transfers_selection_and_checkmark_to_artifact_row(self):
        self.exercise_bake(named=False)

def test_media_library_rebake_tooltip_catalogs():
    """Keep the library Re-Bake tooltip in both current reference catalogs."""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    expected = {
        "en-US": "Source settings or package changed. Playback uses the previous Bake until you Re-Bake.",
        "ru-RU": "Настройки источника или пакет изменились. До повторной сборки воспроизводится предыдущая версия.",
    }
    for language, translation in expected.items():
        catalog = json.loads((root / "locales" / f"{language}.json").read_text(encoding="utf-8"))
        assert catalog["media"]["library_rebake_tooltip"] == translation


if __name__ == "__main__":
    test_media_library_rebake_tooltip_catalogs()
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(SettingsBakeRowTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("CRS HTML scene Bake UI contract tests passed.")
