from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QListWidget, QWidget

from chi_rho_studio import main_window
from chi_rho_studio.function_button_media import recall_media_reference, resolve_recall_media
from chi_rho_studio.html_scene_manifest import CRS_SCENE_SCHEMA, CRS_SCENE_VERSION
from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.html_security import html_security_review_status
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.named_bake_widgets import NamedBakeFrontPanel


ROOT = Path(__file__).resolve().parents[1]


def import_html(library, parent, media_id, text, manifest=None):
    folder = parent / f"{library.root.name}-{media_id}"
    folder.mkdir()
    entry = folder / "index.html"
    entry.write_text(text, encoding="utf-8")
    if manifest is not None:
        (folder / "crs-scene.json").write_text(json.dumps(manifest), encoding="utf-8")
    return library.import_packaged_html(entry, preferred_id=media_id, title=media_id)


def combo_choices(combo):
    return {combo.itemData(index) for index in range(combo.count())}


def assert_settings_projection():
    # Preserve wiring to the logical Host management view and the isolated
    # Guest inventory. The records in those projections are tested below.
    source = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    settings = next(
        node for node in ast.parse(source).body
        if isinstance(node, ast.ClassDef) and node.name == "SettingsDialog"
    )
    refresh = next(
        node for node in settings.body
        if isinstance(node, ast.FunctionDef) and node.name == "_refresh_settings_media_results"
    )
    code = ast.get_source_segment(source, refresh)
    assert "self.media_library.list_settings_items()" in code
    assert "self.media_library.list_presentation_items()" not in code
    assert "self.guest_media_library.list_items()" in code


def main():
    assert_settings_projection()
    app = QApplication.instance() or QApplication([])
    translator = TranslationManager(ROOT / "locales", "en-US")
    main_window_class = main_window.MainWindow
    settings_class = main_window.SettingsDialog

    with TemporaryDirectory() as temp:
        root = Path(temp)
        host = MediaLibrary(root / "host")
        guest = MediaLibrary(root / "guest", url_prefix=".guest-session/test")
        ordinary = import_html(host, root, "shared", "<p>Host</p>")
        guest_item = import_html(guest, root, "shared", "<p>Guest</p>")
        for library in (host, guest):
            blocked = import_html(
                library, root, "blocked",
                '<img src="https://example.invalid/remote.png">',
            )
            assert html_security_review_status(blocked) == "blocked"

        manifest = {
            "schema": CRS_SCENE_SCHEMA,
            "version": CRS_SCENE_VERSION,
            "package_id": "org.example.maps",
            "package_version": "1.0.0",
            "uses": [],
            "controls": [{"id": "place", "type": "text", "default": "Overview"}],
        }
        scene = import_html(host, root, "maps", "<p>Host scene</p>", manifest)
        guest_source = import_html(guest, root, "maps", "<p>Guest scene</p>", manifest)
        assert scene["id"] == guest_source["id"]
        unbaked = import_html(
            host, root, "unbaked", "<p>Unbaked</p>",
            {**manifest, "package_id": "org.example.unbaked"},
        )
        assert [item["id"] for item in host.list_presentation_items()] == [ordinary["id"]]
        assets = root / "assets"
        assets.mkdir()
        preset = host.save_named_draft(scene["id"], "First", {"place": "A"})
        entry_id = preset["crs_named_selected_id"]
        previous = bake_html_scene_media(host, scene["id"], user_assets_dir=assets)
        first_ref = host.named_recall_reference(previous)
        assert first_ref == f"named-bake:{scene['id']}:{entry_id}"

        host.save_named_draft(scene["id"], "First", {"place": "B"})
        current = bake_html_scene_media(host, scene["id"], user_assets_dir=assets)
        host.save_named_draft(scene["id"], "Second", {"place": "C"})
        second = bake_html_scene_media(host, scene["id"], user_assets_dir=assets)
        second_ref = host.named_recall_reference(second)
        assert len({previous["id"], current["id"], second["id"]}) == 3
        assert host.named_recall_reference(current) == first_ref
        assert host.source_path(previous).is_file()
        assert host.editable_source_for(current["id"])["id"] == scene["id"]

        image_path = root / "host-image.png"
        image = QImage(2, 2, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        assert image.save(str(image_path))
        host_image = host.import_packaged_file(image_path, kind="image", preferred_id="image")
        settings_ids = {item["id"] for item in host.list_settings_items()}
        assert settings_ids == {
            ordinary["id"], scene["id"], unbaked["id"], "blocked", host_image["id"],
        }

        owner = QWidget()
        owner.i18n = translator
        panel = NamedBakeFrontPanel(owner)
        media_list = QListWidget(owner)
        appearance = QComboBox(owner)
        blank = QComboBox(owner)
        dialog = settings_class.__new__(settings_class)
        QDialog.__init__(dialog, owner)
        dialog.translator = translator
        dialog.media_library = host
        dialog.guest_media_library = guest
        dialog.parent_window = SimpleNamespace(obs_client=SimpleNamespace(ready=False))
        dialog._obs_known_scenes = []
        dialog._obs_known_transitions = []
        dialog._obs_scene_combos = []
        dialog._obs_transition_fields = []
        dialog._button_shortcut_badges = {}
        dialog._shortcut_badge_text = lambda key: key
        window = SimpleNamespace(
            media_library=host, guest_media_library=guest, media_list=media_list,
            queue=[], _selected_media_id="", _media_selected=Mock(),
            i18n=translator, named_bake_front=panel,
        )
        for method in (
            "_front_media_library_for_source", "_selected_media_record", "_selected_media_source",
        ):
            setattr(window, method, getattr(main_window_class, method).__get__(window))
        window._html_media_uses_audio_controls = main_window_class._html_media_uses_audio_controls

        def refresh_front(media_id, scope):
            with patch.object(main_window, "refresh_media_bake_indicators"):
                main_window_class._refresh_media_library(window, media_id, scope)

        def front_rows():
            rows = [
                media_list.item(index).data(Qt.ItemDataRole.UserRole)
                for index in range(media_list.count())
            ]
            return {(record["media_source"], record["media_id"]) for record in rows if "media_id" in record}

        def queue_selection():
            return main_window_class._selected_media_queue_item(window)

        page = None
        try:
            refresh_front(scene["id"], "host")
            # Editable package rows are visible on the front so an operator can
            # select a named Bake. The presentation records are artifacts.
            assert front_rows() == {
                ("host", ordinary["id"]), ("host", scene["id"]),
                ("host", host_image["id"]), ("host", unbaked["id"]),
                ("guest", guest_item["id"]), ("guest", guest_source["id"]),
            }
            assert queue_selection()["media_id"] == second["id"]
            panel.combo.setCurrentIndex(panel.combo.findData(entry_id))
            selected = queue_selection()
            assert selected["media_id"] == current["id"]
            assert selected["html_url"] == host.source_url(current)
            assert "_guest_media" not in selected

            # Existing takes keep the revision saved on the occurrence.
            queued = dict(selected, media_id=previous["id"], html_url=host.source_url(previous))
            resolved = main_window_class._resolve_queue_media(window, queued)
            assert resolved["html_url"] == host.source_url(previous)
            assert resolved["media_id"] == previous["id"]

            for source, scope in ((unbaked, "host"), (guest_source, "guest")):
                refresh_front(source["id"], scope)
                try:
                    queue_selection()
                except ValueError as error:
                    assert "Bake this preset" in str(error)
                else:
                    raise AssertionError(f"An editable {scope} row created a presentation occurrence")

            # The identical ordinary Media ID is scoped by the visible row.
            refresh_front(guest_item["id"], "guest")
            selected_guest = queue_selection()
            assert selected_guest["_guest_media"] is True
            assert selected_guest["html_url"] == guest.source_url(guest_item)
            refresh_front(ordinary["id"], "host")
            assert queue_selection()["html_url"] == host.source_url(ordinary)

            guest_ref = recall_media_reference(guest, guest_item, guest=True)
            expected = {
                "opening_passage", f"media:{ordinary['id']}", f"media:{host_image['id']}",
                f"media:{first_ref}", f"media:{second_ref}", f"media:{guest_ref}",
            }
            page = dialog._quick_output_page({})
            combo = dialog.quick_output_recall_target_combos[0]
            assert combo_choices(combo) == expected
            combo.setCurrentIndex(combo.findData(f"media:{first_ref}"))
            settings_class._refresh_function_button_media_targets(dialog)
            assert combo_choices(combo) == expected
            assert combo.currentData() == f"media:{first_ref}"

            for reference, artifact, library in (
                (first_ref, current, host), (previous["id"], current, host),
                (second_ref, second, host), (guest_ref, guest_item, guest),
                (ordinary["id"], ordinary, host),
            ):
                resolved_library, record, is_guest = resolve_recall_media(host, guest, reference)
                assert resolved_library is library
                assert record["id"] == artifact["id"]
                assert is_guest is (library is guest)
            assert resolve_recall_media(host, None, guest_ref) is None

            selection = SimpleNamespace(
                media_library=host, guest_media_library=guest, translator=translator,
                appearance_preview=SimpleNamespace(sample_media_combo=appearance),
                presentation_transparent_blank_image_combo=blank,
                _refresh_presentation_transparent_blank_controls=Mock(),
            )
            settings_class._refresh_presentation_preview_media_combo(selection)
            assert combo_choices(appearance) == {ordinary["id"], host_image["id"], current["id"], second["id"]}
            settings_class._refresh_presentation_transparent_blank_images(selection)
            assert combo_choices(blank) == {host_image["id"]}
        finally:
            if page is not None:
                page.deleteLater()
            # This fixture constructs only the Function Buttons page. Delete
            # the Qt shell without running the full Settings close lifecycle.
            owner.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()

    print("CRS HTML presentation Media projection UI contract tests passed.")


if __name__ == "__main__":
    main()
