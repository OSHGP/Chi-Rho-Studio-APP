"""Check the CEF runtime and prepare the checkout's Python environment."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import time

from source_runtime import HELPER, ROOT, verify_runtime

sys.path.insert(0, str(ROOT))
from chi_rho_studio.cef_runtime_paths import resolve_cef_helper

VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = VENV / ".crs-dependencies"
IMPORT_CHECK = """
from importlib.metadata import version
from PySide6 import QtMultimedia, QtMultimediaWidgets, QtSvg, QtWebSockets, QtWidgets
from qrcode.image.svg import SvgPathImage
print(version("PySide6"), version("qrcode"))
"""


@contextmanager
def setup_lock(directory: Path):
    """Serialize dependency changes during simultaneous first launches."""
    directory.mkdir(exist_ok=True)
    with (directory / ".crs-setup.lock").open("a+b") as lock:
        if sys.platform == "win32":
            import msvcrt

            deadline = time.monotonic() + 300
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if time.monotonic() >= deadline:
                        raise ValueError("Another launcher is still preparing .venv. Try again shortly.") from error
                    time.sleep(0.25)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def check_windows_redistributable() -> None:
    import winreg

    required = (14, 44, 35211, 0)
    key_name = r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_name, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            installed = tuple(winreg.QueryValueEx(key, part)[0]
                              for part in ("Major", "Minor", "Bld", "Rbld"))
    except FileNotFoundError:
        installed = ()
    if installed < required:
        raise ValueError("Install the Microsoft Visual C++ v14 x64 Redistributable "
                         "(14.44.35211.0 or newer) linked in docs/SOURCE_SETUP.md.")


def check_cef() -> None:
    platform = sysconfig.get_platform()
    if platform not in {"win-amd64", "linux-x86_64"}:
        raise ValueError("The source launchers require x86-64 Python on Windows or Linux.")
    windows = platform == "win-amd64"
    override = os.environ.get("CRS_CEF_HELPER", "").strip()
    helper = Path(override).expanduser().resolve() if override else resolve_cef_helper(ROOT)
    expected = f"{HELPER}.exe" if windows else HELPER
    if helper.name != expected or not helper.is_file():
        raise ValueError(f"CEF helper missing or has the wrong platform name at {helper}")
    verify_runtime(ROOT, helper.parent, "windows64" if windows else "linux64")
    if windows:
        check_windows_redistributable()


def prepare_python() -> None:
    python = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    requirements_hash = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    with setup_lock(VENV):
        venv_check = (
            "import pip, sys, sysconfig; "
            "sys.exit(sys.prefix == sys.base_prefix or sys.version_info < (3, 12) "
            "or sysconfig.get_platform() != " + repr(sysconfig.get_platform()) + ")"
        )
        valid = python.is_file() and subprocess.run(
            [str(python), "-I", "-c", venv_check], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, check=False,
        ).returncode == 0
        if not valid:
            print("Creating the Chi Rho Studio Python environment in .venv...", flush=True)
            subprocess.run([sys.executable, "-I", "-m", "venv", str(VENV)], check=True)

        probe = [str(python), "-I", "-c", IMPORT_CHECK]
        result = subprocess.run(probe, capture_output=True, text=True, check=False)
        fingerprint = f"{requirements_hash}\n{result.stdout}"
        if (result.returncode == 0 and STAMP.is_file() and
                STAMP.read_text(encoding="ascii") == fingerprint):
            return

        # Remove stale success evidence before changing the environment.
        STAMP.unlink(missing_ok=True)
        print("Checking and installing Chi Rho Studio Python dependencies...", flush=True)
        pip = [str(python), "-I", "-m", "pip", "--disable-pip-version-check"]
        subprocess.run(pip + ["install", "--only-binary=:all:", "-r", str(REQUIREMENTS)], check=True)
        subprocess.run(pip + ["check"], check=True)
        result = subprocess.run(probe, stdout=subprocess.PIPE, text=True, check=True)
        temporary = STAMP.with_suffix(".tmp")
        temporary.write_text(f"{requirements_hash}\n{result.stdout}", encoding="ascii")
        temporary.replace(STAMP)


def main() -> int:
    try:
        check_cef()
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Chi Rho Studio runtime setup: {error}", file=sys.stderr)
        print("See docs/SOURCE_SETUP.md for the matching runtime and platform prerequisites.",
              file=sys.stderr)
        return 1
    try:
        prepare_python()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Chi Rho Studio Python setup: {error}", file=sys.stderr)
        print("Check Python's venv and pip support, access to the package index, and "
              "the system libraries listed in docs/SOURCE_SETUP.md. If .venv is damaged, "
              "close CRS and move only .venv aside before retrying.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
