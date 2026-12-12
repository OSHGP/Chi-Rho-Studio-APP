from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from chi_rho_studio.media_thumbnails import media_thumbnail_cache_root
from chi_rho_studio.workspace import WorkspaceError, WorkspaceManager


class WorkspaceCopyTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(TemporaryDirectory())
        self.root = Path(temporary)
        self.manager = WorkspaceManager(self.root / "app")
        self.source = self.manager.open().root
        self.target = self.root / "target"

    @staticmethod
    def write(root, relative, data):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    @staticmethod
    def write_database(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE entries (value TEXT)")
            db.execute("INSERT INTO entries VALUES (?)", (value,))

    def test_copy_omits_only_exact_runtime_paths_from_both_passes(self):
        thumbnail_cache = media_thumbnail_cache_root(Path("thumbnails"))
        files = (
            Path("media") / "video.mp4",
            thumbnail_cache / "host" / "video.png",
            Path("thumbnails") / "guest" / "keep.png",
            Path("bibles") / "ebible_catalog.json",
            Path("session.json"),
            Path(".hidden"),
            Path("imports") / ".cef_runtime" / "keep",
            Path("media") / "album" / ".guest-session" / "keep",
        )
        for path in files:
            data = b"{}" if path.suffix == ".json" else path.as_posix().encode()
            self.write(self.source, path, data)
        host_databases = (
            Path("bibles") / "bibles.sqlite",
            Path("hymns") / "hymns.sqlite",
            Path("imports") / ".cef_runtime" / "keep.sqlite",
        )
        runtime_dirs = (
            Path(".cef_runtime"),
            Path("media") / ".guest-session",
            thumbnail_cache / "guest",
        )
        for path in host_databases:
            self.write_database(self.source / path, path.as_posix())
        for path in runtime_dirs:
            self.write(self.source, path / "runtime" / "artifact", b"Temporary")
            self.write_database(self.source / path / "runtime" / "temp.sqlite", "Temporary")

        self.target.mkdir()
        self.assertEqual(self.manager.copy_to(self.target), self.target)
        self.assertTrue(WorkspaceManager.is_workspace(self.target))
        for path in files:
            self.assertEqual((self.target / path).read_bytes(), (self.source / path).read_bytes())
        for path in host_databases:
            with closing(sqlite3.connect(self.target / path)) as db:
                self.assertEqual(db.execute("SELECT value FROM entries").fetchone(), (path.as_posix(),))
        for path in runtime_dirs:
            self.assertFalse((self.target / path).exists())
            self.assertTrue((self.source / path / "runtime" / "temp.sqlite").is_file())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX named pipe fixture")
    def test_copy_skips_cef_dangling_links_and_special_files(self):
        cache = self.source / ".cef_runtime" / "process-123" / "preview" / "cache"
        cache.mkdir(parents=True)
        lock = cache / "SingletonLock"
        cookie = cache / "SingletonCookie"
        socket_link = cache / "SingletonSocket"
        pipe = cache / "socket-fifo"
        lock.symlink_to("missing-host-123")
        cookie.symlink_to("missing-cookie")
        socket_link.symlink_to(pipe.name)
        os.mkfifo(pipe)

        self.manager.copy_to(self.target)

        self.assertFalse((self.target / ".cef_runtime").exists())
        self.assertEqual(lock.readlink(), Path("missing-host-123"))
        self.assertEqual(cookie.readlink(), Path("missing-cookie"))
        self.assertEqual(socket_link.readlink(), Path(pipe.name))
        self.assertTrue(pipe.is_fifo())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX named pipe fixture")
    def test_copy_file_error_preserves_source_and_removes_staging(self):
        self.write(self.source, "media/keep", b"Original media")
        pipe = self.source / "media" / "blocked"
        os.mkfifo(pipe)
        self.target.mkdir()
        location = self.manager.location_path.read_bytes()

        with self.assertRaises(shutil.Error) as error:
            self.manager.copy_to(self.target)

        self.assertIn(str(pipe), str(error.exception))
        self.assertEqual(list(self.root.glob(".target.copying-*")), [])
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertEqual((self.source / "media" / "keep").read_bytes(), b"Original media")
        self.assertTrue(pipe.is_fifo())
        self.assertTrue(WorkspaceManager.is_workspace(self.source))
        self.assertEqual(self.manager.location_path.read_bytes(), location)
        self.assertFalse(self.manager.pending_cleanup_path.exists())

    def test_copy_rejects_nonempty_destination_without_modifying_it(self):
        self.write(self.target, ".existing", b"Keep me")
        with self.assertRaisesRegex(WorkspaceError, "Choose an empty folder"):
            self.manager.copy_to(self.target)
        self.assertEqual((self.target / ".existing").read_bytes(), b"Keep me")
        self.assertEqual(list(self.root.glob(".target.copying-*")), [])

    def test_copy_activates_destination_without_removing_source(self):
        self.check_activation(move=False)

    def test_move_activates_destination_before_deferred_source_cleanup(self):
        self.check_activation(move=True)

    def check_activation(self, *, move):
        self.write(self.source, ".cef_runtime/frame.bin", b"Runtime")
        self.write(self.source, "media/keep", b"Persistent")
        prepared = self.manager.copy_to(self.target)
        self.manager.activate(prepared, move_source=self.source if move else None)
        self.assertTrue(self.source.is_dir())
        self.assertEqual(self.manager.pending_cleanup_path.exists(), move)
        reopened = WorkspaceManager(self.manager.application_root).open()
        self.assertEqual(reopened.root, self.target)
        self.assertEqual((reopened.media / "keep").read_bytes(), b"Persistent")
        self.assertFalse((reopened.root / ".cef_runtime").exists())
        self.assertEqual(self.source.exists(), not move)
        self.assertFalse(self.manager.pending_cleanup_path.exists())


if __name__ == "__main__":
    unittest.main()
