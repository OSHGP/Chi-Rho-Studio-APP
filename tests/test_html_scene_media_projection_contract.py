from __future__ import annotations

from copy import deepcopy
import tempfile
from pathlib import Path
from zipfile import ZipFile

from chi_rho_studio.html_security import (
    build_html_security_review,
    html_security_review_status,
    inspect_html_security_tree,
)
from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError


def seed_html(
    library: MediaLibrary,
    item_id: str,
    title: str,
    *,
    manifest: dict | None = None,
    bake: dict | None = None,
    html_text: str | None = None,
) -> dict:
    root = library.items_root / item_id
    root.mkdir(parents=True, exist_ok=False)

    entry = root / "index.html"
    entry.write_text(
        html_text
        or f"<!doctype html><title>{title}</title>",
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

    detected = inspect_html_security_tree(
        root,
        "index.html",
    )
    record["html_security_review"] = (
        build_html_security_review(
            record["package_checksum_sha256"],
            detected,
        )
    )

    library._items[item_id] = (
        library._normalize_item(record)
    )
    return library.get(item_id) or record


with tempfile.TemporaryDirectory() as temporary:
    workspace = Path(temporary)
    library = MediaLibrary(
        workspace / "media-library"
    )

    ordinary = seed_html(
        library,
        "ordinary-html",
        "Ordinary HTML",
    )

    # A previously indexed ordinary record with a web-hosted file dependency
    # can still be managed, but even an older approval cannot make it presentable.
    external_html = seed_html(
        library,
        "external-html",
        "External HTML",
        html_text=(
            '<!doctype html><script '
            'src="https://example.invalid/app.js">'
            '</script>'
        ),
    )
    assert (
        html_security_review_status(
            external_html
        )
        == "blocked"
    )
    review = deepcopy(external_html["html_security_review"])
    review["approvals"]["external_resources"] = True
    external_html = library.update_html_security_review(external_html["id"], review)
    assert html_security_review_status(external_html) == "blocked"

    archive = workspace / "external.zip"
    with ZipFile(archive, "w") as package:
        package.write(library.source_path(external_html), "index.html")
    before = library.list_items()
    try:
        library.import_html_package(archive, "External")
    except MediaLibraryError as error:
        assert "references web-hosted files" in str(error)
    else:
        raise AssertionError("Accepted a web-hosted file dependency in a ZIP")
    assert library.list_items() == before

    unbaked_source = seed_html(
        library,
        "announcements-source",
        "Announcements",
        manifest={"schema": "test"},
    )

    linked_source = seed_html(
        library,
        "tithes-source",
        "Tithes",
        manifest={"schema": "test"},
    )

    valid_bake = build_html_scene_bake_snapshot(
        package_checksum_sha256="11" * 32,
        entry_point="index.html",
        controls={},
        resolved_uses={},
    )

    linked_bake = seed_html(
        library,
        "tithes-baked",
        "Tithes",
        bake=valid_bake,
    )

    library._items[linked_source["id"]][
        "crs_scene_baked_media_id"
    ] = linked_bake["id"]

    standalone_bake = seed_html(
        library,
        "foreign-baked-html",
        "Foreign Baked HTML",
        bake=valid_bake,
    )

    broken_source = seed_html(
        library,
        "prayer-source",
        "Prayer List",
        manifest={"schema": "test"},
    )
    library._items[broken_source["id"]][
        "crs_scene_baked_media_id"
    ] = "missing-prayer-bake"

    # An invalid link must not hide the editable source or turn an unrelated
    # ordinary HTML record into that source's logical baked representation.
    invalid_link_source = seed_html(
        library,
        "invalid-link-source",
        "Invalid Link Scene",
        manifest={"schema": "test"},
    )
    library._items[invalid_link_source["id"]][
        "crs_scene_baked_media_id"
    ] = ordinary["id"]

    library.save()

    raw_ids = {
        item["id"]
        for item in library.list_items()
    }

    assert raw_ids == {
        "ordinary-html",
        "external-html",
        "announcements-source",
        "tithes-source",
        "tithes-baked",
        "foreign-baked-html",
        "prayer-source",
        "invalid-link-source",
    }

    # Settings is a logical scene projection:
    # - ordinary Media stays ordinary,
    # - unbaked/broken CRS sources stay visible for editing,
    # - a successfully published CRS scene is represented by its Bake once.
    settings = library.list_settings_items()
    settings_ids = {
        item["id"]
        for item in settings
    }

    assert settings_ids == {
        "ordinary-html",
        "external-html",
        "announcements-source",
        "tithes-baked",
        "foreign-baked-html",
        "prayer-source",
        "invalid-link-source",
    }
    assert "tithes-source" not in settings_ids

    tithes_rows = [
        item
        for item in settings
        if item["title"] == "Tithes"
    ]
    assert len(tithes_rows) == 1
    assert tithes_rows[0]["id"] == "tithes-baked"

    # Presentation selectors never expose editable CRS source trees.
    presentation = library.list_presentation_items()
    presentation_ids = {
        item["id"]
        for item in presentation
    }

    assert presentation_ids == {
        "ordinary-html",
        "tithes-baked",
        "foreign-baked-html",
    }

    assert "external-html" not in presentation_ids
    assert "announcements-source" not in presentation_ids
    assert "tithes-source" not in presentation_ids
    assert "prayer-source" not in presentation_ids
    assert "invalid-link-source" not in presentation_ids

    # Linked Bake -> hidden editable source for Settings Details/Re-Bake.
    resolved_tithes = library.editable_source_for(
        "tithes-baked"
    )
    assert resolved_tithes is not None
    assert resolved_tithes["id"] == "tithes-source"
    assert isinstance(
        resolved_tithes.get("crs_scene_manifest"),
        dict,
    )

    # An unbaked editable source resolves to itself.
    resolved_announcements = (
        library.editable_source_for(
            "announcements-source"
        )
    )
    assert resolved_announcements is not None
    assert (
        resolved_announcements["id"]
        == "announcements-source"
    )

    # Ordinary and standalone baked HTML remain ordinary independent records.
    resolved_ordinary = library.editable_source_for(
        "ordinary-html"
    )
    assert resolved_ordinary is not None
    assert resolved_ordinary["id"] == "ordinary-html"

    resolved_foreign = library.editable_source_for(
        "foreign-baked-html"
    )
    assert resolved_foreign is not None
    assert (
        resolved_foreign["id"]
        == "foreign-baked-html"
    )

    # The invalid link does not claim the ordinary item as an editable source.
    assert (
        library.editable_source_for(
            "ordinary-html"
        )["id"]
        == "ordinary-html"
    )

    assert library.editable_source_for(
        "does-not-exist"
    ) is None

    # Projection helpers are views only. Raw inventory is unchanged after use.
    assert {
        item["id"]
        for item in library.list_items()
    } == raw_ids


    # An external embed is a distinct review category. This checks the local
    # checksum-bound review and inventory only. The fixture is never rendered.
    review_root = workspace / "reviewable"
    review_root.mkdir()
    entry = review_root / "index.html"
    entry.write_text(
        '<!doctype html><iframe src="https://example.invalid/embed"></iframe>',
        encoding="utf-8",
    )
    reviewable = library.import_packaged_html(entry, preferred_id="reviewable")
    assert html_security_review_status(reviewable) == "needs_approval"
    assert reviewable["id"] not in {item["id"] for item in library.list_presentation_items()}

    approved = deepcopy(reviewable["html_security_review"])
    approved["approvals"]["external_embeds"] = True
    wrong_checksum = {**approved, "content_checksum_sha256": "00" * 32}
    try:
        library.update_html_security_review(reviewable["id"], wrong_checksum)
    except MediaLibraryError as error:
        assert "does not match the current HTML content" in str(error)
    else:
        raise AssertionError("Accepted a review for a different checksum")
    assert library.get(reviewable["id"]) == reviewable

    ready = library.update_html_security_review(reviewable["id"], approved)
    assert html_security_review_status(ready) == "ready"
    assert reviewable["id"] in {item["id"] for item in library.list_presentation_items()}

    approved["approvals"]["external_embeds"] = False
    library.update_html_security_review(reviewable["id"], approved)
    reopened = MediaLibrary(library.root)
    assert html_security_review_status(reopened.get(reviewable["id"])) == "needs_approval"
    assert reviewable["id"] not in {item["id"] for item in reopened.list_presentation_items()}


print(
    "CRS HTML logical Media projection contract tests passed."
)
