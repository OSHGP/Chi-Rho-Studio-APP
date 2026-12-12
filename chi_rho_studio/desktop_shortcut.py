"""Per-user Windows desktop shortcut for the portable packaged application."""

from __future__ import annotations

import base64
import ctypes
import ntpath
import os
import subprocess
import sys
import uuid
from pathlib import Path


SHORTCUT_NAME = "Chi Rho Studio.lnk"


class DesktopShortcutError(OSError):
    pass


def available() -> bool:
    """Development launchers and non-Windows builds have no shortcut UI."""
    return (
        sys.platform == "win32"
        and bool(getattr(sys, "frozen", False))
        and ntpath.basename(sys.executable).casefold() == "chirhostudio.exe"
    )


def _desktop_path() -> Path:
    # The known folder follows OneDrive or other Desktop redirection. Never
    # assume that %USERPROFILE%/Desktop is the actual desktop directory.
    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    desktop_id = GUID.from_buffer_copy(
        uuid.UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le
    )
    shell32 = ctypes.windll.shell32
    shell32.SHGetKnownFolderPath.argtypes = [
        ctypes.POINTER(GUID), ctypes.c_uint32, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    pointer = ctypes.c_void_p()
    result = shell32.SHGetKnownFolderPath(
        ctypes.byref(desktop_id), 0, None, ctypes.byref(pointer)
    )
    if result != 0:
        raise DesktopShortcutError(f"Desktop location unavailable (0x{result & 0xffffffff:08x}).")
    try:
        return Path(ctypes.wstring_at(pointer.value))
    finally:
        ctypes.windll.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.ole32.CoTaskMemFree(pointer)


def shortcut_path() -> Path:
    if not available():
        raise DesktopShortcutError("Desktop shortcuts require the packaged Windows application.")
    return _desktop_path() / SHORTCUT_NAME


def _powershell(script: str, *, shortcut: Path, target: Path | None = None) -> str:
    # Pass paths through the process environment, never into executable script
    # text. This also handles apostrophes and other characters in user paths.
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    environment = os.environ.copy()
    environment["CRS_DESKTOP_SHORTCUT"] = str(shortcut)
    if target is not None:
        environment["CRS_SHORTCUT_TARGET"] = str(target)
    executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    try:
        completed = subprocess.run(
            [str(executable), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            env=environment,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DesktopShortcutError(f"Could not access the desktop shortcut: {error}") from error
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise DesktopShortcutError(detail or "Windows could not update the desktop shortcut.")
    return completed.stdout.strip()


def _read_target(shortcut: Path) -> str:
    encoded = _powershell(
        "$ErrorActionPreference = 'Stop'\n"
        "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CRS_DESKTOP_SHORTCUT)\n"
        "[Console]::Out.Write([Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($link.TargetPath)))\n",
        shortcut=shortcut,
    )
    try:
        return base64.b64decode(encoded, validate=True).decode("utf-16le")
    except (ValueError, UnicodeError) as error:
        raise DesktopShortcutError("Windows returned an invalid shortcut target.") from error


def _same_path(first: str | Path, second: str | Path) -> bool:
    return ntpath.normcase(ntpath.normpath(str(first))) == ntpath.normcase(
        ntpath.normpath(str(second))
    )


def status() -> str:
    """Return absent, current, stale (another CRS EXE), or conflict."""
    shortcut = shortcut_path()
    if not shortcut.exists():
        return "absent"
    target = _read_target(shortcut)
    if _same_path(target, sys.executable):
        return "current"
    if ntpath.basename(target).casefold() == "chirhostudio.exe":
        return "stale"
    return "conflict"


def create() -> None:
    state = status()
    if state == "current":
        return
    if state == "conflict":
        raise DesktopShortcutError("A different shortcut already has this name on the Desktop.")
    shortcut = shortcut_path()
    target = Path(sys.executable).resolve()
    _powershell(
        "$ErrorActionPreference = 'Stop'\n"
        "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:CRS_DESKTOP_SHORTCUT)\n"
        "$link.TargetPath = $env:CRS_SHORTCUT_TARGET\n"
        "$link.WorkingDirectory = [System.IO.Path]::GetDirectoryName($env:CRS_SHORTCUT_TARGET)\n"
        "$link.IconLocation = $env:CRS_SHORTCUT_TARGET + ',0'\n"
        "$link.Description = 'Chi Rho Studio'\n"
        "$link.Save()\n",
        shortcut=shortcut,
        target=target,
    )
    if status() != "current":
        raise DesktopShortcutError("Windows did not save the shortcut for this application.")
