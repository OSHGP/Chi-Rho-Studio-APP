"""Source-launch CEF preflight checks independent of the platform binaries."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"
with patch.object(sys, "path", [str(PACKAGING), *sys.path]):
    import source_runtime
    import source_setup


class WindowsRedistributableTests(unittest.TestCase):
    KEY = r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"

    def setUp(self):
        self.registry = MagicMock()
        self.registry.KEY_READ = 0x20019
        self.registry.KEY_WOW64_64KEY = 0x0100
        self.registry.OpenKey.side_effect = self.open_key
        self.runtime_key = MagicMock()
        registry_patch = patch.dict(sys.modules, {"winreg": self.registry})
        registry_patch.start()
        self.addCleanup(registry_patch.stop)

    def open_key(self, hive, path, reserved, access):
        if path != self.KEY:
            raise FileNotFoundError(path)
        return self.runtime_key

    def set_version(self, version):
        fields = dict(zip(("Major", "Minor", "Bld", "Rbld"), version, strict=True))
        self.registry.QueryValueEx.side_effect = lambda key, name: (fields[name], 4)

    def test_sufficient_version_uses_exact_x64_registry_lookup(self):
        for version in ((14, 44, 35211, 0), (14, 45, 0, 0)):
            with self.subTest(version=version):
                self.registry.reset_mock()
                self.set_version(version)
                source_setup.check_windows_redistributable()
                self.registry.OpenKey.assert_called_once_with(
                    self.registry.HKEY_LOCAL_MACHINE, self.KEY, 0, 0x20119
                )
                self.assertEqual(
                    self.registry.QueryValueEx.call_args_list,
                    [call(self.runtime_key.__enter__.return_value, name)
                     for name in ("Major", "Minor", "Bld", "Rbld")],
                )

    def test_insufficient_version_reports_required_redistributable(self):
        self.set_version((14, 44, 35210, 99))
        with self.assertRaisesRegex(ValueError, r"14\.44\.35211\.0 or newer"):
            source_setup.check_windows_redistributable()
        self.assertEqual(self.registry.QueryValueEx.call_count, 4)

    def test_missing_runtime_reports_required_redistributable(self):
        self.registry.OpenKey.side_effect = FileNotFoundError
        with self.assertRaisesRegex(ValueError, r"14\.44\.35211\.0 or newer"):
            source_setup.check_windows_redistributable()
        self.registry.QueryValueEx.assert_not_called()


class SourceRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.helper_dir = self.root / "cef_custom_html_runtime"
        (self.helper_dir / "src").mkdir(parents=True)
        (self.helper_dir / "CMakeLists.txt").write_text("build input", encoding="utf-8")
        self.stage = self.helper_dir / "stage"
        for name in source_runtime.LINUX_REQUIRED:
            path = self.stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"test runtime member")
        (self.stage / source_runtime.HELPER).chmod(0o755)
        source_runtime.record_linux_build(self.stage, self.root)

    def test_linux_payload_and_source_must_match(self):
        source_runtime.verify_runtime(self.root, self.stage, "linux64")
        library = self.stage / "libcef.so"
        original = library.read_bytes()
        library.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            source_runtime.verify_runtime(self.root, self.stage, "linux64")
        library.write_bytes(original)
        (self.helper_dir / "CMakeLists.txt").write_bytes(b"new build input")
        with self.assertRaisesRegex(ValueError, "helper sources have changed"):
            source_runtime.verify_runtime(self.root, self.stage, "linux64")

    def test_wrong_platform_and_partial_runtime_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "for windows64"):
            source_runtime.verify_runtime(self.root, self.stage, "windows64")
        (self.stage / "locales" / "en-US.pak").unlink()
        with self.assertRaisesRegex(ValueError, "missing locales/en-US.pak"):
            source_runtime.verify_runtime(self.root, self.stage, "linux64")

    def test_missing_or_invalid_runtime_stops_before_venv(self):
        with patch.object(source_setup, "check_cef", side_effect=ValueError("missing CEF")), \
                patch.object(source_setup, "prepare_python") as prepare, \
                patch("sys.stderr") as diagnostics:
            self.assertEqual(source_setup.main(), 1)
        prepare.assert_not_called()
        output = "".join(call.args[0] for call in diagnostics.write.call_args_list)
        self.assertIn("missing CEF", output)
        self.assertIn("docs/SOURCE_SETUP.md", output)

    def test_release_zip_must_match_the_published_digest(self):
        fake = self.root / "fake.zip"
        fake.write_bytes(b"not the release ZIP")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            source_runtime.install_windows_release(fake, self.root)
        self.assertFalse((self.root / source_runtime.SIDECAR).exists())

    def test_windows_exclusion_policy_rejects_microsoft_dlls(self):
        from windows_cef_payload import OMITTED_SDK_DLLS, verify_source_sidecar

        for name in OMITTED_SDK_DLLS:
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "Excluded Microsoft DirectX DLL"):
                    verify_source_sidecar(self.stage, {name.upper(): "fixture"})


if __name__ == "__main__":
    unittest.main()
