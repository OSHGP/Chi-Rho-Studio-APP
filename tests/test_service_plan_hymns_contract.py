from __future__ import annotations

import copy
import json
import tempfile
import zipfile
from pathlib import Path

from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.service_plans import (
    load_service_plan,
    queue_digest,
    save_service_plan,
)


def hymn(title: str, prefix: str) -> dict:
    return {
        "title": title,
        "alternate_title": f"{title} Alternate",
        "author": f"{prefix} Author",
        "composer": f"{prefix} Composer",
        "tune": f"{prefix} Tune",
        "language": "English",
        "rights_status": "public_domain",
        "source": f"{prefix} source",
        "attribution": f"{prefix} attribution",
        "tags": "test guest",
        "hymnal": f"{prefix} Hymnal",
        "number": "42",
        "sections": [
            {
                "section_type": "verse",
                "label": "Verse 1",
                "text": f"{prefix} verse one",
            },
            {
                "section_type": "chorus",
                "label": "Chorus",
                "text": f"{prefix} chorus",
            },
            {
                "section_type": "verse",
                "label": "Verse 2",
                "text": f"{prefix} verse two UNQUEUED",
            },
        ],
    }


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    host = HymnDatabase(root / "host.sqlite")
    host_id = host.save(hymn("Complete Host Hymn", "HOST"))

    queue_item = {
        "type": "hymn",
        "hymn_id": host_id,
        "_hymn_source": "host",
        "reference": "Complete Host Hymn",
        "hymn_title": "Complete Host Hymn",
        "hymn_number": "42",
        "hymnal": "HOST Hymnal",
        "author": "HOST Author",
        "arrangement_items": [
            {
                "checked": True,
                "section": {
                    "section_type": "verse",
                    "label": "Verse 1",
                    "text": "HOST verse one",
                },
            }
        ],
        "verses": [
            {
                "verse": 1,
                "verse_label": "Verse 1",
                "text": "HOST verse one",
                "section_type": "verse",
            }
        ],
    }

    plan = root / "hymn-package.chirho"
    saved = save_service_plan(
        plan,
        name="Hymn Package",
        queue=[queue_item],
        app_version="test",
        media_library=None,
        hymn_database=host,
    )

    assert saved["hymn_asset_count"] == 1
    assert saved["missing_hymns"] == []

    with zipfile.ZipFile(plan, "r") as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        queue_payload = json.loads(archive.read("queue.json").decode("utf-8"))
        archived_item = queue_payload["queue"][0]

        assert manifest["hymn_asset_count"] == 1
        assert len(manifest["hymn_assets"]) == 1
        assert "_hymn_source" not in archived_item
        assert archived_item["packaged_hymn_asset"]

        asset = manifest["hymn_assets"][0]
        payload = json.loads(
            archive.read(asset["archive_path"]).decode("utf-8")
        )
        assert payload["format"] == "chi-rho-service-plan-hymn"
        assert payload["hymn"]["title"] == "Complete Host Hymn"
        assert [s["label"] for s in payload["hymn"]["sections"]] == [
            "Verse 1",
            "Chorus",
            "Verse 2",
        ]
        assert payload["hymn"]["sections"][2]["text"].endswith("UNQUEUED")

    guest = HymnDatabase(root / "guest.sqlite")
    preexisting_id = guest.save(
        {
            "title": "Preexisting Temp Hymn",
            "sections": [{"label": "Verse 1", "text": "Already here"}],
        }
    )
    assert preexisting_id == 1

    host_before = host.get(host_id)
    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        hymn_database=guest,
    )
    loaded_item = loaded["queue"][0]

    assert loaded["imported_hymns"] == 1
    assert loaded_item["_hymn_source"] == "guest"
    assert loaded_item["hymn_id"] == 2
    assert "packaged_hymn_asset" not in loaded_item

    restored = guest.get(loaded_item["hymn_id"])
    assert restored["title"] == "Complete Host Hymn"
    assert len(restored["sections"]) == 3
    assert restored["sections"][2]["text"].endswith("UNQUEUED")
    assert host.get(host_id) == host_before

    snapshot_only = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        hymn_database=None,
    )
    snapshot_item = snapshot_only["queue"][0]
    assert "packaged_hymn_asset" not in snapshot_item
    assert snapshot_item["verses"][0]["text"] == "HOST verse one"
    assert "_hymn_source" not in snapshot_item

    plain = copy.deepcopy(snapshot_item)
    qualified = copy.deepcopy(snapshot_item)
    qualified["_hymn_source"] = "guest"
    assert queue_digest([plain]) == queue_digest([qualified])


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    host = HymnDatabase(root / "host.sqlite")
    guest = HymnDatabase(root / "guest.sqlite")

    host_id = host.save(hymn("Collision Host Hymn", "HOST-COLLISION"))
    guest_id = guest.save(hymn("Collision Guest Hymn", "GUEST-COLLISION"))
    assert host_id == guest_id == 1

    guest_queue = {
        "type": "hymn",
        "hymn_id": guest_id,
        "_hymn_source": "guest",
        "reference": "Collision Guest Hymn",
        "hymn_title": "Collision Guest Hymn",
        "verses": [{"verse": 1, "text": "Captured guest occurrence"}],
    }

    plan = root / "guest-save-as.chirho"
    result = save_service_plan(
        plan,
        name="Guest Save As",
        queue=[guest_queue],
        app_version="test",
        media_library=None,
        hymn_database=host,
        guest_hymn_database=guest,
    )
    assert result["hymn_asset_count"] == 1

    with zipfile.ZipFile(plan, "r") as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        asset = manifest["hymn_assets"][0]
        payload = json.loads(
            archive.read(asset["archive_path"]).decode("utf-8")
        )
        assert payload["hymn"]["title"] == "Collision Guest Hymn"
        assert payload["hymn"]["sections"][0]["text"].startswith(
            "GUEST-COLLISION"
        )
        assert "HOST-COLLISION" not in json.dumps(payload)

print("Service Plan Hymn packaging contract tests passed.")
