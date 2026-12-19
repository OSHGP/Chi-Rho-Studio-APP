from __future__ import annotations

from contextlib import closing
import tempfile
from pathlib import Path

from chi_rho_studio.hymn_database import HymnDatabase


BASE = """Title: Same Hymn
Author: Test Author
Composer: Test Composer
Tune: TEST TUNE
Language: English
Hymnal: First Hymnal
Number: 10

# Verse 1

First lyric line.

# Chorus

Chorus line.
"""


def test_exact_identity_reuses_existing_hymn() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = HymnDatabase(root / "hymns.sqlite")
        first = root / "first.md"
        second = root / "second.txt"
        first.write_text(BASE, encoding="utf-8")
        second.write_text(BASE, encoding="utf-8")

        first_id, first_created = db.import_file_deduplicated(first)
        second_id, second_created = db.import_file_deduplicated(second)

        assert first_created is True
        assert second_created is False
        assert second_id == first_id
        assert len(db.search()) == 1


def test_hymnal_page_metadata_does_not_duplicate_identity() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = HymnDatabase(root / "hymns.sqlite")
        first = root / "first.md"
        second = root / "second.txt"
        first.write_text(BASE, encoding="utf-8")
        second.write_text(
            BASE.replace("First Hymnal", "Second Hymnal").replace(
                "Number: 10", "Number: 200"
            ),
            encoding="utf-8",
        )

        hymn_id, created = db.import_file_deduplicated(first)
        reused_id, reused_created = db.import_file_deduplicated(second)

        assert created is True
        assert reused_created is False
        assert reused_id == hymn_id
        with closing(db.connect()) as connection:
            rows = connection.execute(
                """SELECT hymnal, number
                   FROM hymn_numbers
                   WHERE hymn_id = ?
                   ORDER BY id""",
                (hymn_id,),
            ).fetchall()
        assert [(row["hymnal"], row["number"]) for row in rows] == [
            ("First Hymnal", "10"),
            ("Second Hymnal", "200"),
        ]


def test_changed_lyrics_install_alongside() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = HymnDatabase(root / "hymns.sqlite")
        first = root / "first.md"
        changed = root / "changed.txt"
        first.write_text(BASE, encoding="utf-8")
        changed.write_text(
            BASE.replace("First lyric line.", "A genuinely different lyric line."),
            encoding="utf-8",
        )

        first_id, first_created = db.import_file_deduplicated(first)
        changed_id, changed_created = db.import_file_deduplicated(changed)

        assert first_created is True
        assert changed_created is True
        assert changed_id != first_id
        assert len(db.search()) == 2


def test_unsupported_extension_is_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = HymnDatabase(root / "hymns.sqlite")
        csv = root / "future-format.csv"
        csv.write_text("title,lyrics\nExample,Example", encoding="utf-8")
        try:
            db.import_file_deduplicated(csv)
        except ValueError as error:
            assert "Unsupported hymn file format" in str(error)
        else:
            raise AssertionError("Expected unsupported extension to fail.")


def test_settings_import_pipeline_contract() -> None:
    source = Path("chi_rho_studio/main_window.py").read_text(encoding="utf-8")

    # Settings uses one multi-file picker for individual Hymn files and
    # CRS Hymnal ZIP packages. Folder import was intentionally removed.
    assert 'self.translator.tr("hymns.import_files", "Import Files…")' in source
    assert "def _settings_import_hymn_paths(self, paths: list[Path]) -> None:" in source
    assert "def _settings_import_hymn_files(self) -> None:" in source
    assert "_settings_import_hymn_folder" not in source
    assert "Import Folder…" not in source

    # Individual CRS/OpenLyrics files use the generic normalized importer;
    # Hymnal ZIP packages use the dedicated package importer.
    assert "self.hymn_database.import_file_deduplicated(" in source
    assert "import_aliases=self.translator.hymn_import_aliases()" in source
    assert 'is_hymnal = path.suffix.casefold() in {".chirho-hymnal", ".zip"}' in source
    assert "if is_hymnal:" in source
    assert "self.hymn_database.import_hymnal_zip(" in source
    assert "include_warnings=True" in source

    assert '"hymns.import_file_types"' in source
    assert "*.md *.txt *.xml *.chirho-hymnal *.zip" in source
    assert "CRS Hymnal archives (*.chirho-hymnal *.zip)" in source

    assert "_settings_import_hymn_markdown" not in source
    assert '"hymns.import_markdown"' not in source


def main() -> None:
    test_exact_identity_reuses_existing_hymn()
    test_hymnal_page_metadata_does_not_duplicate_identity()
    test_changed_lyrics_install_alongside()
    test_unsupported_extension_is_rejected()
    test_settings_import_pipeline_contract()
    print("Hymn import pipeline contract tests passed.")


if __name__ == "__main__":
    main()
