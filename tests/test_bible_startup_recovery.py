"""Exercise startup and SQLite recovery in isolated workspaces."""

from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from chi_rho_studio import bible_schema, main_window
from chi_rho_studio.bible_schema import BibleSchemaError
from chi_rho_studio.bible_startup import show_bible_startup_error
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.i18n import ApplicationLanguage, TranslationManager
from chi_rho_studio.workspace import WorkspaceManager
from test_bible_verse_identity_storage import LEGACY_ROWS, LEGACY_SCHEMA


LOCALES = Path(__file__).resolve().parents[1] / "locales"


class BibleStartupRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="crs-bible-recovery-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.workspace = WorkspaceManager(self.root / "app")
        self.path = self.workspace.open().bibles_db
        connection = sqlite3.connect(self.path)
        self.addCleanup(connection.close)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript(LEGACY_SCHEMA)
        connection.execute(
            "INSERT INTO translations (id, abbreviation, name, content_fingerprint) "
            "VALUES (4, 'OLD', 'Legacy', 'stored-hash')",
        )
        connection.executemany("INSERT INTO verses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", LEGACY_ROWS)
        connection.commit()
        self.source_connection = connection

    def assert_legacy(self, path):
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT * FROM verses ORDER BY id").fetchall(), LEGACY_ROWS)
            self.assertEqual(db.execute("SELECT content_fingerprint FROM translations").fetchone()[0], "stored-hash")
            self.assertEqual(db.execute("PRAGMA quick_check").fetchall(), [("ok",)])
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='verses_new'").fetchone())

    def startup_failure(self, locale="en-US"):
        language = ApplicationLanguage(self.workspace.application_root)
        language.select(locale)
        startup_box = {}
        app = self.app

        # Restart the ordinary entry path with the real QApplication already
        # present in this test process. All affected app/Qt methods remain real.
        class AppFactory:
            instance = QApplication.instance

            def __new__(cls, _argv):
                return app

        def inspect_dialog(box):
            startup_box.update(title=box.windowTitle(), text=box.text(), mode=box.textFormat())
            return int(QMessageBox.StandardButton.Ok)

        with (
            patch.object(main_window, "QApplication", AppFactory),
            patch.object(main_window, "ApplicationLanguage", return_value=language),
            patch.object(main_window, "_open_startup_workspace", return_value=self.workspace),
            patch.object(main_window.MainWindow, "_start_output_server", autospec=True) as start_server,
            patch.object(main_window.MainWindow, "show_restored", autospec=True) as show_window,
            patch.object(QMessageBox, "exec", inspect_dialog),
        ):
            self.assertEqual(main_window.run(), 1)
            start_server.assert_not_called()
            show_window.assert_not_called()
        self.assertEqual(startup_box["mode"], Qt.TextFormat.PlainText)
        self.assertIn(str(self.path), startup_box["text"])
        self.assertEqual(language.requested_locale, locale)
        return startup_box

    def test_startup_before_backup_failure_localizes_and_confirms_prior_schema(self):
        with patch.object(WorkspaceManager, "_sqlite_backup", side_effect=OSError("disk full <details>")):
            box = self.startup_failure("ru-RU")
        self.assertEqual(box["title"], "Не удалось открыть базу данных Библии")
        self.assertIn("по-прежнему сообщает версию схемы", box["text"])
        self.assertIn("проверенная резервная копия недоступна", box["text"])
        self.assertIn("disk full <details>", box["text"])
        self.assertNotIn(".before-verse-identity-", box["text"])
        self.assertFalse(list(self.path.parent.glob("*.bak")))
        self.assert_legacy(self.path)

    def test_schema_validation_failure_occurs_before_backup(self):
        self.source_connection.execute("CREATE INDEX extra_idx ON verses(text)")
        self.source_connection.commit()
        with patch.object(WorkspaceManager, "_sqlite_backup") as create_backup:
            box = self.startup_failure()
        create_backup.assert_not_called()
        self.assertIn("Unexpected index on the legacy Bible verse table.", box["text"])
        self.assertIn("still reports its pre-migration schema version", box["text"])
        self.assertIn("No verified backup is available", box["text"])
        self.assert_legacy(self.path)

    def test_written_backup_with_different_rows_is_never_advertised(self):
        sqlite_backup = WorkspaceManager._sqlite_backup

        def change_snapshot(source, target):
            sqlite_backup(source, target)
            with closing(sqlite3.connect(target)) as db, db:
                db.execute("UPDATE verses SET text='different snapshot' WHERE id=11")

        with patch.object(WorkspaceManager, "_sqlite_backup", side_effect=change_snapshot):
            box = self.startup_failure()
        self.assertIn("No verified backup is available", box["text"])
        self.assertIn("Records in the Bible table verses differ from the backup.", box["text"])
        self.assertEqual(len(list(self.path.parent.glob("*.bak"))), 1)
        self.assert_legacy(self.path)

    def test_failed_table_swap_reports_verified_backup_and_retry_restores(self):
        self.assertGreater(self.path.with_name(self.path.name + "-wal").stat().st_size, 0)
        with patch.object(bible_schema, "create_verse_indexes", side_effect=sqlite3.OperationalError("interrupted after table swap")):
            box = self.startup_failure()
        verified_backup, = self.path.parent.glob("*.bak")
        before = hashlib.sha256(verified_backup.read_bytes()).hexdigest()
        self.assertIn(f"Verified pre-migration Bible backup: {verified_backup}", box["text"])
        self.assertIn("still reports its pre-migration schema version", box["text"])
        self.assertIn("interrupted after table swap", box["text"])
        self.assert_legacy(self.path)
        self.assert_legacy(verified_backup)
        self.source_connection.close()

        migrated = BibleDatabase(self.path)
        self.assertEqual(migrated.translation_fingerprint(4), "stored-hash")
        with closing(migrated.connect()) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], bible_schema.VERSE_SCHEMA_VERSION)
        recovery = self.path.with_name("recovery-stage.sqlite")
        WorkspaceManager._sqlite_backup(verified_backup, recovery)
        self.assert_legacy(recovery)

        preserved = self.root / "preserved-failed-database"
        preserved.mkdir()
        for suffix in ("", "-wal", "-shm", "-journal"):
            original = self.path.with_name(self.path.name + suffix)
            if original.exists():
                original.rename(preserved / original.name)
        recovery.rename(self.path)
        self.assert_legacy(self.path)
        self.assertEqual(BibleDatabase(self.path).translation_fingerprint(4), "stored-hash")
        self.assertEqual(hashlib.sha256(verified_backup.read_bytes()).hexdigest(), before)

    def test_unsupported_version_and_corrupt_database_report_unknown_schema(self):
        self.source_connection.execute("PRAGMA user_version=1000")
        self.source_connection.commit()
        unsupported = self.startup_failure()
        self.assertIn("Unsupported Bible database schema version 1000.", unsupported["text"])
        self.assertIn("could not confirm the previous schema state", unsupported["text"])
        self.assertIn("No verified backup is available", unsupported["text"])
        self.source_connection.close()
        self.path.write_bytes(b"this file is not a SQLite database")
        corrupt = self.startup_failure()
        self.assertIn("could not confirm the previous schema state", corrupt["text"])
        self.assertEqual(self.path.read_bytes(), b"this file is not a SQLite database")

    def test_dialog_falls_back_to_english_for_an_unavailable_application_locale(self):
        error = BibleSchemaError("test", path=self.path)
        translator = TranslationManager(LOCALES, "missing-locale")
        with patch.object(QMessageBox, "exec", lambda box: self.assertEqual(
            box.windowTitle(), "Bible Database Could Not Open",
        )):
            show_bible_startup_error(translator, error)


if __name__ == "__main__":
    unittest.main()
