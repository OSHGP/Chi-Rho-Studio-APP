"""Best-effort Windows foreground permission for an explicit operator launch."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import sys


def lock_owner_pid(lock) -> int | None:
    """Get the current local operator's PID without parsing the lock file."""
    try:
        info = lock.getLockInfo()
        # Qt for Python versions may expose the success flag as well as the
        # three out parameters. Reject unsuccessful or malformed results.
        if len(info) == 4:
            ok, pid, _host, _app = info
            if not ok:
                return None
        elif len(info) == 3:
            pid, _host, _app = info
        else:
            return None
        # Do not ever pass ASFW_ANY (0xffffffff) to the Windows API.
        return pid if type(pid) is int and 0 < pid < 0xffffffff else None
    except (AttributeError, TypeError, ValueError, RuntimeError, OSError):
        return None


def _user32():
    return ctypes.WinDLL("user32", use_last_error=True)


def grant_foreground_to_owner(lock) -> bool:
    """Transfer a secondary launch's foreground privilege, if Windows allows."""
    if sys.platform != "win32":
        return False
    pid = lock_owner_pid(lock)
    if pid is None or pid == os.getpid():
        return False
    try:
        allow = _user32().AllowSetForegroundWindow
        allow.argtypes = [wintypes.DWORD]
        allow.restype = wintypes.BOOL
        return bool(allow(pid))
    except (AttributeError, OSError, TypeError, ValueError, RuntimeError):
        return False


def activate_native_window(window) -> bool:
    """Request foreground activation for the restored operator HWND only."""
    if sys.platform != "win32":
        return False
    try:
        hwnd = int(window.winId())
        if not hwnd:
            return False
        activate = _user32().SetForegroundWindow
        activate.argtypes = [wintypes.HWND]
        activate.restype = wintypes.BOOL
        return bool(activate(hwnd))
    except (AttributeError, OSError, TypeError, ValueError, RuntimeError):
        return False
