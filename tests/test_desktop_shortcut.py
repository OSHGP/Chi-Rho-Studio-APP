"""Platform and ownership checks for the optional Windows shortcut."""

import base64
import ctypes
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "chi_rho_studio" / "desktop_shortcut.py"
SPEC = importlib.util.spec_from_file_location("desktop_shortcut_under_test", MODULE_PATH)
shortcut = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shortcut)


class DesktopShortcutTests(unittest.TestCase):
    def test_desktop_uses_windows_known_folder_path(self):
        redirected = ctypes.create_unicode_buffer(r"C:\Users\Member\OneDrive\Desktop")
        released = []

        def query(_guid, _flags, _token, output):
            ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.cast(
                redirected, ctypes.c_void_p
            ).value
            return 0

        shell32 = types.SimpleNamespace(SHGetKnownFolderPath=query)
        ole32 = types.SimpleNamespace(CoTaskMemFree=lambda pointer: released.append(pointer))
        with patch.object(
            shortcut.ctypes, "windll", types.SimpleNamespace(shell32=shell32, ole32=ole32),
            create=True,
        ):
            self.assertEqual(str(shortcut._desktop_path()), redirected.value)
        self.assertEqual(len(released), 1)

    def test_only_named_frozen_windows_exe_is_available(self):
        with patch.object(shortcut.sys, "platform", "win32"), patch.object(
            shortcut.sys, "executable", r"C:\CRS\ChiRhoStudio.exe"
        ):
            with patch.object(shortcut.sys, "frozen", True, create=True):
                self.assertTrue(shortcut.available())
            with patch.object(shortcut.sys, "frozen", False, create=True):
                self.assertFalse(shortcut.available())
            with patch.object(shortcut.sys, "executable", r"C:\Python\python.exe"):
                with patch.object(shortcut.sys, "frozen", True, create=True):
                    self.assertFalse(shortcut.available())
        with patch.object(shortcut.sys, "platform", "linux"), patch.object(
            shortcut.sys, "frozen", True, create=True
        ):
            self.assertFalse(shortcut.available())

    def test_existing_unrelated_link_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / shortcut.SHORTCUT_NAME
            path.touch()
            with patch.object(shortcut, "shortcut_path", return_value=path), patch.object(
                shortcut, "_read_target", return_value=r"C:\Other\Something.exe"
            ), patch.object(shortcut, "_powershell") as run:
                self.assertEqual(shortcut.status(), "conflict")
                with self.assertRaises(shortcut.DesktopShortcutError):
                    shortcut.create()
                run.assert_not_called()
                self.assertTrue(path.exists())

    def test_stale_chi_rho_link_is_updated(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / shortcut.SHORTCUT_NAME
            path.touch()
            target = str(Path(temporary) / "ChiRhoStudio.exe")
            targets = [r"D:\Old\ChiRhoStudio.exe", target]

            def run(script, *, shortcut, target=None):
                self.assertEqual(shortcut, path)
                if target is not None:
                    self.assertEqual(str(target), self_target)
                    return ""
                return base64.b64encode(targets.pop(0).encode("utf-16le")).decode()

            self_target = target
            with patch.object(shortcut, "shortcut_path", return_value=path), patch.object(
                shortcut.sys, "executable", target
            ), patch.object(shortcut, "_powershell", side_effect=run):
                self.assertEqual(shortcut.status(), "stale")
                # The first status check during create sees the stale link.
                targets[:] = [r"D:\Old\ChiRhoStudio.exe", target]
                shortcut.create()
                targets[:] = [target]
                self.assertEqual(shortcut.status(), "current")
            self.assertTrue(path.exists())

    def test_paths_are_passed_as_environment_values_not_script_text(self):
        desktop = Path("C:/Users/O'Neil/Desktop/Chi Rho Studio.lnk")
        target = Path("C:/Chi Rho's Folder/ChiRhoStudio.exe")
        captured = {}

        def fake_run(command, **kwargs):
            captured.update(command=command, kwargs=kwargs)
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        with patch.object(shortcut.sys, "platform", "win32"), patch.object(
            shortcut, "subprocess"
        ) as process:
            process.run.side_effect = fake_run
            process.CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            shortcut._powershell("Write-Output 'ok'", shortcut=desktop, target=target)
        command = captured["command"]
        script = base64.b64decode(command[-1]).decode("utf-16le")
        self.assertNotIn("O'Neil", script)
        self.assertEqual(captured["kwargs"]["env"]["CRS_DESKTOP_SHORTCUT"], str(desktop))
        self.assertEqual(captured["kwargs"]["env"]["CRS_SHORTCUT_TARGET"], str(target))


if __name__ == "__main__":
    unittest.main()
