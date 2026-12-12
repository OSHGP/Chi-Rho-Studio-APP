from __future__ import annotations

import copy
import tempfile
from pathlib import Path

from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


def expect_media_library_error(callback) -> None:
    try:
        callback()
    except MediaLibraryError:
        return
    raise AssertionError("Expected MediaLibraryError")


def test_detached_managed_record_files_are_deleted() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        library = MediaLibrary(root / "media")

        source = root / "clip.mp4"
        source.write_bytes(b"detached-reclamation")

        record = library.import_file(
            source,
            kind="video",
            title="Detached Clip",
        )
        media_id = str(record["id"])
        owned_root = library.items_root / media_id

        assert owned_root.is_dir()
        assert library.remove_logical_item(
            media_id,
            delete_files=False,
        )
        assert library.get(media_id) is None
        assert owned_root.is_dir()

        assert library.delete_detached_managed_records(
            {media_id: record}
        )
        assert not owned_root.exists()


def test_registered_media_cannot_be_deleted_as_detached() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        library = MediaLibrary(root / "media")

        source = root / "registered.png"
        source.write_bytes(b"registered-media")

        record = library.import_file(
            source,
            kind="image",
            title="Registered Image",
        )
        media_id = str(record["id"])
        owned_root = library.items_root / media_id

        expect_media_library_error(
            lambda: library.delete_detached_managed_records(
                {media_id: record}
            )
        )

        assert library.get(media_id) is not None
        assert owned_root.is_dir()


def test_detached_record_set_validates_before_deleting() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        library = MediaLibrary(root / "media")

        first_source = root / "first.mp4"
        first_source.write_bytes(b"first")
        second_source = root / "second.mp4"
        second_source.write_bytes(b"second")

        first = library.import_file(
            first_source,
            kind="video",
            title="First",
        )
        second = library.import_file(
            second_source,
            kind="video",
            title="Second",
        )

        first_id = str(first["id"])
        second_id = str(second["id"])
        first_root = library.items_root / first_id
        second_root = library.items_root / second_id

        assert library.remove_logical_item(
            first_id,
            delete_files=False,
        )
        assert library.remove_logical_item(
            second_id,
            delete_files=False,
        )

        malformed_second = copy.deepcopy(second)
        malformed_second["source"] = {
            "type": "local_file",
            "path": str(
                first_root.relative_to(library.root)
                / "not-second.mp4"
            ),
        }

        expect_media_library_error(
            lambda: library.delete_detached_managed_records(
                {
                    first_id: first,
                    second_id: malformed_second,
                }
            )
        )

        # The complete record set must validate before any ownership root
        # is touched.
        assert first_root.is_dir()
        assert second_root.is_dir()


def test_missing_detached_root_is_already_reclaimed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        library = MediaLibrary(root / "media")

        source = root / "missing.webp"
        source.write_bytes(b"missing-root")

        record = library.import_file(
            source,
            kind="image",
            title="Missing Root",
        )
        media_id = str(record["id"])
        owned_root = library.items_root / media_id

        assert library.remove_logical_item(
            media_id,
            delete_files=False,
        )

        import shutil

        shutil.rmtree(owned_root)
        assert not owned_root.exists()

        assert library.delete_detached_managed_records(
            {media_id: record}
        )


if __name__ == "__main__":
    test_detached_managed_record_files_are_deleted()
    test_registered_media_cannot_be_deleted_as_detached()
    test_detached_record_set_validates_before_deleting()
    test_missing_detached_root_is_already_reclaimed()

    print(
        "Detached Media reclamation storage contract tests passed."
    )
