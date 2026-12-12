"""Guard the narrow Windows packaging exclusion for Qt Virtual Keyboard."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from virtual_keyboard_filter import (
    VIRTUAL_KEYBOARD_FILES, _check_source, exclude_unused_virtual_keyboard,
)


class FakePE:
    imported_by: set[str] = set()

    def __init__(self, path: str, *, fast_load: bool):
        assert fast_load
        self.path = Path(path)
        self.DIRECTORY_ENTRY_IMPORT = []
        self.DIRECTORY_ENTRY_DELAY_IMPORT = []

    def parse_data_directories(self, *, directories):
        assert directories == [1, 13]
        if self.path.name in self.imported_by:
            self.DIRECTORY_ENTRY_IMPORT = [
                SimpleNamespace(dll=b"Qt6VirtualKeyboard.dll")
            ]

    def close(self):
        pass


FAKE_PEFILE = SimpleNamespace(
    PE=FakePE,
    DIRECTORY_ENTRY={
        "IMAGE_DIRECTORY_ENTRY_IMPORT": 1,
        "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT": 13,
    },
)


class VirtualKeyboardPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "chi_rho_studio").mkdir()
        (self.source / "app.py").write_text("print('CRS')\n")
        self.package = self.root / "package"
        self.package.mkdir()
        (self.package / "ChiRhoStudio.exe").write_bytes(b"MZ")
        FakePE.imported_by = set()

    def add_pair(self):
        for rel in VIRTUAL_KEYBOARD_FILES:
            path = self.package / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"MZ")

    def test_unused_pair_is_removed_and_other_binaries_remain(self):
        self.add_pair()
        retained = self.package / "_internal" / "PySide6" / "Qt6Gui.dll"
        retained.write_bytes(b"MZ")
        removed = exclude_unused_virtual_keyboard(
            self.package, self.source, pefile_module=FAKE_PEFILE)
        self.assertEqual(removed, sorted(VIRTUAL_KEYBOARD_FILES))
        self.assertTrue(retained.is_file())
        self.assertTrue((self.package / "ChiRhoStudio.exe").is_file())
        self.assertTrue(all(not (self.package / rel).exists()
                            for rel in VIRTUAL_KEYBOARD_FILES))

    def test_native_dependency_prevents_removal(self):
        self.add_pair()
        importer = self.package / "_internal" / "PySide6" / "Qt6Gui.dll"
        importer.write_bytes(b"MZ")
        FakePE.imported_by = {"Qt6Gui.dll"}
        with self.assertRaisesRegex(RuntimeError, "Native binary requires"):
            exclude_unused_virtual_keyboard(
                self.package, self.source, pefile_module=FAKE_PEFILE)
        self.assertTrue(all((self.package / rel).exists()
                            for rel in VIRTUAL_KEYBOARD_FILES))

    def test_source_reference_or_unexpected_member_prevents_removal(self):
        self.add_pair()
        (self.source / "app.py").write_text("import PySide6.QtVirtualKeyboard\n")
        with self.assertRaisesRegex(RuntimeError, "source now references"):
            exclude_unused_virtual_keyboard(
                self.package, self.source, pefile_module=FAKE_PEFILE)
        (self.source / "app.py").write_text("print('CRS')\n")
        extra = self.package / "_internal" / "PySide6" / "QtVirtualKeyboard.pyd"
        extra.write_bytes(b"MZ")
        with self.assertRaisesRegex(RuntimeError, "Unexpected"):
            exclude_unused_virtual_keyboard(
                self.package, self.source, pefile_module=FAKE_PEFILE)

    def test_current_crs_sources_do_not_reference_module(self):
        root = Path(__file__).resolve().parents[1]
        if not (root / "chi_rho_studio").is_dir():
            self.skipTest("source tree unavailable")
        _check_source(root)


if __name__ == "__main__":
    unittest.main()
