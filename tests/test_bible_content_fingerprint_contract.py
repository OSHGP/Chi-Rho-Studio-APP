from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.database import BibleDatabase


def metadata(
    abbreviation: str,
    name: str,
    *,
    source: str = "Test Provider",
    source_id: str = "",
) -> dict:
    return {
        "abbreviation": abbreviation,
        "name": name,
        "language": "English",
        "language_code": "eng",
        "source": source,
        "source_id": source_id,
        "source_format": "USFM",
        "scope": "Test",
        "rights_status": "public_domain",
        "user_supplied": True,
    }


ROWS_66 = [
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

ROWS_80 = [
    *ROWS_66,
    (
        "TOB",
        "Tobit",
        41,
        1,
        1,
        "1",
        "The book of the words of Tobit.",
        1,
    ),
]


with TemporaryDirectory(prefix="crs-bible-fingerprint-") as temp_dir:
    path = Path(temp_dir) / "bibles.sqlite3"
    database = BibleDatabase(path)

    first_id = database.replace_translation(
        metadata(
            "KJV",
            "King James Version",
            source="Provider A",
            source_id="eng-kjv2006",
        ),
        ROWS_66,
    )
    first_fingerprint = database.translation_fingerprint(first_id)

    assert len(first_fingerprint) == 64
    assert all(character in "0123456789abcdef" for character in first_fingerprint)

    # Operator-facing metadata must not be part of Bible content identity.
    second_id = database.replace_translation(
        metadata(
            "OTHER",
            "Completely Different Display Name",
            source="Provider B",
            source_id="some-other-id",
        ),
        ROWS_66,
    )
    second_fingerprint = database.translation_fingerprint(second_id)

    assert first_fingerprint == second_fingerprint

    # A different complete book set/content must produce a different identity.
    third_id = database.replace_translation(
        metadata(
            "KJVA",
            "King James Version with Apocrypha",
            source="Provider A",
            source_id="eng-kjv",
        ),
        ROWS_80,
    )
    third_fingerprint = database.translation_fingerprint(third_id)

    assert third_fingerprint != first_fingerprint

    # Editing ordinary metadata must leave the Bible fingerprint untouched.
    database.update_translation_metadata(
        first_id,
        {
            **metadata(
                "IGNORED",
                "Renamed King James Version",
                source="Changed Provider Label",
                source_id="changed-source-id",
            ),
        },
    )
    assert database.translation_fingerprint(first_id) == first_fingerprint

    # A blank legacy cache is resolved when an identity is needed.
    # Opening the database and checking for equal content are read-only.
    with closing(database.connect()) as db, db:
        db.execute(
            "UPDATE translations SET content_fingerprint = '' WHERE id = ?",
            (first_id,),
        )

    reopened = BibleDatabase(path)
    assert reopened.translation_summary(first_id)["content_fingerprint"] == ""
    match = reopened.find_translation_by_fingerprint(first_fingerprint)
    assert match is not None and match["id"] == first_id
    assert reopened.translation_summary(first_id)["content_fingerprint"] == ""
    assert reopened.translation_fingerprint(first_id) == first_fingerprint
    assert reopened.translation_summary(first_id)["content_fingerprint"] == first_fingerprint

print("Bible content fingerprint contract tests passed.")
