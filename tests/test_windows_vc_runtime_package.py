"""Guard the exact ten-file VC++ runtime exclusion from Windows candidates."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from windows_vc_runtime_filter import EXPECTED_SHA256, exclude_bundled_vc_runtime


class VcRuntimePackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.package = Path(self.temp.name) / "candidate"
        self.expected = {}
        for relative in EXPECTED_SHA256:
            path = self.package / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            value = relative.encode("utf-8")
            path.write_bytes(value)
            self.expected[relative] = hashlib.sha256(value).hexdigest()
        (self.package / "ChiRhoStudio.exe").write_bytes(b"untouched")
        cef = self.package / "cef_custom_html_runtime" / "stage-windows" / "dxcompiler.dll"
        cef.parent.mkdir(parents=True)
        cef.write_bytes(b"CEF remains")

    def test_exact_inventory_is_removed_and_cef_remains(self):
        self.assertEqual(set(exclude_bundled_vc_runtime(
            self.package, expected_hashes=self.expected)), set(EXPECTED_SHA256))
        self.assertTrue(all(not (self.package / relative).exists() for relative in EXPECTED_SHA256))
        self.assertEqual((self.package / "ChiRhoStudio.exe").read_bytes(), b"untouched")
        self.assertEqual((self.package / "cef_custom_html_runtime" / "stage-windows" /
                          "dxcompiler.dll").read_bytes(), b"CEF remains")

    def test_changed_bytes_prevent_all_removals(self):
        changed = next(iter(EXPECTED_SHA256))
        (self.package / changed).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "runtime bytes changed"):
            exclude_bundled_vc_runtime(self.package, expected_hashes=self.expected)
        self.assertTrue(all((self.package / relative).exists() for relative in EXPECTED_SHA256))

    def test_extra_or_missing_copy_prevents_all_removals(self):
        extra = self.package / "cef_custom_html_runtime" / "stage-windows" / "MSVCP140.dll"
        extra.write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "runtime inventory changed"):
            exclude_bundled_vc_runtime(self.package, expected_hashes=self.expected)
        extra.unlink()
        missing = next(iter(EXPECTED_SHA256))
        (self.package / missing).unlink()
        with self.assertRaisesRegex(ValueError, "runtime inventory changed"):
            exclude_bundled_vc_runtime(self.package, expected_hashes=self.expected)
        self.assertTrue(all((self.package / relative).exists() for relative in EXPECTED_SHA256
                            if relative != missing))


if __name__ == "__main__":
    unittest.main()
