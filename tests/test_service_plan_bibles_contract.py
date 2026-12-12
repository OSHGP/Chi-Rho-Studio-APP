from __future__ import annotations

import json
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.service_plans import load_service_plan, save_service_plan

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
PLANS = (ROOT / "chi_rho_studio" / "service_plans.py").read_text(encoding="utf-8")


def add_translation(database: BibleDatabase, abbreviation: str, name: str, rows: list[tuple]) -> int:
    return database.replace_translation(
        {
            "abbreviation": abbreviation,
            "name": name,
            "language": "English",
            "source": "contract-test",
            "license": "public domain test fixture",
            "rights_status": "public_domain",
            "scope": "Contract fixture",
            "source_format": "USFM",
            "user_supplied": True,
        },
        rows,
    )


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    source_db = BibleDatabase(root / "source.sqlite")

    add_translation(
        source_db,
        "KJV",
        "KJV with Apocrypha",
        [
            ("JHN", "John", 43, 3, 16, "16", "For God so loved the world.", 0),
            ("TOB", "Tobit", 67, 4, 5, "5", "Remember the Lord all thy days.", 0),
            # Not queued: proves the whole installed Bible is packaged.
            ("TOB", "Tobit", 67, 4, 6, "6", "For if thou do truth.", 0),
        ],
    )
    add_translation(
        source_db,
        "WLC",
        "Westminster Leningrad Codex",
        [("GEN", "Genesis", 1, 1, 1, "1", "בראשית", 0)],
    )
    add_translation(
        source_db,
        "TR",
        "Textus Receptus",
        [("JHN", "John", 43, 1, 1, "1", "Ἐν ἀρχῇ", 0)],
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
            "parallel_layout": "stacked",
            "_bible_source": "host",
        },
        {
            "type": "bible",
            "reference": "Genesis 1:1",
            "translation": "KJV",
            "book_code": "GEN",
            "chapter": 1,
            "verse_start": 1,
            "verse_end": 1,
            "verses": [],
            "display_mode": "original",
            "parallel_source": "ORIGINAL",
            "parallel_layout": "stacked",
            "_bible_source": "host",
        },
    ]

    plan = root / "service.chirho"
    result = save_service_plan(
        plan,
        name="Service",
        queue=queue,
        app_version="test",
        media_library=None,
        presentation={
            "original_text_ot_source": "WLC",
            "original_text_nt_source": "TR",
        },
        bible_database=source_db,
    )
    assert result["bible_asset_count"] == 3
    assert result["missing_bibles"] == []

    with zipfile.ZipFile(plan, "r") as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        queue_payload = json.loads(archive.read("queue.json").decode("utf-8"))
        assert "service_plan_type" not in manifest
        assert manifest["bible_asset_count"] == 3
        assert {asset["abbreviation"] for asset in manifest["bible_assets"]} == {"KJV", "WLC", "TR"}
        saved_item = queue_payload["queue"][0]
        assert saved_item["packaged_bible_asset"].startswith("bible-")
        assert "_bible_source" not in saved_item

        kjv_asset = next(asset for asset in manifest["bible_assets"] if asset["abbreviation"] == "KJV")
        kjv_payload = json.loads(archive.read(kjv_asset["archive_path"]).decode("utf-8"))
        assert kjv_payload["format"] == "chi-rho-service-plan-bible"
        assert any(row[0] == "TOB" and row[3] == 4 and row[4] == 6 for row in kjv_payload["verses"])

    destination_host = BibleDatabase(root / "destination-host.sqlite")
    add_translation(
        destination_host,
        "KJV",
        "Host KJV without Apocrypha",
        [("JHN", "John", 43, 3, 16, "16", "Host text.", 0)],
    )

    guest_db = BibleDatabase(root / "guest.sqlite")
    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        bible_database=guest_db,
    )
    assert loaded["imported_bibles"] == 3
    assert destination_host.translation_by_abbreviation("KJV")["name"] == "Host KJV without Apocrypha"
    assert guest_db.translation_by_abbreviation("KJV")["name"] == "KJV with Apocrypha"

    guest_kjv = guest_db.translation_id("KJV")
    with closing(guest_db.connect()) as db:
        row = db.execute(
            """SELECT text FROM verses
               WHERE translation_id = ? AND book_code = 'TOB'
                 AND chapter = 4 AND verse = 6""",
            (guest_kjv,),
        ).fetchone()
    assert row is not None
    assert row["text"] == "For if thou do truth."
    assert loaded["queue"][0]["_bible_source"] == "guest"

assert "def save_portable_service_plan_as(self) -> bool:" not in MAIN
assert "Save Portable Service Plan" not in MAIN
assert "save_portable_service_plan_as_action" not in MAIN
assert "bible_database=self.db" in MAIN
assert "guest_bible_database=self.guest_bible_db" in MAIN
assert "bible_database=guest_bible_db" in MAIN
assert '"chi-rho-service-plan-bible"' in PLANS
assert "service_plan_type" not in PLANS

for locale_name in ("en-US.json", "ru-RU.json"):
    locale = json.loads((ROOT / "locales" / locale_name).read_text(encoding="utf-8"))
    service = locale["service_plans"]
    assert "portable_save_as_menu" not in service
    assert "portable_save_as_title" not in service
    assert service["missing_bibles_save"]

print("Service Plan Bible packaging contract tests passed.")
