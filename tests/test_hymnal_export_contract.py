from __future__ import annotations

import os
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit, QPushButton, QWidget

from chi_rho_studio import main_window
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.import_results import ImportResultStatus
from chi_rho_studio.package_help_markdown import PackageHelpText


ROOT = Path(__file__).resolve().parents[1]


def hymn(title: str, number: str, hymnal: str, lyric: str) -> dict:
    return {
        "title": title,
        "alternate_title": "",
        "author": "Test Author",
        "composer": "",
        "tune": "",
        "language": "English",
        "rights_status": "public-domain",
        "source": "",
        "attribution": "",
        "tags": "",
        "hymnal": hymnal,
        "number": number,
        "sections": [
            {
                "label": "Verse 1",
                "section_type": "verse",
                "text": lyric,
            }
        ],
    }


def build_source_db(path: Path) -> HymnDatabase:
    db = HymnDatabase(path)
    shared_id = db.save(
        hymn(
            "Amazing Grace",
            "41",
            "Hymnal ChiRho Studio",
            "Amazing grace lyric.",
        )
    )
    db._add_number_references(
        shared_id,
        {
            "number_references": [
                {
                    "hymnal": "Revival Praises (1907)",
                    "number": "2",
                }
            ]
        },
    )
    db.save(
        hymn(
            "Higher Ground",
            "10",
            "Revival Praises (1907)",
            "Higher ground lyric.",
        )
    )
    return db


def test_hymnal_discovery_and_selected_reference() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = build_source_db(Path(tmp) / "hymns.sqlite")
        assert db.list_hymnals() == [
            "Hymnal ChiRho Studio",
            "Revival Praises (1907)",
        ]
        revival = db.hymns_for_hymnal("Revival Praises (1907)")
        assert [(item["number"], item["title"]) for item in revival] == [
            ("2", "Amazing Grace"),
            ("10", "Higher Ground"),
        ]


def test_hymnal_package_export_and_round_trip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source_db = build_source_db(root / "source.sqlite")
        archive_path = root / "Revival Praises (1907).zip"

        assert source_db.export_hymnal_zip(
            "Revival Praises (1907)", archive_path
        ) == 2

        with zipfile.ZipFile(archive_path, "r") as archive:
            assert archive.namelist() == [
                "hymnal.md",
                "hymns/0001.md",
                "hymns/0002.md",
            ]
            manifest = archive.read("hymnal.md").decode("utf-8")
            assert "Format: Chi Rho Studio Hymnal" in manifest
            assert "Version: 1" in manifest
            assert "Title: Revival Praises" in manifest
            assert "Edition: 1907" in manifest
            assert "Language: English" in manifest
            assert "Rights: public-domain" in manifest

            amazing = archive.read("hymns/0001.md").decode("utf-8")
            assert "Title: Amazing Grace" in amazing
            assert "Hymn Number: 2" in amazing
            assert "\nHymnal:" not in amazing
            assert "\nNumber:" not in amazing
            assert "_hymnal_reference_id" not in amazing
            assert "hymn_id" not in amazing

        round_trip = HymnDatabase(root / "round-trip.sqlite")
        imported_ids, reused_ids, failures = round_trip.import_hymnal_zip(
            archive_path
        )
        assert len(imported_ids) == 2
        assert reused_ids == []
        assert failures == []

        imported = round_trip.hymns_for_hymnal("Revival Praises (1907)")
        assert [(item["number"], item["title"]) for item in imported] == [
            ("2", "Amazing Grace"),
            ("10", "Higher Ground"),
        ]
        assert imported[0]["sections"][0]["text"] == "Amazing grace lyric."
        assert imported[1]["sections"][0]["text"] == "Higher ground lyric."
        assert imported[0]["author"] == "Test Author"
        assert imported[0]["language"] == "English"
        assert imported[0]["rights_status"] == "public-domain"


def test_bulk_defaults_and_one_bad_hymn_do_not_abort() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive_path = root / "Hand Built.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr(
                "hymnal.md",
                """Title: Hand Built
Edition: 1907
Language: English
Rights: public-domain
Source: Test Source
""",
            )
            archive.writestr(
                "hymns/0001.md",
                """Title: Good Hymn
Page: 7

# Verse 1

Good lyric.
""",
            )
            archive.writestr(
                "hymns/0002.md",
                """Title: Missing Page

# Verse 1

Bad lyric.
""",
            )

        db = HymnDatabase(root / "target.sqlite")
        imported_ids, reused_ids, failures = db.import_hymnal_zip(archive_path)
        assert len(imported_ids) == 1
        assert reused_ids == []
        assert len(failures) == 1
        assert "hymns/0002.md" in failures[0]
        assert "Page" in failures[0]

        rows = db.hymns_for_hymnal("Hand Built (1907)")
        assert len(rows) == 1
        assert rows[0]["title"] == "Good Hymn"
        assert rows[0]["number"] == "7"
        assert rows[0]["language"] == "English"
        assert rows[0]["rights_status"] == "public-domain"
        assert rows[0]["source"] == "Test Source"


def test_bulk_import_reuses_semantic_match_and_adds_reference() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = HymnDatabase(root / "target.sqlite")
        existing_id = target.save(
            hymn(
                "Amazing Grace",
                "41",
                "Hymnal ChiRho Studio",
                "Amazing grace lyric.",
            )
        )

        package_db = build_source_db(root / "package.sqlite")
        archive_path = root / "Revival Praises (1907).zip"
        package_db.export_hymnal_zip("Revival Praises (1907)", archive_path)

        imported_ids, reused_ids, failures = target.import_hymnal_zip(archive_path)
        assert len(imported_ids) == 1
        assert reused_ids == [existing_id]
        assert failures == []

        revival = target.hymns_for_hymnal("Revival Praises (1907)")
        assert [(item["number"], item["title"]) for item in revival] == [
            ("2", "Amazing Grace"),
            ("10", "Higher Ground"),
        ]
        original = target.hymns_for_hymnal("Hymnal ChiRho Studio")
        assert [(item["number"], item["title"]) for item in original] == [
            ("41", "Amazing Grace"),
        ]


def test_human_authored_package_is_forgiving() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive_path = root / "human-made.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr(
                "My Hymnal/hymnal.md",
                "Title: Human Made\n"
                "Edition: 1907\n"
                "Language: English\n"
                "Rights: public-domain\n"
                "Source: Hand Typed\n",
            )
            archive.writestr(
                "My Hymnal/hymns/song-one.md",
                "Title: Human Hymn\n"
                "Hymnal: Something Old\n"
                "Hymn Number: 12\n"
                "Language:\n"
                "Rights:\n"
                "\n"
                "# Verse 1\n"
                "\n"
                "A human typed this lyric.\n",
            )

        db = HymnDatabase(root / "target.sqlite")
        imported_ids, reused_ids, failures = db.import_hymnal_zip(archive_path)
        assert len(imported_ids) == 1
        assert reused_ids == []
        assert failures == []

        rows = db.hymns_for_hymnal("Human Made (1907)")
        assert len(rows) == 1
        assert rows[0]["title"] == "Human Hymn"
        assert rows[0]["number"] == "12"
        assert rows[0]["hymnal"] == "Human Made (1907)"
        assert rows[0]["language"] == "English"
        assert rows[0]["rights_status"] == "public-domain"
        assert rows[0]["source"] == "Hand Typed"


def test_manifest_format_and_version_validation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, manifest, expected in (
            (
                "bad-format.zip",
                "Format: Other Hymnal\nVersion: 1\nTitle: Test\n",
                "Format",
            ),
            (
                "bad-version.zip",
                "Format: Chi Rho Studio Hymnal\nVersion: 99\nTitle: Test\n",
                "Version",
            ),
        ):
            archive_path = root / name
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("hymnal.md", manifest)
                archive.writestr(
                    "hymns/0001.md",
                    "Title: Test\nPage: 1\n\n# Verse 1\n\nLyric.\n",
                )
            db = HymnDatabase(root / f"{name}.sqlite")
            try:
                db.import_hymnal_zip(archive_path)
            except ValueError as error:
                assert expected in str(error)
            else:
                raise AssertionError("Unsupported Hymnal package was accepted.")



def test_hand_authored_hymnal_minimum() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        database = HymnDatabase(root / "hymns.sqlite")

        missing_language = root / "missing-language.zip"
        with zipfile.ZipFile(missing_language, "w") as archive:
            archive.writestr("hymnal.md", "Title: Revival Praises\n")
            archive.writestr(
                "hymns/0001.md",
                "Title: Amazing Grace\n"
                "Hymn Number: 42\n"
                "\n"
                "# Verse 1\n"
                "\n"
                "Amazing grace.\n",
            )

        try:
            database.import_hymnal_zip(missing_language)
        except ValueError as error:
            assert "Language" in str(error)
        else:
            raise AssertionError("hymnal.md without Language must fail.")

        minimal = root / "minimal.zip"
        with zipfile.ZipFile(minimal, "w") as archive:
            archive.writestr(
                "hymnal.md",
                "Title: Revival Praises\n"
                "Language: English\n",
            )
            archive.writestr(
                "hymns/anything.md",
                "Title: Amazing Grace\n"
                "Hymn Number: 42\n"
                "\n"
                "# Verse 1\n"
                "\n"
                "Amazing grace.\n",
            )

        imported, reused, failures = database.import_hymnal_zip(minimal)
        assert len(imported) == 1
        assert reused == []
        assert failures == []

        hymn = database.get(imported[0])
        assert hymn is not None
        assert hymn["title"] == "Amazing Grace"
        assert hymn["hymnal"] == "Revival Praises"
        assert hymn["number"] == "42"
        assert hymn["language"] == "English"



def test_hymnal_import_review_warnings() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        database = HymnDatabase(root / "hymns.sqlite")
        package = root / "warnings.zip"

        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr(
                "hymnal.md",
                "Title: Warning Test\n"
                "Language: English\n",
            )
            archive.writestr(
                "hymns/0001.md",
                "Title: Bare Repeat\n"
                "Hymn Number: 1\n"
                "\n"
                "# Verse 1\n"
                "\n"
                "First line.\n"
                "#>\n"
                "Last line.\n",
            )
            archive.writestr(
                "hymns/0002.md",
                "Title: Escaped Heading\n"
                "Hymn Number: 2\n"
                "\n"
                "# Verse 1\n"
                "\n"
                "First line.\n"
                "\\#Verse 3\n"
                "Last line.\n",
            )

        imported, reused, failures, warnings = database.import_hymnal_zip(
            package,
            include_warnings=True,
        )

        assert len(imported) == 2
        assert reused == []
        assert failures == []
        assert len(warnings) == 2
        assert any(
            "Bare Repeat" in warning and '"#>"' in warning
            for warning in warnings
        )
        assert any(
            "Escaped Heading" in warning
            and "escaped section heading" in warning
            for warning in warnings
        )

        imported_records: dict[str, dict] = {}
        for hymn_id in imported:
            record = database.get(hymn_id)
            assert record is not None
            imported_records[str(record["title"])] = record

        bare_full = imported_records["Bare Repeat"]
        assert all(
            line.strip() != "#>"
            for section in bare_full["sections"]
            for line in section["text"].splitlines()
        )

        escaped_full = imported_records["Escaped Heading"]
        assert any(
            "#Verse 3" in section["text"]
            for section in escaped_full["sections"]
        )

        legacy = database.import_hymnal_zip(package)
        assert len(legacy) == 3


def test_settings_action_contract() -> None:
    source = (ROOT / "chi_rho_studio/main_window.py").read_text(encoding="utf-8")
    assert 'self.translator.tr("hymns.export_hymnal", "Export Hymnal…")' in source
    assert "self._settings_export_hymnal" in source
    assert "_settings_import_hymn_folder" not in source
    assert "Import Folder…" not in source
    assert "include_warnings=True" in source
    assert "self.hymn_database.import_hymnal_zip(" in source
    assert "*.md *.txt *.xml *.chirho-hymnal *.zip" in source
    assert "CRS Hymnal archives (*.chirho-hymnal *.zip)" in source
    assert (
        "self.hymn_library_export_button.setEnabled("
        "bool(self._checked_settings_hymn_keys()))"
        in source
    )
    assert (
        "self.hymn_library_delete_button.setEnabled("
        "bool(self._checked_settings_hymn_keys()))"
        in source
    )


def test_import_failure_report_displays_bundled_example() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    example = ROOT / "examples" / "hymn_template.md"
    assert example.is_file()
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder)
        invalid = directory / "unreadable.md"
        invalid.write_bytes(b"\xff")
        for locale in ("en-US", "ru-RU"):
            translator = TranslationManager(ROOT / "locales", locale)
            status = ImportResultStatus(translator)
            class HymnImportOwner(QWidget):
                _show_hymn_import_examples = main_window.SettingsDialog._show_hymn_import_examples

            settings = HymnImportOwner()
            settings.translator = translator
            settings.hymn_library_status = status
            settings.hymn_database = HymnDatabase(directory / f"hymns-{locale}.sqlite")
            settings._refresh_settings_hymn_results = Mock()
            with patch.object(status, "show_details") as show_details:
                main_window.SettingsDialog._settings_import_hymn_paths(settings, [invalid])
                show_details.assert_called_once_with()
            dialog = status.create_details_dialog()
            try:
                report = dialog.findChild(QPlainTextEdit)
                assert report.isReadOnly()
                assert invalid.name in report.toPlainText()
                assert dialog.width() <= 760 and dialog.height() <= 500
                label = translator.tr("hymns.view_example", "View Example")
                button = next(button for button in dialog.findChildren(QPushButton)
                              if button.text() == label)
                rendered = []

                def examine(example_dialog):
                    viewer = example_dialog.findChild(PackageHelpText)
                    assert viewer is not None and viewer.isReadOnly()
                    open_url.assert_not_called()
                    folder_label = translator.tr("hymns.open_example_folder", "Open Example Folder")
                    open_folder = next(
                        button for button in example_dialog.findChildren(QPushButton)
                        if button.text() == folder_label
                    )
                    open_folder.click()
                    rendered.append(viewer.toPlainText())
                    return QDialog.DialogCode.Rejected

                with patch.object(QDialog, "exec", new=examine), \
                        patch.object(main_window.QDesktopServices, "openUrl") as open_url:
                    button.click()
                    assert len(rendered) == 1
                    assert "Title: Example Hymn" in rendered[0]
                    assert "# Verse 1" in rendered[0]
                    open_url.assert_called_once()
                    assert Path(open_url.call_args.args[0].toLocalFile()) == example.parent
            finally:
                dialog.close()
                status.close()
                settings.deleteLater()
    app.processEvents()


def main() -> None:
    test_hymnal_discovery_and_selected_reference()
    test_hymnal_package_export_and_round_trip()
    test_bulk_defaults_and_one_bad_hymn_do_not_abort()
    test_bulk_import_reuses_semantic_match_and_adds_reference()
    test_human_authored_package_is_forgiving()
    test_manifest_format_and_version_validation()
    test_hand_authored_hymnal_minimum()
    test_hymnal_import_review_warnings()
    test_settings_action_contract()
    test_import_failure_report_displays_bundled_example()
    print("Hymnal export/import contract tests passed.")


if __name__ == "__main__":
    main()
