from pathlib import Path
from tempfile import TemporaryDirectory

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chi_rho_studio.hymn_database import HymnDatabase


def save_hymn(
    db: HymnDatabase,
    title: str,
    number: str,
    author: str,
    first_line: str,
) -> None:
    db.save(
        {
            "title": title,
            "number": number,
            "hymnal": "Test Hymnal" if number else "",
            "author": author,
            "sections": [
                {
                    "label": "Verse 1",
                    "section_type": "verse",
                    "text": first_line + "\nSecond line",
                }
            ],
        }
    )


def titles(rows: list[dict]) -> list[str]:
    return [str(row["title"]) for row in rows]


with TemporaryDirectory() as folder:
    db = HymnDatabase(Path(folder) / "hymns.sqlite3")

    save_hymn(db, "Ten", "10", "Zulu", "Delta begins")
    save_hymn(db, "Two", "2", "Alpha", "Charlie begins")
    save_hymn(db, "One A", "1A", "Mike", "Bravo begins")
    save_hymn(db, "No Number", "", "", "Alpha begins")

    assert titles(db.search()) == ["No Number", "One A", "Ten", "Two"]

    assert titles(db.search(sort_key="number")) == [
        "One A",
        "Two",
        "Ten",
        "No Number",
    ]
    assert titles(db.search(sort_key="number", descending=True)) == [
        "Ten",
        "Two",
        "One A",
        "No Number",
    ]

    assert titles(db.search(sort_key="title")) == [
        "No Number",
        "One A",
        "Ten",
        "Two",
    ]
    assert titles(db.search(sort_key="title", descending=True)) == [
        "Two",
        "Ten",
        "One A",
        "No Number",
    ]

    assert titles(db.search(sort_key="first_line")) == [
        "No Number",
        "One A",
        "Two",
        "Ten",
    ]
    assert titles(db.search(sort_key="first_line", descending=True)) == [
        "Ten",
        "Two",
        "One A",
        "No Number",
    ]

    assert titles(db.search(sort_key="author")) == [
        "Two",
        "One A",
        "Ten",
        "No Number",
    ]
    assert titles(db.search(sort_key="author", descending=True)) == [
        "Ten",
        "One A",
        "Two",
        "No Number",
    ]

    # Search and sort compose: filtering happens first, then the selected order.
    assert titles(db.search("begins", sort_key="number")) == [
        "One A",
        "Two",
        "Ten",
        "No Number",
    ]

print("Hymn sorting tests passed.")
