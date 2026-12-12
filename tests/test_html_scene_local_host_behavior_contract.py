from __future__ import annotations

import copy
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QListWidget

from chi_rho_studio import main_window
from chi_rho_studio.i18n import TranslationManager

from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

MAIN_WINDOW_SOURCE = (
    PROJECT_ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def method_body(
    source: str,
    name: str,
) -> str:
    marker = f"    def {name}("
    start = source.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(source)

    return source[start:end]


def assert_front_host_adoption(library: MediaLibrary, adopted: dict) -> None:
    app = QApplication.instance() or QApplication([])
    media_list = QListWidget()
    window = SimpleNamespace(
        media_library=library, guest_media_library=None, media_list=media_list,
        queue=[], _selected_media_id="", _media_selected=Mock(),
        i18n=TranslationManager(PROJECT_ROOT / "locales", "en-US"),
    )
    main = main_window.MainWindow
    for name in (
        "_front_media_library_for_source", "_selected_media_source", "_selected_media_record",
    ):
        setattr(window, name, getattr(main, name).__get__(window))
    window._html_media_uses_audio_controls = main._html_media_uses_audio_controls

    try:
        with patch.object(main_window, "refresh_media_bake_indicators"):
            main._refresh_media_library(window, adopted["id"], "host")
        selected = media_list.currentItem()
        assert selected is not None
        assert selected.data(Qt.ItemDataRole.UserRole) == {
            "media_id": adopted["id"], "media_source": "host",
        }
        item = main._selected_media_queue_item(window)
        assert item["media_id"] == adopted["id"]
        assert item["html_url"] == library.source_url(adopted)
        assert "_guest_media" not in item
        resolved = main._resolve_queue_media(window, item)
        assert resolved["media_id"] == adopted["id"]
        assert resolved["html_url"] == library.source_url(adopted)
    finally:
        media_list.close()
        app.processEvents()


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    # --------------------------------------------------------
    # Build one foreign standalone Bake and package it.
    # --------------------------------------------------------
    foreign_library = MediaLibrary(
        root / "foreign-media"
    )

    foreign_tree = root / "foreign-baked"
    foreign_tree.mkdir()

    foreign_entry = foreign_tree / "index.html"
    foreign_entry.write_text(
        """<!doctype html>
<html>
<body>
  <h1>Foreign Church</h1>
  <p>Give Online</p>
</body>
</html>
""",
        encoding="utf-8",
    )

    bake_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256="33" * 32,
        entry_point="index.html",
        controls={
            "headline": "Give Online",
        },
        resolved_uses={
            "church.name": "Foreign Church",
            "theme.accent": "#345678",
        },
    )

    foreign_baked = (
        foreign_library.import_packaged_html(
            foreign_entry,
            metadata={
                "crs_scene_bake": bake_snapshot,
            },
            preferred_id="foreign-baked",
            title="Foreign Tithes",
        )
    )

    assert foreign_baked["kind"] == "html"
    assert (
        foreign_baked["crs_scene_bake"]
        == bake_snapshot
    )

    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_source_media_id",
        "crs_scene_baked_media_id",
    ):
        assert key not in foreign_baked

    foreign_url = foreign_library.source_url(
        foreign_baked
    )

    queue_item = {
        "type": "media",
        "reference": "Foreign Tithes",
        "translation": "",
        "direction": "ltr",
        "verses": [],
        "media_id": foreign_baked["id"],
        "media_kind": "html",
        "media_url": foreign_url,
        "html_url": foreign_url,
        "source_snapshot": copy.deepcopy(
            foreign_baked["source"]
        ),
    }

    plan_path = root / "foreign.chirho"

    saved = save_service_plan(
        plan_path,
        name="Foreign Service",
        queue=[queue_item],
        app_version="test",
        media_library=foreign_library,
    )

    assert saved["asset_count"] == 1

    # --------------------------------------------------------
    # Restore using the permanent Host MediaLibrary, exactly as Full
    # Open as Local Service does.
    # --------------------------------------------------------
    host_root = root / "host-media"
    host_library = MediaLibrary(host_root)

    loaded = load_service_plan(
        plan_path,
        media_library=host_library,
    )

    assert len(loaded["queue"]) == 1

    loaded_item = loaded["queue"][0]

    adopted_id = str(
        loaded_item["media_id"]
    )
    adopted = host_library.get(adopted_id)

    assert adopted is not None
    assert adopted["kind"] == "html"
    assert (
        adopted["crs_scene_bake"]
        == bake_snapshot
    )

    # Local adoption is Host ownership, not temporary Guest ownership.
    assert "_guest_media" not in loaded_item

    adopted_url = host_library.source_url(
        adopted
    )

    assert adopted_url.startswith(
        "/user-assets/"
    )
    assert ".guest-session" not in adopted_url

    assert (
        loaded_item["media_url"]
        == adopted_url
    )
    assert (
        loaded_item["html_url"]
        == adopted_url
    )

    # --------------------------------------------------------
    # Normal Host Settings / presentation projections.
    # --------------------------------------------------------
    settings_items = (
        host_library.list_settings_items()
    )
    presentation_items = (
        host_library.list_presentation_items()
    )

    settings_ids = {
        str(item["id"])
        for item in settings_items
    }
    presentation_ids = {
        str(item["id"])
        for item in presentation_items
    }

    # A Local-adopted Bake is directly manageable as one Host Media item.
    assert adopted_id in settings_ids

    # It is also directly usable anywhere ordinary Host Custom HTML is
    # presentation-safe.
    assert adopted_id in presentation_ids
    assert_front_host_adoption(host_library, adopted)

    # It has no hidden/editable Host CRS source requirement.
    assert not host_library.has_editable_source_pair(
        adopted_id
    )

    editable = host_library.editable_source_for(
        adopted_id
    )
    assert editable is not None
    assert editable["id"] == adopted_id

    # --------------------------------------------------------
    # Ordinary single-record Host rename semantics.
    # --------------------------------------------------------
    renamed = host_library.rename_logical_item(
        adopted_id,
        "Local Tithes",
    )

    assert renamed["id"] == adopted_id
    assert renamed["title"] == "Local Tithes"

    persisted = host_library.get(adopted_id)
    assert persisted is not None
    assert persisted["title"] == "Local Tithes"

    # Rename does not manufacture editable CRS state.
    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_source_media_id",
        "crs_scene_baked_media_id",
    ):
        assert key not in persisted

    assert (
        persisted["crs_scene_bake"]
        == bake_snapshot
    )

    renamed_settings_rows = [
        item
        for item in host_library.list_settings_items()
        if str(item["id"]) == adopted_id
    ]

    assert len(renamed_settings_rows) == 1
    assert (
        renamed_settings_rows[0]["title"]
        == "Local Tithes"
    )

    renamed_presentation_rows = [
        item
        for item
        in host_library.list_presentation_items()
        if str(item["id"]) == adopted_id
    ]

    assert len(
        renamed_presentation_rows
    ) == 1
    assert (
        renamed_presentation_rows[0]["title"]
        == "Local Tithes"
    )

    # --------------------------------------------------------
    # The adopted Media is now independent of the source .chirho.
    # Deleting that foreign package must not affect the Host copy.
    # --------------------------------------------------------
    adopted_source_path = (
        host_library.source_path(persisted)
    )

    assert adopted_source_path.is_file()

    plan_path.unlink()
    assert not plan_path.exists()

    assert adopted_source_path.is_file()
    assert (
        "Foreign Church"
        in adopted_source_path.read_text(
            encoding="utf-8"
        )
    )

    # Reopening the permanent Host MediaLibrary still finds it.
    reloaded_library = MediaLibrary(
        host_root
    )

    reloaded = reloaded_library.get(
        adopted_id
    )

    assert reloaded is not None
    assert reloaded["title"] == "Local Tithes"
    assert reloaded["kind"] == "html"
    assert (
        reloaded["crs_scene_bake"]
        == bake_snapshot
    )

    assert not (
        reloaded_library.has_editable_source_pair(
            adopted_id
        )
    )

    # --------------------------------------------------------
    # Ordinary Host Settings removal semantics.
    # --------------------------------------------------------
    managed_root = (
        reloaded_library.root
        / reloaded["source"]["root"]
    ).resolve()

    assert managed_root.is_dir()

    assert reloaded_library.remove_logical_item(
        adopted_id,
        delete_files=False,
    )

    assert (
        reloaded_library.get(adopted_id)
        is None
    )

    assert adopted_id not in {
        str(item["id"])
        for item
        in reloaded_library.list_settings_items()
    }

    assert adopted_id not in {
        str(item["id"])
        for item
        in reloaded_library.list_presentation_items()
    }

    # Settings Remove follows the established managed-file preservation
    # policy when delete_files=False.
    assert managed_root.is_dir()


# ------------------------------------------------------------
# MainWindow UI/runtime contract.
# ------------------------------------------------------------

settings_refresh = method_body(
    MAIN_WINDOW_SOURCE,
    "_refresh_settings_media_results",
)

details = method_body(
    MAIN_WINDOW_SOURCE,
    "_settings_show_media_details",
)

resolver = method_body(
    MAIN_WINDOW_SOURCE,
    "_resolve_queue_media",
)

remove = method_body(
    MAIN_WINDOW_SOURCE,
    "_settings_remove_media",
)

dialog_bake_state = method_body(
    MAIN_WINDOW_SOURCE,
    "_refresh_scene_bake_state",
)

# Host Settings manages its normal logical Host Media projection.
assert (
    "self.media_library.list_settings_items()"
    in settings_refresh
)

# Non-Guest queue occurrences resolve through permanent Host Media.
assert (
    "self.guest_media_library"
    in resolver
)
assert (
    "else self.media_library"
    in resolver
)

# Details only manufactures editable CRS scene state when an actual manifest
# exists. Portable Bake provenance alone is not an editing contract.
manifest_gate = details.find(
    'manifest = media.get("crs_scene_manifest")'
)
scene_state_gate = details.find(
    "if kind == \"html\" and isinstance(manifest, dict):"
)

assert manifest_gate >= 0
assert scene_state_gate > manifest_gate

# Host Details may receive Bake callbacks generally, but the dialog exposes
# Bake/Re-Bake only for actual manifest-bearing editable CRS HTML.
assert (
    'if source_key == "host"'
    in details
)

assert (
    'self.media.get("kind") == "html"'
    in dialog_bake_state
)
assert (
    "and isinstance(manifest, dict)"
    in dialog_bake_state
)
assert (
    "and self._scene_bake_status_provider is not None"
    in dialog_bake_state
)
assert (
    "and self._scene_bake_callback is not None"
    in dialog_bake_state
)

# Normal Settings removal uses the logical Media operation. A standalone
# Local-adopted Bake therefore follows single-record Host removal semantics.
assert (
    "library.remove_logical_item("
    in remove
)

print(
    "CRS HTML Local adopted Host behavior contract tests passed."
)
