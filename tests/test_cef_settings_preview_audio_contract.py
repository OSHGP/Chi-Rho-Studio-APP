"""Settings previews must apply audio policy before loading authored HTML."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import chi_rho_studio.cef_custom_html as cef_module


class _Signal:
    def __init__(self) -> None:
        self.slots = []

    def connect(self, callback) -> None:
        self.slots.append(callback)

    def emit(self, *args) -> None:
        for callback in self.slots:
            callback(*args)


class _Session:
    instances = []

    def __init__(self, **_kwargs) -> None:
        self.width = 1280
        self.height = 720
        self.events = []
        self.frameReady = _Signal()
        self.frameCleared = _Signal()
        self.firstFrameReady = _Signal()
        self.logMessage = _Signal()
        self.instances.append(self)

    def set_audio_muted(self, muted: bool) -> None:
        self.events.append(("muted", muted))

    def warm(self) -> bool:
        self.events.append(("warm", "about:blank"))
        return True

    def send_command(self, command: str) -> None:
        self.events.append(("command", command))

    def show_url(self, url: str) -> None:
        self.events.append(("show", url))

    def shutdown(self) -> None:
        self.events.append(("shutdown", None))


app = QApplication.instance() or QApplication([])
original_session = cef_module.CefCustomHtmlSession
cef_module.CefCustomHtmlSession = _Session

try:
    with TemporaryDirectory() as temporary:
        kwargs = {
            "application_root": Path(temporary),
            "workspace_root": Path(temporary),
            "url": "http://localhost/settings-preview",
            "session_name": "test-settings-preview",
        }
        host = cef_module.CefSettingsPreviewHost(**kwargs)
        session = host.session

        assert session.events == [
            ("muted", True),
            ("warm", "about:blank"),
        ]
        session.logMessage.emit("[CEF OSR] READY")
        assert session.events[-2:] == [
            ("command", "mute 1"),
            ("show", kwargs["url"]),
        ]
        session.logMessage.emit("[CEF OSR] READY")
        assert session.events.count(("show", kwargs["url"])) == 1
        host.shutdown()

        # The detached preview may opt in, but still sends its chosen policy
        # before the first authored page load.
        listening_host = cef_module.CefSettingsPreviewHost(**kwargs)
        listening_host.set_audio_muted(False)
        listening_session = listening_host.session
        listening_session.logMessage.emit("[CEF OSR] READY")
        assert listening_session.events[-2:] == [
            ("command", "mute 0"),
            ("show", kwargs["url"]),
        ]
        listening_host.set_audio_muted(True)
        assert listening_session.events[-1] == ("muted", True)
        listening_host.shutdown()
finally:
    cef_module.CefCustomHtmlSession = original_session

print("CEF Settings preview audio contract tests passed.")
