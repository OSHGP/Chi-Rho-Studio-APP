from __future__ import annotations

import copy
import tempfile
from pathlib import Path

from chi_rho_studio.hymn_database import (
    HymnDatabase,
    hymn_identity_fingerprint,
)
from chi_rho_studio.service_plans import (
    adopt_packaged_hymns_for_local,
    load_service_plan,
    save_service_plan,
)


def hymn(title: str = "Love Lifted Me") -> dict:
    return {
        "title": title,
        "alternate_title": "",
        "author": "James Rowe",
        "composer": "Howard E. Smith",
        "tune": "Safety",
        "language": "English",
        "rights_status": "public_domain",
        "source": "Source A",
        "attribution": "",
        "tags": "test",
        "hymnal": "Hymnal A",
        "number": "42",
        "sections": [
            {
                "section_type": "verse",
                "label": "Verse 1",
                "text": "I was sinking deep in sin,\nFar from the peaceful shore.",
            },
            {
                "section_type": "chorus",
                "label": "Chorus",
                "text": "Love lifted me,\nLove lifted me.",
            },
        ],
    }


base = hymn()
catalog_variant = copy.deepcopy(base)
catalog_variant.update(
    {
        "alternate_title": "Love Lifted Me!",
        "rights_status": "unknown",
        "source": "Different import source",
        "attribution": "Different attribution",
        "tags": "different tags",
        "hymnal": "Another Hymnal",
        "number": "999",
    }
)
assert hymn_identity_fingerprint(base) == hymn_identity_fingerprint(
    catalog_variant
)

normalized_variant = copy.deepcopy(base)
normalized_variant["title"] = "  LOVE   LIFTED   ME  "
normalized_variant["sections"][0]["text"] = (
    "I WAS SINKING DEEP IN SIN,   \r\nFar from the peaceful shore.\r\n"
)
assert hymn_identity_fingerprint(base) == hymn_identity_fingerprint(
    normalized_variant
)

different_lyrics = copy.deepcopy(base)
different_lyrics["sections"][0]["text"] = "Different lyrics entirely."
assert hymn_identity_fingerprint(base) != hymn_identity_fingerprint(
    different_lyrics
)

different_tune = copy.deepcopy(base)
different_tune["tune"] = "Another Tune"
assert hymn_identity_fingerprint(base) != hymn_identity_fingerprint(
    different_tune
)


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    source = HymnDatabase(root / "source.sqlite")
    source_id = source.save(base)

    plan = root / "local-hymn.chirho"
    save_service_plan(
        plan,
        name="Local Hymn",
        queue=[
            {
                "type": "hymn",
                "hymn_id": source_id,
                "reference": "Love Lifted Me",
                "hymn_title": "Love Lifted Me",
            }
        ],
        app_version="test",
        media_library=None,
        hymn_database=source,
    )

    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        hymn_database=None,
        collect_hymn_assets=True,
    )

    assert loaded["imported_hymns"] == 0
    assert len(loaded["packaged_hymns"]["assets"]) == 1
    assert len(loaded["packaged_hymns"]["queue_refs"]) == 1
    assert loaded["packaged_hymns"]["queue_refs"][0]
    assert "packaged_hymn_asset" not in loaded["queue"][0]

    host = HymnDatabase(root / "host.sqlite")
    host_id = host.save(copy.deepcopy(catalog_variant))

    before = len(host.search(""))
    adoption = adopt_packaged_hymns_for_local(
        loaded["packaged_hymns"],
        loaded["queue"],
        host,
    )

    assert adoption["installed"] == 0
    assert adoption["reused"] == 1
    assert len(host.search("")) == before
    assert loaded["queue"][0]["hymn_id"] == host_id
    assert "_hymn_source" not in loaded["queue"][0]


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    source = HymnDatabase(root / "source.sqlite")
    source_id = source.save(base)

    plan = root / "different-hymn.chirho"
    save_service_plan(
        plan,
        name="Different Hymn",
        queue=[
            {
                "type": "hymn",
                "hymn_id": source_id,
                "reference": "Love Lifted Me",
            }
        ],
        app_version="test",
        media_library=None,
        hymn_database=source,
    )

    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        hymn_database=None,
        collect_hymn_assets=True,
    )

    host = HymnDatabase(root / "host.sqlite")
    collision = copy.deepcopy(base)
    collision["sections"][0]["text"] = "Not the same hymn contents."
    collision_id = host.save(collision)

    adoption = adopt_packaged_hymns_for_local(
        loaded["packaged_hymns"],
        loaded["queue"],
        host,
    )

    assert adoption["installed"] == 1
    assert adoption["reused"] == 0
    assert len(host.search("")) == 2
    assert loaded["queue"][0]["hymn_id"] != collision_id
    installed = host.get(loaded["queue"][0]["hymn_id"])
    assert installed["sections"][0]["text"].startswith("I was sinking")


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    source = HymnDatabase(root / "source.sqlite")

    first = copy.deepcopy(base)
    first["source"] = "First source"
    first["hymnal"] = "First Hymnal"
    first["number"] = "1"

    second = copy.deepcopy(base)
    second["source"] = "Second source"
    second["hymnal"] = "Second Hymnal"
    second["number"] = "200"

    first_id = source.save(first)
    second_id = source.save(second)

    plan = root / "duplicate-identity.chirho"
    save_service_plan(
        plan,
        name="Duplicate Identity",
        queue=[
            {
                "type": "hymn",
                "hymn_id": first_id,
                "reference": "Love Lifted Me",
            },
            {
                "type": "hymn",
                "hymn_id": second_id,
                "reference": "Love Lifted Me",
            },
        ],
        app_version="test",
        media_library=None,
        hymn_database=source,
    )

    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        hymn_database=None,
        collect_hymn_assets=True,
    )
    assert len(loaded["packaged_hymns"]["assets"]) == 2

    host = HymnDatabase(root / "host.sqlite")
    adoption = adopt_packaged_hymns_for_local(
        loaded["packaged_hymns"],
        loaded["queue"],
        host,
    )

    assert adoption["installed"] == 1
    assert adoption["reused"] == 1
    assert len(host.search("")) == 1
    assert loaded["queue"][0]["hymn_id"] == loaded["queue"][1]["hymn_id"]


print("Local Service Plan Hymn adoption contract tests passed.")
