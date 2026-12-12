from pathlib import Path
import json
import tempfile
import zipfile

from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import (
    load_service_plan,
    queue_digest,
    save_service_plan,
)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)

    # --------------------------------------------------------
    # MediaLibrary URL prefix
    # --------------------------------------------------------
    served_root = root / "served"
    guest_root = served_root / ".guest-session" / "session-a"

    source = root / "guest-video.mp4"
    source.write_bytes(b"GUEST-VIDEO-CONTENT")

    guest_library = MediaLibrary(
        guest_root,
        url_prefix=".guest-session/session-a",
    )
    guest_record = guest_library.import_file(
        source,
        "video",
        "Guest Video",
    )

    guest_url = guest_library.source_url(guest_record)
    assert guest_url.startswith(
        "/user-assets/.guest-session/session-a/"
    )
    assert guest_library.source_path(guest_record).is_file()

    # --------------------------------------------------------
    # Runtime marker does not affect dirty-state identity.
    # --------------------------------------------------------
    plain_item = {
        "type": "media",
        "reference": "Guest Video",
        "media_id": guest_record["id"],
        "media_kind": "video",
    }
    guest_item = dict(plain_item)
    guest_item["_guest_media"] = True

    assert queue_digest([plain_item]) == queue_digest([guest_item])

    # --------------------------------------------------------
    # Host/Guest ID collision:
    # Save must package the Guest bytes, not the host bytes.
    # --------------------------------------------------------
    host_library = MediaLibrary(root / "host-media")

    host_source = root / "host-video.mp4"
    host_source.write_bytes(b"HOST-VIDEO-CONTENT")

    # Create a real host record, then force a queue collision by using its ID
    # for the Guest record. The Guest library remains the source of truth.
    host_record = host_library.import_file(
        host_source,
        "video",
        "Host Collision",
    )

    guest_collision_root = (
        served_root / ".guest-session" / "session-b"
    )
    guest_collision = MediaLibrary(
        guest_collision_root,
        url_prefix=".guest-session/session-b",
    )

    imported_guest = guest_collision.import_packaged_file(
        source,
        kind="video",
        metadata={},
        preferred_id=host_record["id"],
        title="Guest Collision",
    )
    assert imported_guest["id"] == host_record["id"]

    queue_item = {
        "type": "media",
        "reference": "Guest Collision",
        "media_id": host_record["id"],
        "media_kind": "video",
        "media_url": guest_collision.source_url(imported_guest),
        "video_url": guest_collision.source_url(imported_guest),
        "source_snapshot": imported_guest["source"],
        "_guest_media": True,
    }

    target = root / "guest-save-as.chirho"
    result = save_service_plan(
        target,
        name="Guest Save As",
        queue=[queue_item],
        app_version="test",
        media_library=host_library,
        guest_media_library=guest_collision,
    )
    assert result["asset_count"] == 1

    with zipfile.ZipFile(target, "r") as archive:
        queue_payload = json.loads(
            archive.read("queue.json").decode("utf-8")
        )
        saved_item = queue_payload["queue"][0]

        assert "_guest_media" not in saved_item

        manifest = json.loads(
            archive.read("manifest.json").decode("utf-8")
        )
        assert len(manifest["assets"]) == 1
        archive_path = manifest["assets"][0]["archive_path"]

        # This is the central isolation assertion.
        assert archive.read(archive_path) == b"GUEST-VIDEO-CONTENT"

    # --------------------------------------------------------
    # Loading into an isolated Guest MediaLibrary must not mutate
    # the host MediaLibrary and must produce a Guest-prefixed URL.
    # --------------------------------------------------------
    host_ids_before = {
        item["id"] for item in host_library.list_items()
    }

    load_root = served_root / ".guest-session" / "session-c"
    load_library = MediaLibrary(
        load_root,
        url_prefix=".guest-session/session-c",
    )

    loaded = load_service_plan(
        target,
        media_library=load_library,
    )
    loaded_item = loaded["queue"][0]

    assert str(loaded_item["media_url"]).startswith(
        "/user-assets/.guest-session/session-c/"
    )
    assert load_library.get(loaded_item["media_id"]) is not None

    host_ids_after = {
        item["id"] for item in host_library.list_items()
    }
    assert host_ids_after == host_ids_before


print("Guest Plan storage contract tests passed.")
