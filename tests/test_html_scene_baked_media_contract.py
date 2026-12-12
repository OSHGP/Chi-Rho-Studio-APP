from __future__ import annotations

import copy
import hashlib
import tempfile
from pathlib import Path

from chi_rho_studio.html_security import (
    html_security_review_status,
)
from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


def tree_sha256(root: Path) -> str:
    root = Path(root).resolve()
    digest = hashlib.sha256()

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue

        relative = path.relative_to(root).as_posix().encode(
            "utf-8"
        )
        digest.update(
            len(relative).to_bytes(8, "big")
        )
        digest.update(relative)

        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)

    return digest.hexdigest()


with tempfile.TemporaryDirectory() as temporary:
    workspace = Path(temporary)
    library = MediaLibrary(
        workspace / "media-library"
    )

    # Seed one editable CRS HTML source record. C2C independently owns the
    # source-tree/manifest verification contract; this test concentrates on
    # the Media Library publication relationship.
    source_id = "tithes-source"
    source_root = library.items_root / source_id
    source_root.mkdir(
        parents=True,
        exist_ok=False,
    )

    source_entry = source_root / "index.html"
    source_entry.write_text(
        "<!doctype html><html><body>"
        "Editable Tithes"
        "</body></html>",
        encoding="utf-8",
    )
    (source_root / "crs-scene.json").write_text(
        '{"schema":"test-only-source-marker"}',
        encoding="utf-8",
    )

    source_checksum = tree_sha256(
        source_root
    )
    source_entry_before = source_entry.read_bytes()

    source_record = {
        "id": source_id,
        "title": "Tithes",
        "kind": "html",
        "source": {
            "type": "local_html",
            "root": source_root.relative_to(
                library.root
            ).as_posix(),
            "entry_point": "index.html",
        },
        "original_filename": "index.html",
        "file_extension": ".html",
        "package_checksum_sha256": source_checksum,
        "crs_scene_manifest": {
            "schema": "test-only",
        },
    }

    library._items[source_id] = (
        library._normalize_item(
            source_record
        )
    )
    library.save()

    first_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=source_checksum,
        entry_point="index.html",
        controls={
            "headline": "Give Online",
        },
        resolved_uses={},
    )

    first_root = workspace / "first-bake"
    first_root.mkdir()
    (first_root / "index.html").write_text(
        "<!doctype html><html><body>"
        "BAKED TITHES ONE"
        "</body></html>",
        encoding="utf-8",
    )
    (first_root / "style.css").write_text(
        "body { font-family: sans-serif; }",
        encoding="utf-8",
    )

    first = library.publish_html_scene_bake(
        source_id,
        first_root,
        first_snapshot,
    )

    # First Bake creates exactly one linked published artifact.
    source_after_first = library.get(
        source_id
    )
    assert source_after_first is not None
    baked_id = source_after_first.get(
        "crs_scene_baked_media_id"
    )
    assert baked_id
    assert baked_id == first["id"]

    assert len(library.list_items()) == 2
    assert first["kind"] == "html"
    assert first["title"] == "Tithes"
    assert first["crs_scene_bake"] == first_snapshot

    # Local Host linkage stays on the editable source. The portable baked
    # artifact does not carry a Host-local source Media ID.
    assert "crs_scene_source_media_id" not in first
    assert "crs_scene_baked_media_id" not in first

    # Published HTML is ordinary runtime HTML, not editable CRS HTML.
    assert "crs_scene_manifest" not in first
    assert "crs_scene_values" not in first

    first_managed_entry = library.source_path(
        first
    )
    first_managed_root = first_managed_entry.parent

    assert first_managed_entry.read_text(
        encoding="utf-8"
    ).find("BAKED TITHES ONE") >= 0
    assert not (
        first_managed_root / "crs-scene.json"
    ).exists()
    assert (
        first["package_checksum_sha256"]
        == tree_sha256(first_managed_root)
    )
    assert (
        html_security_review_status(first)
        == "ready"
    )
    assert (
        first["html_security_review"][
            "content_checksum_sha256"
        ]
        == first["package_checksum_sha256"]
    )
    first_security_review = copy.deepcopy(
        first["html_security_review"]
    )

    # Publishing never mutates the editable source tree.
    assert (
        source_entry.read_bytes()
        == source_entry_before
    )

    first_added_at = first["added_at"]
    first_managed_root_relative = first[
        "source"
    ]["root"]

    # Re-Bake replaces the same artifact instead of allocating another
    # Media item.
    second_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=source_checksum,
        entry_point="index.html",
        controls={
            "headline": "Give Securely Online",
        },
        resolved_uses={},
    )

    second_root = workspace / "second-bake"
    second_root.mkdir()
    (second_root / "index.html").write_text(
        "<!doctype html><html><body>"
        "BAKED TITHES TWO"
        "</body></html>",
        encoding="utf-8",
    )
    (second_root / "style.css").write_text(
        "body { font-family: serif; }",
        encoding="utf-8",
    )

    second = library.publish_html_scene_bake(
        source_id,
        second_root,
        second_snapshot,
    )

    assert second["id"] == baked_id
    assert second["added_at"] == first_added_at
    assert (
        second["source"]["root"]
        == first_managed_root_relative
    )
    assert second["crs_scene_bake"] == second_snapshot
    assert len(library.list_items()) == 2
    assert (
        html_security_review_status(second)
        == "ready"
    )
    assert (
        second["html_security_review"][
            "content_checksum_sha256"
        ]
        == second["package_checksum_sha256"]
    )
    assert (
        second["html_security_review"]
        != first_security_review
    )

    source_after_second = library.get(
        source_id
    )
    assert (
        source_after_second[
            "crs_scene_baked_media_id"
        ]
        == baked_id
    )

    second_managed_entry = library.source_path(
        second
    )
    second_managed_root = second_managed_entry.parent

    assert second_managed_entry.read_text(
        encoding="utf-8"
    ).find("BAKED TITHES TWO") >= 0
    assert "BAKED TITHES ONE" not in (
        second_managed_entry.read_text(
            encoding="utf-8"
        )
    )
    assert (
        second["package_checksum_sha256"]
        == tree_sha256(second_managed_root)
    )

    # A failed Re-Bake leaves the last good published artifact untouched.
    good_html_before_failure = (
        second_managed_entry.read_bytes()
    )
    good_checksum_before_failure = second[
        "package_checksum_sha256"
    ]
    good_record_before_failure = copy.deepcopy(
        second
    )

    invalid_root = workspace / "invalid-bake"
    invalid_root.mkdir()
    (invalid_root / "index.html").write_text(
        "<!doctype html><html><body>"
        "SHOULD NOT REPLACE GOOD BAKE"
        "</body></html>",
        encoding="utf-8",
    )
    (invalid_root / "crs-scene.json").write_text(
        "{}",
        encoding="utf-8",
    )

    try:
        library.publish_html_scene_bake(
            source_id,
            invalid_root,
            second_snapshot,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Editable CRS content was accepted as a baked artifact."
        )

    after_failure = library.get(
        baked_id
    )
    assert after_failure is not None
    assert (
        library.source_path(after_failure).read_bytes()
        == good_html_before_failure
    )
    assert (
        after_failure["package_checksum_sha256"]
        == good_checksum_before_failure
    )
    assert after_failure == good_record_before_failure
    assert len(library.list_items()) == 2

    # Publication also re-verifies the actual editable source tree.
    # A source change after Bake assembly must not publish an already-stale
    # artifact over the last known-good Bake.
    source_entry.write_text(
        "<!doctype html><html><body>"
        "Editable Tithes changed after Bake"
        "</body></html>",
        encoding="utf-8",
    )

    try:
        library.publish_html_scene_bake(
            source_id,
            second_root,
            second_snapshot,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "A Bake was published after its editable source tree changed."
        )

    unchanged_after_source_change = library.get(
        baked_id
    )
    assert unchanged_after_source_change is not None
    assert (
        library.source_path(
            unchanged_after_source_change
        ).read_bytes()
        == good_html_before_failure
    )
    assert len(library.list_items()) == 2

    # Restore the editable source exactly so the next assertion exercises
    # snapshot identity rather than the source-change guard above.
    source_entry.write_bytes(
        source_entry_before
    )
    assert tree_sha256(source_root) == source_checksum

    # A Bake snapshot from a different source tree cannot be published
    # against this editable source.
    wrong_source_snapshot = (
        build_html_scene_bake_snapshot(
            package_checksum_sha256="AA" * 32,
            entry_point="index.html",
            controls={},
            resolved_uses={},
        )
    )

    try:
        library.publish_html_scene_bake(
            source_id,
            second_root,
            wrong_source_snapshot,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "A Bake snapshot for a different source tree was accepted."
        )

    assert (
        library.source_path(
            library.get(baked_id)
        ).read_bytes()
        == good_html_before_failure
    )


print(
    "CRS HTML baked Media publication contract tests passed."
)
