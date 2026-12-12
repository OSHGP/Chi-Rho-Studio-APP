from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from windows_ucrt_filter import UCRT_DLLS, exclude_unused_ucrt


class WindowsUcrtPackageTests(unittest.TestCase):
    def test_empty_local_inventory_is_never_collected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            internal = package / "_internal"
            internal.mkdir()
            (internal / "VCRUNTIME140.dll").write_bytes(b"keep")
            self.assertEqual(exclude_unused_ucrt(package), {
                "removed": [], "never_collected": list(UCRT_DLLS),
            })
            self.assertEqual((internal / "VCRUNTIME140.dll").read_bytes(), b"keep")

    def test_only_fixed_app_local_ucrt_inventory_is_removed(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            internal = package / "_internal"
            internal.mkdir()
            for name in UCRT_DLLS:
                (internal / name).write_bytes(b"Windows UCRT copy")
            (internal / "VCRUNTIME140.dll").write_bytes(b"keep")
            self.assertEqual(exclude_unused_ucrt(package), {
                "removed": list(UCRT_DLLS), "never_collected": [],
            })
            self.assertFalse(any((internal / name).exists() for name in UCRT_DLLS))
            self.assertEqual((internal / "VCRUNTIME140.dll").read_bytes(), b"keep")

    def test_changed_inventory_is_rejected_before_removal(self):
        with tempfile.TemporaryDirectory() as temp:
            internal = Path(temp) / "_internal"
            internal.mkdir()
            for name in UCRT_DLLS:
                (internal / name).write_bytes(b"keep")
            (internal / UCRT_DLLS[0]).unlink()
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                exclude_unused_ucrt(Path(temp))
            self.assertTrue((internal / UCRT_DLLS[1]).exists())
            (internal / UCRT_DLLS[0]).write_bytes(b"keep")
            (internal / "api-ms-win-unexpected.dll").write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                exclude_unused_ucrt(Path(temp))
            self.assertTrue((internal / UCRT_DLLS[0]).exists())

    def test_unexpected_misplaced_and_wrong_type_fail_closed(self):
        for relative, kind in (
            ("_internal/ucrtbased.dll", "file"),
            ("_internal/api-ms-win-other.dll", "file"),
            ("api-ms-win-crt-stdio-l1-1-0.dll", "file"),
            ("_internal/subdir/ucrtbase.dll", "file"),
            ("_internal/ucrtbase.dll", "directory"),
            ("_internal/ucrtbase.dll", "symlink"),
        ):
            with self.subTest(relative=relative, kind=kind), tempfile.TemporaryDirectory() as temp:
                package = Path(temp)
                internal = package / "_internal"
                internal.mkdir()
                path = package / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                if kind == "directory":
                    path.mkdir()
                elif kind == "symlink":
                    try:
                        path.symlink_to(package / "missing.dll")
                    except (OSError, NotImplementedError):
                        # Windows users may lack symlink creation privilege.
                        continue
                else:
                    path.write_bytes(b"keep")
                with self.assertRaisesRegex(ValueError, "inventory changed"):
                    exclude_unused_ucrt(package)
                self.assertTrue(path.exists() or path.is_symlink())

    def test_duplicate_in_nested_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            internal = package / "_internal"
            internal.mkdir()
            for name in UCRT_DLLS:
                (internal / name).write_bytes(b"keep")
            nested = internal / "nested"
            nested.mkdir()
            duplicate = nested / UCRT_DLLS[0]
            duplicate.write_bytes(b"duplicate")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                exclude_unused_ucrt(package)
            self.assertEqual((internal / UCRT_DLLS[0]).read_bytes(), b"keep")
            self.assertEqual(duplicate.read_bytes(), b"duplicate")

    def test_case_variant_of_historical_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            internal = package / "_internal"
            internal.mkdir()
            for name in UCRT_DLLS:
                (internal / (name.upper() if name == UCRT_DLLS[0] else name)).write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                exclude_unused_ucrt(package)
            self.assertEqual(len(list(internal.iterdir())), 43)

    def test_case_variant_duplicate_is_rejected_where_names_are_distinct(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            internal = package / "_internal"
            internal.mkdir()
            for name in UCRT_DLLS:
                (internal / name).write_bytes(b"keep")
            duplicate = internal / UCRT_DLLS[0].upper()
            try:
                with duplicate.open("xb") as stream:
                    stream.write(b"duplicate")
            except FileExistsError:
                self.assertEqual((internal / UCRT_DLLS[0]).read_bytes(), b"keep")
                self.skipTest("Filesystem aliases case variants")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                exclude_unused_ucrt(package)
            self.assertEqual((internal / UCRT_DLLS[0]).read_bytes(), b"keep")
            self.assertEqual(duplicate.read_bytes(), b"duplicate")

    def test_symlinked_internal_folder_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp)
            target = package / "elsewhere"
            target.mkdir()
            try:
                (package / "_internal").symlink_to(target, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable on this Windows account")
            with self.assertRaisesRegex(ValueError, "symlinked directory"):
                exclude_unused_ucrt(package)

    def assert_junction_is_not_opened(self, package, junction):
        iterdir = Path.iterdir

        def checked_iterdir(directory):
            self.assertNotEqual(directory, junction, "Attempted to traverse a junction")
            return iterdir(directory)

        with patch.object(Path, "iterdir", checked_iterdir):
            with self.assertRaisesRegex(ValueError, "directory junction"):
                exclude_unused_ucrt(package)

    def test_junction_guard_rejects_root_internal_and_nested_before_traversal(self):
        for relative in (".", "_internal", "_internal/nested"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temp:
                package = Path(temp)
                junction = package / relative
                internal = package / "_internal"
                internal.mkdir()
                junction.mkdir(exist_ok=True)
                for name in UCRT_DLLS:
                    (internal / name).write_bytes(b"keep")
                with patch.object(Path, "is_junction", lambda path: path == junction):
                    self.assert_junction_is_not_opened(package, junction)
                self.assertEqual({p.name for p in internal.iterdir() if p.is_file()}, set(UCRT_DLLS))

    @unittest.skipUnless(sys.platform == "win32", "Requires Windows directory junctions")
    def test_real_windows_junctions_are_rejected(self):
        for relative in ("candidate", "candidate/_internal", "candidate/_internal/nested"):
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                package = root / "candidate"
                junction = root / relative
                target = root / "target"
                target.mkdir()
                junction.parent.mkdir(parents=True, exist_ok=True)
                internal = package / "_internal"
                if junction == package:
                    internal = target / "_internal"
                    internal.mkdir()
                elif junction == internal:
                    internal = target
                for name in UCRT_DLLS:
                    (internal / name).write_bytes(b"keep")
                sentinel = target / "sentinel.txt"
                sentinel.write_bytes(b"outside the package")
                subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J",
                                str(junction.relative_to(root)), "target"],
                               cwd=root, check=True, capture_output=True)
                try:
                    self.assertTrue(junction.is_junction())
                    self.assert_junction_is_not_opened(package, junction)
                    self.assertTrue(all((internal / name).is_file() for name in UCRT_DLLS))
                    self.assertEqual(sentinel.read_bytes(), b"outside the package")
                finally:
                    junction.rmdir()


if __name__ == "__main__":
    unittest.main()
