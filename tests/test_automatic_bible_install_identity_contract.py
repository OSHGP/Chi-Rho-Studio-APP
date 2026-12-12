from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.database import BibleDatabase, package_sha256


def make_catalog(
    catalog_id: str,
    source: Path,
    *,
    abbreviation: str = "KJV",
    name: str = "King James Version",
) -> dict:
    return {
        "id": catalog_id,
        "abbreviation": abbreviation,
        "name": name,
        "language": "English",
        "language_code": "eng",
        "direction": "ltr",
        "source": "Test Provider",
        "license": "Public Domain",
        "rights_status": "public_domain",
        "rights_url": "",
        "format": "USFM",
        "scope": "Test",
        "downloadable": True,
        "download_url": source.resolve().as_uri(),
        "sha256": package_sha256(source),
    }


with TemporaryDirectory(prefix="crs-auto-bible-") as temp_dir:
    root = Path(temp_dir)
    database = BibleDatabase(root / "bibles.sqlite3")

    first_source = root / "first.usfm"
    repacked_source = root / "repacked.usfm"
    different_source = root / "different.usfm"

    first_text = (
        "\\id GEN\n"
        "\\toc2 Genesis\n"
        "\\c 1\n"
        "\\p\n"
        "\\v 1 In the beginning God created the heaven and the earth.\n"
    )

    # Different bytes, same parsed Scripture content.
    repacked_text = first_text + "\n\n"

    different_text = (
        "\\id GEN\n"
        "\\toc2 Genesis\n"
        "\\c 1\n"
        "\\p\n"
        "\\v 1 This is deliberately different Scripture test content.\n"
    )

    first_source.write_text(first_text, encoding="utf-8")
    repacked_source.write_text(repacked_text, encoding="utf-8")
    different_source.write_text(different_text, encoding="utf-8")

    first_catalog = make_catalog(
        "test-kjv-original",
        first_source,
    )
    repacked_catalog = make_catalog(
        "test-kjv-repacked",
        repacked_source,
    )
    different_catalog = make_catalog(
        "test-kjv-different",
        different_source,
    )

    first_id = database.import_catalog_bible(first_catalog)
    first_info = database.translation_summary(first_id)

    assert first_info["abbreviation"] == "KJV"
    first_fingerprint = database.translation_fingerprint(first_id)

    # A mutable provider can republish the same downloadable resource while
    # the static CRS catalog still contains yesterday's package SHA and size.
    # Those stale package values must not block installation or make the
    # catalog forget that this Source ID is already represented.
    stale_catalog = dict(first_catalog)
    stale_catalog["sha256"] = "0" * 64
    stale_catalog["file_size"] = 1

    stale_id = database.import_catalog_bible(
        stale_catalog
    )
    assert stale_id == first_id
    assert (
        "test-kjv-original"
        in database.installed_catalog_entry_ids(
            [stale_catalog]
        )
    )
    assert (
        database.translation_fingerprint(first_id)
        == first_fingerprint
    )

    # Catalog SHA is now carried into metadata so preflight can distinguish
    # exact package identity from weaker visible/source metadata.
    metadata = database.catalog_metadata(first_catalog)
    assert metadata["package_checksum"] == first_catalog["sha256"]

    exact = database.find_install_conflict(metadata)
    assert exact is not None
    assert exact["kind"] == "exact"
    assert exact["matched_by"] == "checksum"
    assert int(exact["translation"]["id"]) == first_id

    # Different strong package identity must not be marked Installed merely
    # because abbreviation/name/language happen to be the same.
    assert (
        "test-kjv-different"
        not in database.installed_catalog_entry_ids(
            [different_catalog]
        )
    )

    # Harmless repack: package checksum differs, canonical content does not.
    assert (
        package_sha256(first_source)
        != package_sha256(repacked_source)
    )

    # Operator-facing aliases are not source identity and must survive a
    # catalog repack of identical Scripture.
    database.update_translation_display_identity(
        first_id,
        name="My King James Bible",
        abbreviation="KJVA",
    )

    repacked_id = database.import_catalog_bible(
        repacked_catalog
    )

    assert repacked_id == first_id
    assert len(database.translations()) == 1
    assert (
        database.translation_fingerprint(first_id)
        == first_fingerprint
    )

    repacked_info = database.translation_summary(first_id)
    assert repacked_info["name"] == "My King James Bible"
    assert repacked_info["abbreviation"] == "KJVA"
    assert (
        str(repacked_info["package_checksum"]).casefold()
        == package_sha256(repacked_source).casefold()
    )

    # After adopting the new package provenance, the current catalog entry
    # should be recognized as installed.
    assert (
        "test-kjv-repacked"
        in database.installed_catalog_entry_ids(
            [repacked_catalog]
        )
    )

    # Reset the visible alias for the independent abbreviation-conflict case
    # below. The repack assertions above already proved that an operator rename
    # survives identical-content reuse.
    database.update_translation_display_identity(
        first_id,
        name="King James Version",
        abbreviation="KJV",
    )

    # Genuine different content sharing KJV installs alongside rather than
    # replacing the permanent KJV.
    different_id = database.import_catalog_bible(
        different_catalog
    )

    assert different_id != first_id
    assert len(database.translations()) == 2

    first_after = database.translation_summary(first_id)
    different_after = database.translation_summary(different_id)

    assert first_after["abbreviation"] == "KJV"
    assert different_after["abbreviation"] == "KJV(1)"
    assert (
        database.translation_fingerprint(different_id)
        != first_fingerprint
    )

    # The first installed Bible was not overwritten.
    assert (
        database.translation_fingerprint(first_id)
        == first_fingerprint
    )

    assert (
        "test-kjv-different"
        in database.installed_catalog_entry_ids(
            [different_catalog]
        )
    )


project_root = Path(__file__).resolve().parents[1]
main_source = (
    project_root
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

install_start = main_source.index(
    "    def install_catalog_bible("
)
install_end = main_source.index(
    "    def import_manual_bible(",
    install_start,
)
install_block = main_source[install_start:install_end]

assert 'conflict.get("matched_by")' in install_block
assert '{"checksum", "content_fingerprint"}' in install_block

# Automatic abbreviation conflict must no longer offer destructive replacement.
assert "_prompt_abbreviation_conflict(" not in install_block
assert "_confirm_replace_existing_bible(" not in install_block

database_source = (
    project_root
    / "chi_rho_studio"
    / "database.py"
).read_text(encoding="utf-8")

assert "def find_translation_by_fingerprint(" in database_source
assert "def suggest_install_abbreviation(" in database_source
assert '"identity-stage.sqlite3"' in database_source
assert "Checking downloaded Bible identity" in database_source
assert "checksum_changed = bool(" in database_source
assert "size_changed = False" in database_source
assert "Downloaded package size differs from the catalog" in database_source
assert "checking Scripture content identity" in database_source

automatic_start = database_source.index(
    "    def import_catalog_bible("
)
automatic_end = database_source.index(
    "    @staticmethod\n    def catalog_metadata(",
    automatic_start,
)
automatic_block = database_source[
    automatic_start:automatic_end
]

assert (
    "failed SHA-256 verification"
    not in automatic_block
)

print("Automatic Bible install identity contract tests passed.")
