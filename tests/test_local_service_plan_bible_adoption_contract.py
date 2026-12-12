from __future__ import annotations

import tempfile
from pathlib import Path

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.service_plans import (
    adopt_packaged_bibles_for_local,
    load_service_plan,
    save_service_plan,
)


ROOT = Path(__file__).resolve().parents[1]

MAIN = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

PLANS = (
    ROOT
    / "chi_rho_studio"
    / "service_plans.py"
).read_text(encoding="utf-8")


with tempfile.TemporaryDirectory(
    prefix="chi-rho-local-bible-"
) as directory:
    root = Path(directory)

    source = BibleDatabase(
        root / "source.sqlite"
    )

    source.replace_translation(
        {
            "abbreviation": "KJV",
            "name": "King James Version",
            "language": "English",
            "source": "contract fixture",
            "source_id": "eng-kjv",
            "source_format": "USFM",
            "package_checksum": "b" * 64,
            "rights_status": "public_domain",
        },
        [
            (
                "GEN",
                "Genesis",
                1,
                1,
                1,
                "1",
                "In the beginning.",
                0,
            ),
            (
                "TOB",
                "Tobit",
                67,
                4,
                5,
                "5",
                "Remember the Lord.",
                0,
            ),
        ],
    )

    queue = [
        {
            "type": "bible",
            "reference": "Tobit 4:5",
            "translation": "KJV",
            "book_code": "TOB",
            "chapter": 4,
            "verse_start": 5,
            "verse_end": 5,
            "verses": [],
            "display_mode": "single",
            "parallel_source": "",
            "_bible_source": "host",
        }
    ]

    plan = root / "local-test.chirho"

    saved = save_service_plan(
        plan,
        name="Local Bible Test",
        queue=queue,
        app_version="test",
        media_library=None,
        presentation={},
        bible_database=source,
    )

    assert saved["bible_asset_count"] == 1

    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        collect_bible_assets=True,
    )

    bundle = loaded["packaged_bibles"]

    assert len(bundle["assets"]) == 1
    assert len(bundle["queue_refs"]) == 1

    asset = bundle["assets"][0]

    assert asset["metadata"]["abbreviation"] == "KJV"
    assert asset["metadata"]["source_id"] == "eng-kjv"
    assert asset["metadata"]["package_checksum"] == "b" * 64
    assert asset["book_count"] == 2
    assert asset["verse_count"] == 2

    asset_id = asset["asset_id"]

    assert (
        bundle["queue_refs"][0]["primary"]
        == asset_id
    )

    local = BibleDatabase(root / "local.sqlite")
    assert local.translations() == []
    adopt_packaged_bibles_for_local(bundle, loaded["queue"], local)
    installed = local.translation_id("KJV")
    assert local.translation_fingerprint(installed) == source.translation_fingerprint(
        source.translation_id("KJV")
    )
    assert local.translation_summary(installed)["package_checksum"] == ""
    adopt_packaged_bibles_for_local(bundle, loaded["queue"], local)
    assert len(local.translations()) == 1

    # Loading and adoption do not leak archive-local asset identifiers.
    assert (
        "packaged_bible_asset"
        not in loaded["queue"][0]
    )


# Local Full and Scripture both request the side-effect-free Bible
# bundle. Guest uses an isolated Bible database instead.
local_open = MAIN.split(
    "def _open_foreign_service_plan_as_local_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "adopt_local_bibles=True" in local_open
loader = MAIN.split("def _read_service_plan_in_background", 1)[1].split("\n    def ", 1)[0]
worker = loader.split("def worker()", 1)[1]
assert "collect_bible_assets=adopt_local_bibles" in worker
assert "host_database = BibleDatabase(host_bible_path)" in worker
assert 'adopt_packaged_bibles_for_local(bundle, result["queue"], host_database)' in worker
assert "local_bible_adoption_error" in local_open

compact_local_open = "".join(local_open.split())

assert (
    'mode=="full"andnotself._adopt_local_packaged_hymns('
    in compact_local_open
)

# The established Guest path does not opt into Local collection/adoption.
guest_open = MAIN.split(
    "def _open_guest_service_plan_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert (
    "adopt_local_bibles="
    not in guest_open
)
assert (
    "local_bible_adoption_error"
    not in guest_open
)

assert (
    "def _collect_packaged_bible_assets"
    in PLANS
)

print(
    "Local Service Plan Bible adoption contract tests passed."
)
