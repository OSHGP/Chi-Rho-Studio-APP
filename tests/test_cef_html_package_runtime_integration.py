from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QCoreApplication, QTimer

from chi_rho_studio.cef_custom_html import CefCustomHtmlSession


ROOT = Path(__file__).resolve().parents[1]
app = QCoreApplication.instance() or QCoreApplication([])
assert os.environ.get("DISPLAY"), "CEF runtime integration requires X11 DISPLAY"

with TemporaryDirectory() as temporary:
    workspace = Path(temporary) / "workspace"
    package = workspace / "media" / "items" / "package-a"
    sibling = workspace / "media" / "items" / "package-b"
    package.mkdir(parents=True)
    sibling.mkdir(parents=True)
    outside = sibling / "outside.js"
    outside.write_text("window.outsideRan = true;", encoding="utf-8")
    (package / "inside.js").write_text(
        'fetch("https://example.invalid/from-local-script").catch(() => {});',
        encoding="utf-8",
    )
    (package / "index.html").write_text(
        '<!doctype html><script src="inside.js"></script>'
        '<script src="missing.js"></script>'
        f'<script src="{outside.as_uri()}"></script>'
        '<script src="https://example.invalid/from-html.js"></script>',
        encoding="utf-8",
    )
    (sibling / "index.html").write_text(
        '<!doctype html><script src="outside.js"></script>'
        f'<script src="{(package / "inside.js").as_uri()}"></script>',
        encoding="utf-8",
    )

    session = CefCustomHtmlSession(
        application_root=ROOT,
        workspace_root=workspace,
        session_name="package-runtime-test",
        package_only=True,
    )
    assert session.available(), "Build and stage the CEF helper first"
    messages: list[str] = []
    session.logMessage.connect(messages.append)
    session.errorMessage.connect(messages.append)
    try:
        assert not session.show_url(outside.as_uri())
        assert session.show_url("/user-assets/items/package-a/index.html")
        poll = QTimer()
        poll.setInterval(50)
        def ready() -> bool:
            return (
                any("[CEF OSR] LOAD_END" in line and "index.html" in line
                    for line in messages)
                and any("PACKAGE_RESOURCE_BLOCKED" in line
                        and "example.invalid" in line for line in messages)
                and any("PACKAGE_RESOURCE_BLOCKED" in line
                        and "outside.js" in line for line in messages)
                and any("PACKAGE_RESOURCE_BLOCKED" in line
                        and "missing.js" in line for line in messages)
            )
        poll.timeout.connect(lambda: app.quit() if ready() else None)
        poll.start()
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(app.quit)
        timeout.start(20000)
        app.exec()
        poll.stop()
        timeout.stop()
        assert ready(), "CEF package runtime did not block expected requests:\\n" + (
            "\\n".join(messages[-60:])
        )
        assert not any(
            "PACKAGE_RESOURCE_BLOCKED" in line and "inside.js" in line
            for line in messages
        )

        # A new package must not inherit the first package's file access.
        start = len(messages)
        assert session.show_url("/user-assets/items/package-b/index.html")
        def switched() -> bool:
            recent = messages[start:]
            return (
                any("[CEF OSR] LOAD_END" in line
                    and "package-b/index.html" in line for line in recent)
                and any("PACKAGE_RESOURCE_BLOCKED" in line
                        and "inside.js" in line for line in recent)
            )
        poll_second = QTimer()
        poll_second.setInterval(50)
        poll_second.timeout.connect(
            lambda: app.quit() if switched() else None
        )
        poll_second.start()
        timeout.start(20000)
        app.exec()
        poll_second.stop()
        timeout.stop()
        assert switched(), "CEF package switch did not isolate files:\\n" + (
            "\\n".join(messages[start:][-60:])
        )
        assert not any(
            "PACKAGE_RESOURCE_BLOCKED" in line and "outside.js" in line
            for line in messages[start:]
        )
    finally:
        session.shutdown()

print("CEF HTML package runtime integration tests passed.")
