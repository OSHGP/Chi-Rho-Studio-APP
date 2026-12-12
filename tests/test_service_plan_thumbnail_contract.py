from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.queue_thumbnails import (
    PNG_SIGNATURE,
    assign_new_occurrence_id,
    occurrence_id,
    occurrence_thumbnail_path,
    restore_queue_thumbnails,
    thumbnail_archive_name,
)
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="chi-rho-thumbnail-plan-test-") as directory:
        root = Path(directory)

        source_library = MediaLibrary(root / "source-media")
        destination_library = MediaLibrary(root / "destination-media")
        source_thumbnails = root / "source-thumbnails"
        restored_thumbnails = root / "restored-thumbnails"
        source_thumbnails.mkdir(parents=True)

        first = {
            "type": "bible",
            "reference": "John 3:16",
            "translation": "KJV",
        }
        second = {
            "type": "hymn",
            "reference": "Amazing Grace",
        }
        assign_new_occurrence_id(first)
        assign_new_occurrence_id(second)
        queue = [first, second]

        # A tiny PNG-shaped payload is sufficient for the package contract.
        preview_bytes = PNG_SIGNATURE + b"chi-rho-queue-thumbnail-test"
        preview_path = occurrence_thumbnail_path(source_thumbnails, first)
        assert preview_path is not None
        preview_path.write_bytes(preview_bytes)

        plan_path = root / "thumbnail-test.chirho"
        saved = save_service_plan(
            plan_path,
            name="Thumbnail Test",
            queue=queue,
            app_version="test",
            media_library=source_library,
            thumbnails_dir=source_thumbnails,
        )

        assert saved["thumbnail_count"] == 1

        first_member = thumbnail_archive_name(first)
        second_member = thumbnail_archive_name(second)
        assert first_member
        assert second_member

        with zipfile.ZipFile(plan_path, "r") as archive:
            names = archive.namelist()
            assert first_member in names
            assert second_member not in names
            assert archive.read(first_member) == preview_bytes

            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["thumbnail_files"] == [first_member]

            queue_payload = json.loads(archive.read("queue.json"))
            saved_first = queue_payload["queue"][0]
            assert saved_first["queue_occurrence_id"] == first["queue_occurrence_id"]
            assert "thumbnail_path" not in saved_first
            assert "thumbnail_stale" not in saved_first

        loaded = load_service_plan(
            plan_path,
            media_library=destination_library,
        )

        assert loaded["thumbnail_count"] == 1
        loaded_first = loaded["queue"][0]
        loaded_second = loaded["queue"][1]

        first_id = occurrence_id(loaded_first)
        second_id = occurrence_id(loaded_second)
        assert first_id
        assert second_id
        assert loaded["thumbnails"][first_id] == preview_bytes
        assert second_id not in loaded["thumbnails"]

        assert restore_queue_thumbnails(
            restored_thumbnails,
            loaded["queue"],
            loaded["thumbnails"],
        ) == 1

        restored_path = occurrence_thumbnail_path(
            restored_thumbnails,
            loaded_first,
        )
        assert restored_path is not None
        assert restored_path.read_bytes() == preview_bytes

        # Reordering the loaded queue must still point to the same PNG.
        moved = loaded["queue"].pop(0)
        loaded["queue"].append(moved)
        assert (
            occurrence_thumbnail_path(restored_thumbnails, loaded["queue"][-1])
            == restored_path
        )

    project_root = Path(__file__).resolve().parents[1]
    main_source = (
        project_root / "chi_rho_studio" / "main_window.py"
    ).read_text(encoding="utf-8")

    assert "thumbnails_dir=self.workspace.paths.thumbnails" in main_source
    assert main_source.count(
        'thumbnail_data=result.get("thumbnails")'
    ) == 2
    assert "restore_queue_thumbnails(" in main_source

    print("Service Plan thumbnail portability contract tests passed.")


if __name__ == "__main__":
    main()
