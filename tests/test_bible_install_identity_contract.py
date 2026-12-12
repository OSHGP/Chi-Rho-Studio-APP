from contextlib import closing
from pathlib import Path
import tempfile

from chi_rho_studio.database import BibleDatabase


def verse_rows(text: str):
    return [
        (
            "GEN",
            "Genesis",
            1,
            1,
            1,
            "1",
            text,
            1,
        )
    ]


with tempfile.TemporaryDirectory(prefix="chi-rho-bible-identity-") as directory:
    db = BibleDatabase(Path(directory) / "bibles.sqlite")

    installed = {
        "abbreviation": "KJV",
        "name": "King James Version",
        "language": "English",
        "source_id": "eng-kjv2006",
        "source_format": "USFM",
        "package_checksum": "a" * 64,
    }

    db.replace_translation(
        installed,
        verse_rows("Installed KJV test verse."),
    )

    # The exact same package must be recognized as already installed.
    exact = dict(installed)
    conflict = db.find_install_conflict(
        exact,
        exact["package_checksum"],
    )
    assert conflict is not None
    assert conflict["kind"] == "exact"
    assert conflict["matched_by"] == "checksum"

    # Same visible initials/name, but a different eBible source and checksum,
    # is NOT the same Bible. This models eng-kjv2006 vs eng-kjv.
    eighty_book_kjv = {
        "abbreviation": "KJV",
        "name": "King James Version",
        "language": "English",
        "source_id": "eng-kjv",
        "source_format": "USFM",
        "package_checksum": "b" * 64,
    }

    conflict = db.find_install_conflict(
        eighty_book_kjv,
        eighty_book_kjv["package_checksum"],
    )
    assert conflict is not None
    assert conflict["kind"] == "abbreviation_conflict"

    # Same source ID but a different known package checksum is also not an
    # exact copy. It may be a different revision of that source.
    revised_package = dict(installed)
    revised_package["package_checksum"] = "c" * 64

    conflict = db.find_install_conflict(
        revised_package,
        revised_package["package_checksum"],
    )
    assert conflict is not None
    assert conflict["kind"] == "abbreviation_conflict"

    # Older/manual entries may not have strong source identity metadata.
    # Preserve the historic abbreviation/name/language fallback for those.
    with closing(db.connect()) as connection, connection:
        connection.execute(
            """
            UPDATE translations
               SET source_id = '',
                   package_checksum = ''
             WHERE abbreviation = 'KJV'
            """
        )

    legacy_incoming = {
        "abbreviation": "KJV",
        "name": "King James Version",
        "language": "English",
        "source_id": "",
        "package_checksum": "",
    }

    conflict = db.find_install_conflict(legacy_incoming)
    assert conflict is not None
    assert conflict["kind"] == "exact"
    assert conflict["matched_by"] == "abbreviation"

print("Bible install identity contract tests passed.")
