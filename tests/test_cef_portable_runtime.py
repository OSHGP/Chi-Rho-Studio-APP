"""Real cross-process framebuffer bytes and platform-specific helper lookup."""

from __future__ import annotations

import argparse
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.cef_runtime_paths import resolve_cef_helper, cef_build_hint

FRAMEBUFFER_EXE = None


class PortableRuntimeTests(unittest.TestCase):
    def test_helper_lookup_and_platform_hint(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"CRS_CEF_HELPER": ""}):
            root = Path(temp)
            linux = root / "cef_custom_html_runtime/stage/crs_cef_osr_helper"
            windows = root / "cef_custom_html_runtime/stage-windows/crs_cef_osr_helper.exe"
            for file in (linux, windows):
                file.parent.mkdir(parents=True, exist_ok=True)
                file.touch()
                file.chmod(0o755)
            with patch("sys.platform", "linux"):
                self.assertEqual(resolve_cef_helper(root), linux.resolve())
                self.assertIn("build_linux.sh", cef_build_hint())
            with patch("sys.platform", "win32"):
                self.assertEqual(resolve_cef_helper(root), windows.resolve())
                self.assertIn("Windows CEF runtime", cef_build_hint())
                windows.unlink()
                fallback = root / "stage/crs_cef_osr_helper.exe"
                fallback.parent.mkdir()
                fallback.touch()
                fallback.chmod(0o755)
                self.assertEqual(resolve_cef_helper(root), fallback.resolve())
            with patch.dict(os.environ, {"CRS_CEF_HELPER": str(linux)}):
                self.assertEqual(resolve_cef_helper(root), linux.resolve())

    def test_shared_framebuffer_cross_process(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "frames-Δ with spaces"
            directory.mkdir()
            executable = FRAMEBUFFER_EXE
            if executable is None:
                compiler = shutil.which("g++") or shutil.which("clang++")
                if not compiler:
                    self.skipTest("Need a C++20 compiler or --framebuffer-exe from MSVC")
                executable = directory / "framebuffer-test"
                subprocess.run([compiler, "-std=c++20", "-Wall", "-Wextra", "-Werror",
                                str(ROOT / "tests/test_cef_shared_framebuffer.cpp"),
                                "-o", str(executable)], check=True)
            frame = directory / "shared.bin"
            package = directory / "package-Δ with spaces"
            sibling = directory / "sibling"
            package.mkdir()
            sibling.mkdir()
            child = package / "inside.html"
            outside = sibling / "outside.html"
            child.touch()
            outside.touch()
            process = subprocess.Popen([str(executable)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, encoding="utf-8")
            try:
                process.stdin.write(str(frame) + "\n")
                process.stdin.flush()
                self.assertEqual(process.stdout.readline().strip(), "ready")
                with frame.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as view:
                    fields = struct.unpack("<6I2Q24s", view[:64])
                    self.assertEqual(fields[:7], (0x46535243, 2, 4, 2, 16, 1, 2))
                    self.assertGreater(fields[7], 0)
                    self.assertEqual(view[64:], b"\x7b" * 32)
                    process.stdin.write("next\n")
                    process.stdin.flush()
                    self.assertEqual(process.stdout.readline().strip(), "updated")
                    self.assertEqual(struct.unpack("<6I2Q24s", view[:64])[6], 4)
                    self.assertEqual(view[64:], b"\xa5" * 32)
                process.stdin.write(
                    f"close\n{package.as_uri()}\n{child.as_uri()}\n{outside.as_uri()}\n"
                )
                process.stdin.flush()
                stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, stdout + stderr)
                frame.unlink()  # Handles/mappings must be released on Windows too.
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--framebuffer-exe", type=Path)
    args, unittest_args = parser.parse_known_args()
    FRAMEBUFFER_EXE = args.framebuffer_exe
    unittest.main(argv=[sys.argv[0], *unittest_args])
