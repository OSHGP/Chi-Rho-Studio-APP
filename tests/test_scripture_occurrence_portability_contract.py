from __future__ import annotations

import tempfile
from pathlib import Path

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)


ROOT = Path(__file__).resolve().parents[1]
MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def install_translation(
    database: BibleDatabase,
    abbreviation: str,
    name: str,
    text: str,
) -> None:
    database.replace_translation(
        {
            "abbreviation": abbreviation,
            "name": name,
            "language": "English",
            "source": "scripture-occurrence-contract",
            "source_format": "USFM",
            "rights_status": "public_domain",
            "scope": "Contract fixture",
            "user_supplied": True,
        },
        [
            (
                "JHN",
                "John",
                43,
                3,
                16,
                "16",
                text,
                0,
            ),
        ],
    )


def verse_snapshot(text: str) -> dict:
    return {
        "book_code": "JHN",
        "book_name": "John",
        "chapter": 3,
        "verse": 16,
        "verse_label": "16",
        "text": text,
        "paragraph_start": 1,
    }


def bible_occurrence(
    *,
    display_mode: str,
    parallel_source: str,
    parallel_layout: str,
    notes: str,
) -> dict:
    item = {
        "type": "bible",
        "reference": "John 3:16",
        "translation": "KJV",
        "book_code": "JHN",
        "chapter": 3,
        "verse_start": 16,
        "verse_end": 16,
        "verses": [
            verse_snapshot(
                f"Captured KJV snapshot: {notes}"
            )
        ],
        "display_mode": display_mode,
        "parallel_source": parallel_source,
        "parallel_layout": parallel_layout,
        "notes": notes,
        "opening_passage": False,
        "_bible_source": "host",
    }

    if parallel_source:
        item["_parallel_bible_source"] = "host"
        item["parallel"] = {
            "translation": parallel_source,
            "reference": "John 3:16",
            "direction": "ltr",
            "verses": [
                verse_snapshot(
                    f"Captured WEB snapshot: {notes}"
                )
            ],
        }

    return item


queue = [
    bible_occurrence(
        display_mode="single",
        parallel_source="",
        parallel_layout="stacked",
        notes="single occurrence",
    ),
    bible_occurrence(
        display_mode="parallel",
        parallel_source="WEB",
        parallel_layout="stacked",
        notes="stacked parallel occurrence",
    ),
    bible_occurrence(
        display_mode="parallel",
        parallel_source="WEB",
        parallel_layout="side_by_side",
        notes="side-by-side parallel occurrence",
    ),
]


with tempfile.TemporaryDirectory(
    prefix="chi-rho-scripture-occurrence-"
) as directory:
    root = Path(directory)
    source_db = BibleDatabase(
        root / "source.sqlite"
    )

    # Deliberately use database text that differs from the captured queue
    # snapshots. A Service Plan occurrence must keep the saved snapshot rather
    # than silently rebuilding it from the currently installed Bible.
    install_translation(
        source_db,
        "KJV",
        "King James Version",
        "Database KJV text.",
    )
    install_translation(
        source_db,
        "WEB",
        "World English Bible",
        "Database WEB text.",
    )

    plan = root / "occurrences.chirho"

    saved = save_service_plan(
        plan,
        name="Scripture Occurrence Contract",
        queue=queue,
        app_version="test",
        media_library=None,
        presentation={},
        bible_database=source_db,
    )

    assert saved["bible_asset_count"] == 2
    assert saved["missing_bibles"] == []

    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        collect_bible_assets=True,
    )

    loaded_queue = loaded["queue"]
    assert len(loaded_queue) == 3

    preserved_fields = (
        "type",
        "reference",
        "translation",
        "book_code",
        "chapter",
        "verse_start",
        "verse_end",
        "verses",
        "display_mode",
        "parallel_source",
        "parallel_layout",
        "notes",
        "opening_passage",
    )

    for expected, actual in zip(
        queue,
        loaded_queue,
        strict=True,
    ):
        for field in preserved_fields:
            assert actual.get(field) == expected.get(field), (
                field,
                expected.get(field),
                actual.get(field),
            )

        if "parallel" in expected:
            assert actual.get("parallel") == expected["parallel"]
        else:
            assert "parallel" not in actual

        # Host/Guest lookup ownership is runtime state, not portable service
        # occurrence state.
        assert "_bible_source" not in actual
        assert "_parallel_bible_source" not in actual

    assert (
        loaded_queue[0]["verses"][0]["text"]
        == "Captured KJV snapshot: single occurrence"
    )
    assert (
        loaded_queue[1]["parallel"]["verses"][0]["text"]
        == "Captured WEB snapshot: stacked parallel occurrence"
    )
    assert (
        loaded_queue[2]["parallel"]["verses"][0]["text"]
        == "Captured WEB snapshot: side-by-side parallel occurrence"
    )


# The foreign Scripture-only orchestration must continue selecting whole
# occurrence dictionaries rather than rebuilding a narrow Bible schema.
local_open = MAIN.split(
    "def _open_foreign_service_plan_as_local_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

guest_open = MAIN.split(
    "def _open_guest_service_plan_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "item = copy.deepcopy(value)" in local_open
assert 'mode == "scripture"' in local_open
assert 'item_type != "bible"' in local_open
assert "queue.append(item)" in local_open
assert "self._normalize_loaded_queue_item(item)" in local_open
assert "assign_new_occurrence_id(item)" in local_open
assert "final_queue = host_queue + normalized_queue" in local_open
assert "final_queue = normalized_queue" in local_open

assert "item = copy.deepcopy(value)" in guest_open
assert 'mode == "scripture"' in guest_open
assert 'item_type != "bible"' in guest_open
assert "guest_queue.append(item)" in guest_open
assert "self._normalize_loaded_queue_item(item)" in guest_open
assert "assign_new_occurrence_id(item)" in guest_open
assert "final_queue = host_queue + guest_queue" in guest_open
assert "final_queue = guest_queue" in guest_open

print(
    "Scripture occurrence portability contract tests passed."
)
