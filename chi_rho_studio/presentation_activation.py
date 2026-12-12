"""Explicit user-requested activation across the Presentation process boundary.

Windows delegates foreground permission to the child. Wayland transfers an
xdg-activation token from the operator's input event. Other desktops use Qt.
No always-on-top flags, process recreation or playback commands are involved.
"""
from __future__ import annotations

import ctypes
import os
import sys

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QGuiApplication


APP_ID = "org.oshgp.ChiRhoStudio.Presentation"


def _windows_api():
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.AllowSetForegroundWindow.argtypes = [ctypes.c_uint32]
    api.AllowSetForegroundWindow.restype = ctypes.c_int
    api.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    api.SetForegroundWindow.restype = ctypes.c_int
    return api


class PresentationActivation(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._wayland = None
        if QGuiApplication.platformName().startswith("wayland"):
            from .wayland_activation import WaylandActivation
            try:
                self._wayland = WaylandActivation(self)
            except (OSError, AttributeError, RuntimeError):
                # Older Qt/libwayland or a compositor without the extension
                # retains the ordinary Qt activation request.
                pass

    def request(self, process_id, send):
        if sys.platform == "win32" and process_id:
            try:
                _windows_api().AllowSetForegroundWindow(int(process_id))
            except (OSError, AttributeError):
                pass
        if self._wayland is not None:
            self._wayland.request(send)
        else:
            send("")

    def close(self):
        if self._wayland is not None:
            self._wayland.close()
            self._wayland = None


def restore_and_activate(window, token=""):
    """Remove only minimization, preserving fullscreen/maximized state."""
    if window.isMinimized():
        state = getattr(window, "_restore_state", window.windowState())
        window.setWindowState(state & ~Qt.WindowState.WindowMinimized)
        window.show()
    window.raise_()
    previous = os.environ.get("XDG_ACTIVATION_TOKEN")
    try:
        if token and QGuiApplication.platformName().startswith("wayland"):
            # Qt 6's Wayland backend consumes this through xdg_activation_v1
            # when requestActivate is called, including for an existing window.
            os.environ["XDG_ACTIVATION_TOKEN"] = token
        handle = window.windowHandle()
        if handle is not None:
            handle.requestActivate()
        else:
            window.activateWindow()
        if sys.platform == "win32":
            try:
                _windows_api().SetForegroundWindow(int(window.winId()))
            except (OSError, AttributeError):
                pass
    finally:
        if token:
            if previous is None:
                os.environ.pop("XDG_ACTIVATION_TOKEN", None)
            else:
                os.environ["XDG_ACTIVATION_TOKEN"] = previous
