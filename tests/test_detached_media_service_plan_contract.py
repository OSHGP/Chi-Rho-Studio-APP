from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path

from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import save_service_plan


def queue_item(record: dict, library: MediaLibrary) -> dict:
    media_id = str(record["id"])
    url = library.source_url(record)
    return {
        "type": "media",
        "reference": str(record["title"]),
        "translation": "",
        "direction": "ltr",
        "verses": [],
        "media_id": media_id,
        "media_kind": str(record["kind"]),
        "media_url": url,
        "video_url": url if record["kind"] == "video" else "",
        "image_url": url if record["kind"] == "image" else "",
        "html_url": url if record["kind"] == "html" else "",
        "source_snapshot": dict(record["source"]),
    }


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    library = MediaLibrary(root / "media")

    source = root / "clip.mp4"
    source.write_bytes(b"detached-media-contract")

    record = library.import_file(
        source,
        kind="video",
        title="Detached Clip",
    )
    media_id = str(record["id"])
    queued = queue_item(record, library)

    # Capture the complete Host record before Settings removes it.
    detached_record = library.get(media_id)
    assert detached_record is not None

    # 2A behavior: the Library entry disappears while the queue-owned bytes
    # remain in the workspace.
    assert library.remove_logical_item(
        media_id,
        delete_files=False,
    )
    assert library.get(media_id) is None
    assert library.source_path(detached_record).is_file()

    plan_path = root / "detached.chirho"
    result = save_service_plan(
        plan_path,
        name="Detached",
        queue=[queued],
        app_version="test",
        media_library=library,
        detached_media_records={
            media_id: detached_record,
        },
    )

    assert result["asset_count"] == 1
    assert result["missing_assets"] == []

    with zipfile.ZipFile(plan_path, "r") as archive:
        manifest = json.loads(
            archive.read("manifest.json")
        )
        assert len(manifest["assets"]) == 1
        asset = manifest["assets"][0]
        assert asset["media_id"] == media_id
        assert asset["record"]["id"] == media_id
        assert asset["record"]["title"] == "Detached Clip"

    # A current Library record must always beat stale detached session state.
    # Use a separate clean Library so the deliberately retained detached
    # directory above does not trigger packaged-import orphan collision policy.
    current_library = MediaLibrary(
        root / "current-media"
    )

    replacement_source = root / "replacement.mp4"
    replacement_source.write_bytes(b"current-library-record")
    restored = current_library.import_packaged_file(
        replacement_source,
        kind="video",
        preferred_id=media_id,
        title="Current Library Clip",
    )
    assert restored["id"] == media_id
    assert current_library.source_path(restored).is_file()

    stale = dict(detached_record)
    stale["title"] = "STALE DETACHED TITLE"
    stale["source"] = {
        "type": "local_file",
        "path": "items/does-not-exist/missing.mp4",
    }

    current_plan = root / "current-wins.chirho"
    current_result = save_service_plan(
        current_plan,
        name="Current Wins",
        queue=[
            queue_item(
                restored,
                current_library,
            )
        ],
        app_version="test",
        media_library=current_library,
        detached_media_records={
            media_id: stale,
        },
    )

    assert current_result["asset_count"] == 1
    assert current_result["missing_assets"] == []

    with zipfile.ZipFile(current_plan, "r") as archive:
        manifest = json.loads(
            archive.read("manifest.json")
        )
        asset = manifest["assets"][0]
        assert asset["record"]["title"] == "Current Library Clip"

    # Detached session state is untrusted on restore. Even a real file inside
    # the Media root is invalid unless it belongs to items/<this Media ID>/.
    foreign_file = (
        library.root
        / "foreign-but-inside-media-root.mp4"
    )
    foreign_file.write_bytes(
        b"not-owned-by-detached-media"
    )

    malformed = dict(detached_record)
    malformed["source"] = {
        "type": "local_file",
        "path": foreign_file.relative_to(
            library.root
        ).as_posix(),
    }

    malformed_plan = root / "malformed-detached.chirho"
    malformed_result = save_service_plan(
        malformed_plan,
        name="Malformed Detached",
        queue=[queued],
        app_version="test",
        media_library=library,
        detached_media_records={
            media_id: malformed,
        },
    )

    assert malformed_result["asset_count"] == 0
    assert malformed_result["missing_assets"] == [
        "Detached Clip"
    ]


print(
    "Detached Media Service Plan contract tests passed."
)
