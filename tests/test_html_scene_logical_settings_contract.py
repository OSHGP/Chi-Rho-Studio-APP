from __future__ import annotations

import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.media_library import MediaLibrary


def seed_html(
    library: MediaLibrary,
    item_id: str,
    title: str,
    *,
    manifest: dict | None = None,
    bake: dict | None = None,
) -> dict:
    root = library.items_root / item_id
    root.mkdir(parents=True, exist_ok=False)

    (root / "index.html").write_text(
        f"<!doctype html><title>{title}</title>",
        encoding="utf-8",
    )

    record = {
        "id": item_id,
        "title": title,
        "kind": "html",
        "source": {
            "type": "local_html",
            "root": root.relative_to(
                library.root
            ).as_posix(),
            "entry_point": "index.html",
        },
        "original_filename": "index.html",
        "file_extension": ".html",
        "package_checksum_sha256": "11" * 32,
    }

    if manifest is not None:
        record["crs_scene_manifest"] = manifest

    if bake is not None:
        record["crs_scene_bake"] = bake

    library._items[item_id] = (
        library._normalize_item(record)
    )
    return library.get(item_id) or record


with tempfile.TemporaryDirectory() as temporary:
    workspace = Path(temporary)
    library = MediaLibrary(
        workspace / "media-library"
    )

    valid_bake = build_html_scene_bake_snapshot(
        package_checksum_sha256="11" * 32,
        entry_point="index.html",
        controls={},
        resolved_uses={},
    )

    source = seed_html(
        library,
        "tithes-source",
        "Tithes",
        manifest={
            "schema": "test",
            "controls": [],
        },
    )
    baked = seed_html(
        library,
        "tithes-baked",
        "Tithes",
        bake=valid_bake,
    )
    library._items[source["id"]][
        "crs_scene_baked_media_id"
    ] = baked["id"]

    unbaked = seed_html(
        library,
        "announcements-source",
        "Announcements",
        manifest={
            "schema": "test",
            "controls": [],
        },
    )

    ordinary = seed_html(
        library,
        "ordinary-html",
        "Ordinary HTML",
    )

    standalone_bake = seed_html(
        library,
        "foreign-baked",
        "Foreign Baked",
        bake=valid_bake,
    )

    library.save()

    assert library.has_editable_source_pair(
        "tithes-source"
    )
    assert library.has_editable_source_pair(
        "tithes-baked"
    )
    assert not library.has_editable_source_pair(
        "announcements-source"
    )
    assert not library.has_editable_source_pair(
        "ordinary-html"
    )
    assert not library.has_editable_source_pair(
        "foreign-baked"
    )

    # Either half of the Host-local pair resolves to one logical rename.
    renamed = library.rename_logical_item(
        "tithes-baked",
        "Giving",
    )
    assert renamed["id"] == "tithes-baked"
    assert library.get("tithes-source")["title"] == "Giving"
    assert library.get("tithes-baked")["title"] == "Giving"

    # A failed index save must not leave only one half renamed in memory.
    original_save = library.save

    def fail_save() -> None:
        raise OSError("test-only save failure")

    library.save = fail_save
    try:
        try:
            library.rename_logical_item(
                "tithes-baked",
                "Broken Rename",
            )
        except OSError:
            pass
        else:
            raise AssertionError(
                "Logical rename should propagate save failure"
            )
    finally:
        library.save = original_save

    assert library.get("tithes-source")["title"] == "Giving"
    assert library.get("tithes-baked")["title"] == "Giving"

    settings_rows = library.list_settings_items()
    giving_rows = [
        item
        for item in settings_rows
        if item["title"] == "Giving"
    ]
    assert len(giving_rows) == 1
    assert giving_rows[0]["id"] == "tithes-baked"

    # Unbaked and ordinary items still use single-record rename semantics.
    library.rename_logical_item(
        "announcements-source",
        "Church Announcements",
    )
    assert (
        library.get("announcements-source")["title"]
        == "Church Announcements"
    )

    library.rename_logical_item(
        "ordinary-html",
        "Ordinary Renamed",
    )
    assert (
        library.get("ordinary-html")["title"]
        == "Ordinary Renamed"
    )

    library.rename_logical_item(
        "foreign-baked",
        "Foreign Renamed",
    )
    assert (
        library.get("foreign-baked")["title"]
        == "Foreign Renamed"
    )

    source_root = (
        library.items_root / "tithes-source"
    )
    baked_root = (
        library.items_root / "tithes-baked"
    )
    assert source_root.is_dir()
    assert baked_root.is_dir()

    # Public logical ownership resolves either half of a CRS source/Bake pair
    # to the complete managed Media ownership set.
    assert set(
        library.logical_item_ids(
            "tithes-source"
        )
    ) == {
        "tithes-source",
        "tithes-baked",
    }
    assert set(
        library.logical_item_ids(
            "tithes-baked"
        )
    ) == {
        "tithes-source",
        "tithes-baked",
    }
    assert library.logical_item_ids(
        "ordinary-html"
    ) == (
        "ordinary-html",
    )

    # A failed index save must restore both records rather than leave half of
    # the logical scene removed.
    original_save = library.save
    library.save = fail_save
    try:
        try:
            library.remove_logical_item(
                "tithes-baked",
                delete_files=False,
            )
        except OSError:
            pass
        else:
            raise AssertionError(
                "Logical remove should propagate save failure"
            )
    finally:
        library.save = original_save

    assert library.get("tithes-source") is not None
    assert library.get("tithes-baked") is not None

    # Removing the one logical Settings row removes both index records while
    # preserving managed files under the established Settings Remove policy.
    assert library.remove_logical_item(
        "tithes-baked",
        delete_files=False,
    )

    assert library.get("tithes-source") is None
    assert library.get("tithes-baked") is None
    assert source_root.is_dir()
    assert baked_root.is_dir()

    assert not library.remove_logical_item(
        "tithes-baked",
        delete_files=False,
    )

    # Independent records remain untouched.
    assert library.get("announcements-source") is not None
    assert library.get("ordinary-html") is not None
    assert library.get("foreign-baked") is not None

    reloaded = MediaLibrary(
        workspace / "media-library"
    )
    assert reloaded.get("tithes-source") is None
    assert reloaded.get("tithes-baked") is None
    assert reloaded.get("announcements-source") is not None
    assert reloaded.get("ordinary-html") is not None
    assert reloaded.get("foreign-baked") is not None


SOURCE = Path(
    "chi_rho_studio/main_window.py"
).read_text(encoding="utf-8")


def method_body(name: str) -> str:
    marker = f"    def {name}("
    start = SOURCE.find(marker)
    assert start >= 0, f"Missing method: {name}"

    next_method = SOURCE.find(
        "\n    def ",
        start + len(marker),
    )
    if next_method < 0:
        next_method = len(SOURCE)

    return SOURCE[start:next_method]


settings_refresh = method_body(
    "_refresh_settings_media_results"
)
assert (
    "self.media_library.list_settings_items()"
    in settings_refresh
)
assert (
    "self.guest_media_library.list_items()"
    in settings_refresh
)

details = method_body(
    "_settings_show_media_details"
)
assert details.count(
    "library.editable_source_for("
) >= 2
assert (
    "library.rename_logical_item("
    in details
)
assert (
    "library.update_html_scene_values("
    in details
)
assert (
    "source_id,"
    in details
)

action_states = method_body(
    "_refresh_settings_media_action_states"
)
assert (
    "has_editable_source_pair("
    in action_states
)

relink = method_body(
    "_settings_relink_media"
)
assert (
    "library.has_editable_source_pair("
    in relink
)

remove = method_body(
    "_settings_remove_media"
)
assert (
    "library.remove_logical_item("
    in remove
)
assert (
    'library.remove(media["id"]'
    not in remove
)


print(
    "CRS HTML logical Settings Media contract tests passed."
)
