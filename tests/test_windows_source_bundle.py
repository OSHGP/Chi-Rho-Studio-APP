import json
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from build_windows_source_bundle import FFMPEG_CONFIGURATION, stage, stage_release_source


class SourceBundleTests(unittest.TestCase):
    def test_exact_commit_and_tracked_source_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            root.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            (root / "app.py").write_text("print('source')\n")
            replacement = root / "packaging" / "release_licenses" / "SOURCE_AND_REPLACEMENT.md"
            replacement.parent.mkdir(parents=True)
            replacement.write_text(FFMPEG_CONFIGURATION + "\n")
            git("add", "app.py")
            git("add", "packaging/release_licenses/SOURCE_AND_REPLACEMENT.md")
            git("commit", "-qm", "fixture")
            commit = git("rev-parse", "HEAD")
            (root / "private-untracked.txt").write_text("do not package")
            with patch("build_windows_source_bundle.SOURCES", ()), patch("build_windows_source_bundle.RELEASE_SOURCES", ()):
                with self.assertRaisesRegex(ValueError, "does not match"):
                    stage(root, Path(temp) / "wrong", "0" * 40)
                output = stage(root, Path(temp) / "sources", commit)
            manifest = json.loads((output / "SOURCE-MANIFEST.json").read_text())
            self.assertEqual(manifest["application_commit"], commit)
            with zipfile.ZipFile(output / manifest["files"][0]["file"]) as archive:
                self.assertEqual({name for name in archive.namelist() if not name.endswith("/")},
                                 {"app.py", "packaging/release_licenses/SOURCE_AND_REPLACEMENT.md"})
            note = output / "FFMPEG_BUILD_CONFIG.txt"
            self.assertIn(FFMPEG_CONFIGURATION, note.read_text())
            self.assertEqual(manifest["files"][-1]["sha256"], hashlib.sha256(note.read_bytes()).hexdigest())

    def test_exported_release_source_omits_development_todo(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            root.mkdir()

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            (root / ".gitattributes").write_text(
                (Path(__file__).resolve().parents[1] / ".gitattributes").read_text())
            (root / "TODO.md").write_text("internal development checklist\n")
            (root / "app.py").write_text("print('source')\n")
            (root / "packaging").mkdir()
            (root / "packaging" / "build_windows_exe.py").write_text("# build script\n")
            replacement = root / "packaging" / "release_licenses" / "SOURCE_AND_REPLACEMENT.md"
            replacement.parent.mkdir()
            replacement.write_text(FFMPEG_CONFIGURATION + "\n")
            git("add", ".")
            git("commit", "-qm", "fixture")
            with patch("build_windows_source_bundle.SOURCES", ()), \
                 patch("build_windows_source_bundle.RELEASE_SOURCES", ()):
                output = stage(root, Path(temp) / "sources", git("rev-parse", "HEAD"))
            manifest = json.loads((output / "SOURCE-MANIFEST.json").read_text())
            with zipfile.ZipFile(output / manifest["files"][0]["file"]) as archive:
                names = set(archive.namelist())
            self.assertNotIn("TODO.md", names)
            self.assertTrue({"app.py", "packaging/build_windows_exe.py",
                             "packaging/release_licenses/SOURCE_AND_REPLACEMENT.md"} <= names)
            self.assertIn("export-ignore", manifest["files"][0]["source"])

    def test_release_source_requires_pinned_checksum_and_root(self):
        def archive(root):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w:gz") as tar:
                entry = tarfile.TarInfo(root)
                entry.type = tarfile.DIRTYPE
                tar.addfile(entry)
            return stream.getvalue()

        data = archive("ffmpeg-9.0.1")
        url = "https://example.invalid/ffmpeg-9.0.1.tar.gz"
        sha1 = hashlib.sha1(data).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            with patch("build_windows_source_bundle.urllib.request.urlopen", return_value=io.BytesIO(data)):
                entry = stage_release_source(destination, "ffmpeg-9.0.1.tar.gz", url, sha1, "ffmpeg-9.0.1")
            self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(entry["sha1"], sha1)
            with patch("build_windows_source_bundle.urllib.request.urlopen", return_value=io.BytesIO(data)):
                with self.assertRaisesRegex(ValueError, "checksum changed"):
                    stage_release_source(destination, "wrong.tar.gz", url, "0" * 40, "ffmpeg-9.0.1")
            self.assertFalse((destination / "wrong.tar.gz").exists())
            rejected_archives = []
            open_tar = tarfile.open
            unlink = Path.unlink

            def track_tar(*args, **kwargs):
                opened = open_tar(*args, **kwargs)
                rejected_archives.append(opened)
                return opened

            def unlink_after_close(path):
                self.assertEqual(len(rejected_archives), 1)
                self.assertTrue(rejected_archives[0].closed, "Rejected TAR must be closed before deletion")
                return unlink(path)

            with patch("build_windows_source_bundle.urllib.request.urlopen", return_value=io.BytesIO(data)), \
                 patch("build_windows_source_bundle.tarfile.open", side_effect=track_tar), \
                 patch.object(Path, "unlink", unlink_after_close):
                with self.assertRaisesRegex(ValueError, "root changed"):
                    stage_release_source(destination, "wrong.tar.gz", url, sha1, "different-root")
            self.assertFalse((destination / "wrong.tar.gz").exists())

    def test_stage_manifest_includes_pinned_release_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            root.mkdir()
            replacement = root / "packaging" / "release_licenses" / "SOURCE_AND_REPLACEMENT.md"
            replacement.parent.mkdir(parents=True)
            replacement.write_text(FFMPEG_CONFIGURATION + "\n")

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            git("add", ".")
            git("commit", "-qm", "fixture")

            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w:gz") as tar:
                entry = tarfile.TarInfo("ffmpeg-9.0.1")
                entry.type = tarfile.DIRTYPE
                tar.addfile(entry)
            data = stream.getvalue()
            release = ("ffmpeg-9.0.1.tar.gz", "https://example.invalid/ffmpeg.tar.gz",
                       hashlib.sha1(data).hexdigest(), "ffmpeg-9.0.1")
            with patch("build_windows_source_bundle.SOURCES", ()), \
                 patch("build_windows_source_bundle.RELEASE_SOURCES", (release,)), \
                 patch("build_windows_source_bundle.urllib.request.urlopen", return_value=io.BytesIO(data)):
                output = stage(root, Path(temp) / "sources", git("rev-parse", "HEAD"))
            manifest = json.loads((output / "SOURCE-MANIFEST.json").read_text())
            self.assertEqual(manifest["files"][1]["file"], release[0])
            self.assertEqual(manifest["files"][1]["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(manifest["files"][2]["file"], "FFMPEG_BUILD_CONFIG.txt")


if __name__ == "__main__":
    unittest.main()
