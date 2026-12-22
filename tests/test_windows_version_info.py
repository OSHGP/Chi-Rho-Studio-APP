"""Validate the Windows version mapping and reject missing metadata."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))
import windows_version_info as resource


class WindowsVersionInfoTests(unittest.TestCase):
    def make_info(self, version, channel="beta", **extra):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.json"
            path.write_text(json.dumps({
                "name": "Chi Rho Studio", "version": version,
                "channel": channel, "build_date": "2026-12-22", **extra,
            }), encoding="utf-8")
            return resource.metadata(path)

    def test_beta_resource(self):
        info = self.make_info("0.16.0-b.3")
        self.assertEqual(info["numeric"], (0, 16, 0, 3))
        self.assertTrue(info["prerelease"])
        self.assertEqual(info["strings"]["ProductVersion"], "0.16.0-b.3")
        self.assertEqual(info["strings"]["CompanyName"], "OSHGP")
        tree = ast.parse(resource.render_resource(info), mode="eval")
        self.assertEqual(tree.body.func.id, "VSVersionInfo")
        fixed = next(k.value for k in tree.body.keywords if k.arg == "ffi")
        self.assertEqual(ast.literal_eval(next(k.value for k in fixed.keywords if k.arg == "flags")), 2)
        self.assertIn("StringTable('040904b0'", resource.render_resource(info))
        self.assertIn("VarStruct('Translation', [1033, 1200])", resource.render_resource(info))

    def test_stable_sorts_above_same_release_beta(self):
        stable = self.make_info("0.16.0", "stable")
        beta = self.make_info("0.16.0-b.65534")
        self.assertGreater(stable["numeric"], beta["numeric"])
        self.assertFalse(stable["prerelease"])
        self.assertGreater(self.make_info("0.16.1-b.1")["numeric"], stable["numeric"])

    def test_invalid_versions_and_channels(self):
        for version, channel in (
            ("0.16.0-b.0", "beta"), ("0.16.0-b.65535", "beta"),
            ("65536.0.0-b.1", "beta"), ("0.16.0-b.3", "stable"),
            ("0.16.0", "beta"), ("0.16.0-b.03", "beta"),
        ):
            with self.subTest(version=version, channel=channel), self.assertRaises(ValueError):
                self.make_info(version, channel)

    def test_verify_resource_detects_missing_or_wrong_fields(self):
        info = self.make_info("0.16.0-b.3")
        actual = dict(info["strings"], FileVersionRaw="0.16.0.3",
                      ProductVersionRaw="0.16.0.3", IsPreRelease=True)
        resource.verify_values(actual, info)
        for key in actual:
            with self.subTest(key=key), self.assertRaises(ValueError):
                resource.verify_values({k: v for k, v in actual.items() if k != key}, info)
        with self.assertRaises(ValueError):
            resource.verify_values(dict(actual, FileVersionRaw="0.0.0.0"), info)

    def test_readback_invocation_uses_path_as_data(self):
        info = self.make_info("0.16.0-b.3")
        actual = dict(info["strings"], FileVersionRaw="0.16.0.3",
                      ProductVersionRaw="0.16.0.3", IsPreRelease=True)
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "ChiRhoStudio.exe"
            exe.touch()
            with patch.object(resource.subprocess, "run") as runner:
                runner.return_value.stdout = json.dumps(actual)
                resource.verify_executable(exe, info)
                self.assertEqual(runner.call_args.kwargs["env"]["CRS_VERSION_CHECK_EXE"], str(exe.resolve()))
                self.assertTrue(runner.call_args.kwargs["check"])

    def test_builder_integration(self):
        source = (ROOT / "packaging/build_windows_exe.py").read_text(encoding="utf-8")
        self.assertIn('"--version-file", str(version_resource)', source)
        self.assertLess(source.index('verify_executable(package / "ChiRhoStudio.exe"'),
                        source.index("files = file_hashes(package)"))


if __name__ == "__main__":
    unittest.main()
