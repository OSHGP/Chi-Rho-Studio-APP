"""Library operations close owned connections after commit or rollback."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.service_plans import _packaged_bible_payload
from chi_rho_studio.workspace import WorkspaceManager

class TrackingConnection(sqlite3.Connection):
    fail_sections=False
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self.closed=False
    def close(self):
        self.closed=True; super().close()
    def execute(self,sql,*args,**kwargs):
        if self.fail_sections and 'INSERT INTO hymn_sections' in sql:
            raise sqlite3.OperationalError('Injected section insert failure')
        return super().execute(sql,*args,**kwargs)

class LibraryConnectionLifetime(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.created=[];connect=sqlite3.connect
        def tracked(*args,**kwargs):
            kwargs['factory']=TrackingConnection
            connection=connect(*args,**kwargs);self.created.append(connection)
            return connection
        patcher=patch.object(sqlite3,'connect',tracked);patcher.start();self.addCleanup(patcher.stop)
        self.addCleanup(self.close_remaining)
        self.addCleanup(setattr,TrackingConnection,'fail_sections',False)
    def close_remaining(self):
        for connection in self.created:
            if not connection.closed: connection.close()
    def assert_closed(self):
        self.assertTrue(self.created)
        self.assertTrue(all(connection.closed for connection in self.created))
    def test_bible_rows_remain_usable_after_connections_close(self):
        database=BibleDatabase(Path(self.temp.name)/'bibles.sqlite');self.assert_closed()
        with closing(database.connect()) as connection, connection:
            connection.execute("INSERT INTO translations (id,abbreviation,name) VALUES (1,'TEST','Test')")
            connection.execute("INSERT INTO verses (translation_id,book_code,book_name,book_order,chapter,verse,verse_label,text,source_position) VALUES (1,'MAT','Matthew',40,1,1,'1','Verse text',1)")
        rows=database.translations();book=database.book(1,'MAT')
        self.assertEqual(rows[0]['abbreviation'],'TEST');self.assertEqual(book['book_name'],'Matthew')
        database.translation_fingerprint(1,refresh=True)
        self.assertEqual(database.translation_id('TEST'),1)
        database.remove_translation(1);self.assertEqual(database.translations(),[])
        self.assert_closed()
        with self.assertRaises(KeyError):database.translation_summary(1)
        self.assert_closed()
    def test_hymn_edits_commit_and_failed_edit_rolls_back_then_closes(self):
        database=HymnDatabase(Path(self.temp.name)/'hymns.sqlite');self.assert_closed()
        hymn={'title':'Original','language':'English','sections':[{'label':'Verse','text':'Original words'}]}
        identifier=database.save(hymn);self.assert_closed()
        saved=database.get(identifier);self.assertEqual(saved['title'],'Original');self.assert_closed()
        TrackingConnection.fail_sections=True
        with self.assertRaises(sqlite3.OperationalError):database.save({**hymn,'title':'Failed edit'},identifier)
        self.assert_closed();TrackingConnection.fail_sections=False
        saved=database.get(identifier)
        self.assertEqual(saved['title'],'Original');self.assertEqual(saved['sections'][0]['text'],'Original words')
        database.save({**hymn,'title':'Saved edit'},identifier)
        self.assertEqual(database.get(identifier)['title'],'Saved edit');self.assert_closed()

    def test_packaged_bible_payload_materializes_rows_and_closes_connection(self):
        database = BibleDatabase(Path(self.temp.name) / "bibles.sqlite")
        translation = database.replace_translation(
            {"abbreviation": "TEST", "name": "Test"},
            [("MAT", "Matthew", 40, 1, 1, "1", "Verse text", 0)],
        )

        payload = _packaged_bible_payload(database, translation)

        self.assert_closed()
        self.assertEqual(payload["metadata"]["abbreviation"], "TEST")
        self.assertNotIn("id", payload["metadata"])
        self.assertEqual(payload["verses"], [["MAT", "Matthew", 40, 1, 1, "1", "Verse text", 0]])

    def test_packaged_bible_payload_closes_connection_for_missing_translation(self):
        database = BibleDatabase(Path(self.temp.name) / "bibles.sqlite")

        with self.assertRaises(KeyError) as error:
            _packaged_bible_payload(database, 123)

        self.assertEqual(error.exception.args, (123,))
        self.assert_closed()

    def test_workspace_checkpoint_closes_connections_and_continues_after_sqlite_error(self):
        root = Path(self.temp.name)
        invalid = root / "invalid.sqlite"
        invalid.write_bytes(b"Not a database")
        valid = BibleDatabase(root / "bibles.sqlite").path
        manager = SimpleNamespace(root=SimpleNamespace(rglob=lambda _: (invalid, valid)))
        checkpoint_sql = "PRAGMA wal_checkpoint(FULL)"
        before = len(self.created)

        with patch.object(
            TrackingConnection, "execute", autospec=True, side_effect=TrackingConnection.execute,
        ) as execute:
            WorkspaceManager.checkpoint(manager)

        invalid_db, valid_db = self.created[before:]
        self.assertEqual(execute.call_args_list, [
            call(invalid_db, checkpoint_sql),
            call(valid_db, checkpoint_sql),
        ])
        self.assert_closed()

    def workspace_with_bible(self):
        application = Path(self.temp.name) / "app"
        application.mkdir()
        manager = WorkspaceManager(application)
        paths = manager.open()
        database = BibleDatabase(paths.bibles_db)
        database.replace_translation(
            {"abbreviation": "TEST", "name": "Test"},
            [("MAT", "Matthew", 40, 1, 1, "1", "Verse text", 0)],
        )
        return manager, paths.bibles_db.relative_to(paths.root)

    def test_workspace_copy_backs_up_data_and_closes_both_connections(self):
        manager, database_path = self.workspace_with_bible()
        target = Path(self.temp.name) / "copy"
        before = len(self.created)

        self.assertEqual(manager.copy_to(target), target)

        self.assertEqual(len(self.created) - before, 2)
        self.assert_closed()
        copied = BibleDatabase(target / database_path)
        self.assertEqual(copied.translation_by_abbreviation("TEST")["name"], "Test")

    def test_workspace_copy_backup_error_closes_connections_and_cleans_staging(self):
        manager, _ = self.workspace_with_bible()
        target = Path(self.temp.name) / "copy"
        before = len(self.created)
        failure = sqlite3.OperationalError("Injected backup failure")

        with patch.object(TrackingConnection, "backup", side_effect=failure):
            with self.assertRaises(sqlite3.OperationalError) as error:
                manager.copy_to(target)

        self.assertIs(error.exception, failure)
        self.assertFalse(target.exists())
        self.assertEqual(list(target.parent.glob(".copy.copying-*")), [])
        self.assertEqual(len(self.created) - before, 2)
        self.assert_closed()

    def test_workspace_backup_closes_source_if_destination_cannot_open(self):
        root = Path(self.temp.name)
        source = BibleDatabase(root / "bibles.sqlite").path
        target = root / "directory"
        target.mkdir()
        before = len(self.created)

        with self.assertRaises(sqlite3.OperationalError):
            WorkspaceManager._sqlite_backup(source, target)

        self.assertEqual(len(self.created) - before, 1)
        self.assert_closed()

if __name__=='__main__':unittest.main()
