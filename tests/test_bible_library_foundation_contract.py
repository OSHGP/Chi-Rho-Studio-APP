from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.database import BibleDatabase


def metadata(abbreviation: str, name: str, source_id: str) -> dict:
    return {
        "abbreviation": abbreviation,
        "name": name,
        "language": "English",
        "language_code": "eng",
        "source": "Test Provider",
        "source_id": source_id,
        "source_format": "USFM",
        "scope": "Test",
        "rights_status": "public_domain",
        "user_supplied": True,
    }


ROWS = [
    (
        "GEN",
        "Genesis",
        1,
        1,
        1,
        "1",
        "In the beginning God created the heaven and the earth.",
        1,
    ),
    (
        "MAT",
        "Matthew",
        40,
        1,
        1,
        "1",
        "The book of the generation of Jesus Christ.",
        1,
    ),
]


with TemporaryDirectory(prefix="crs-bible-library-") as temp_dir:
    database = BibleDatabase(Path(temp_dir) / "bibles.sqlite3")

    first_id = database.replace_translation(
        metadata("KJV", "King James Version", "eng-kjv"),
        ROWS,
    )
    second_id = database.replace_translation(
        metadata("OTHER", "Another Bible", "other"),
        ROWS,
    )

    fingerprint_before = database.translation_fingerprint(first_id)
    before = database.translation_summary(first_id)

    renamed = database.update_translation_display_identity(
        first_id,
        name="King James Version with Apocrypha",
        abbreviation="kjv+a",
    )

    after = database.translation_summary(first_id)

    assert renamed["old_abbreviation"] == "KJV"
    assert renamed["abbreviation"] == "KJV+A"
    assert after["name"] == "King James Version with Apocrypha"
    assert after["abbreviation"] == "KJV+A"

    # Editing operator-facing identity must not change source provenance
    # or canonical Bible identity.
    assert after["source"] == before["source"]
    assert after["source_id"] == before["source_id"]
    assert after["content_fingerprint"] == fingerprint_before
    assert database.translation_fingerprint(first_id) == fingerprint_before

    # Abbreviation uniqueness is case-insensitive.
    try:
        database.update_translation_display_identity(
            second_id,
            name="Another Bible",
            abbreviation="kJv+A",
        )
    except ValueError:
        pass
    else:
        raise AssertionError(
            "Case-insensitive duplicate Bible abbreviation was accepted."
        )


main_source = Path("chi_rho_studio/main_window.py").read_text(
    encoding="utf-8"
)

assert "self.installed_bibles = QTableWidget(0, 5)" in main_source
assert '"Translation Name"' in main_source
assert '"Source / Provider"' in main_source
assert '"Source ID"' in main_source
assert '"Books"' in main_source
assert "cellDoubleClicked.connect" in main_source

assert '"Complete Book Set"' in main_source
assert '"Bible Fingerprint"' in main_source
assert 'self.translator.tr("common.previous", "Previous")' in main_source
assert 'self.translator.tr("common.next", "Next")' in main_source

assert "def _remap_host_bible_abbreviation(" in main_source
assert '"translation",' in main_source
assert '"parallel_source",' in main_source
assert 'parallel["translation"]' in main_source

assert 'source == "guest" or bool(self.guest_mode)' in main_source

print("Bible library foundation contract tests passed.")
