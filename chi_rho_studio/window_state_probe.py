"""Opt-in window geometry diagnostics without titles, paths or content."""
import json
import os
import sys

from PySide6.QtCore import QEvent, QObject


def report_window_state(window, stage, *, snapshot=None):
    if os.environ.get("CRS_PROFILE_WINDOW_STATE") != "1":
        return
    normal = window.normalGeometry()
    geometry = window.geometry()
    record = {
        "stage": stage,
        "visible": window.isVisible(),
        "maximized": window.isMaximized(),
        "minimized": window.isMinimized(),
        "fullscreen": window.isFullScreen(),
        "size": [geometry.width(), geometry.height()],
        "normal_size": [normal.width(), normal.height()],
        "saved": [getattr(window, "_saved_main_window_width", None),
                  getattr(window, "_saved_main_window_height", None),
                  getattr(window, "_saved_main_window_maximized", None)],
    }
    if snapshot is not None:
        record["snapshot"] = list(snapshot)
    try:
        print("[CRS window state] " + json.dumps(record), file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


class _WindowStateProbe(QObject):
    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide,
                            QEvent.Type.WindowStateChange, QEvent.Type.Resize):
            report_window_state(watched, "event:" + event.type().name)
        return False


def install_window_state_probe(window):
    if os.environ.get("CRS_PROFILE_WINDOW_STATE") != "1":
        return
    if not hasattr(window, "_crs_window_state_probe"):
        window._crs_window_state_probe = _WindowStateProbe(window)
        window.installEventFilter(window._crs_window_state_probe)
