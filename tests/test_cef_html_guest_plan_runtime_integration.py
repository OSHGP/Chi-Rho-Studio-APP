from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QCoreApplication, QTimer

from chi_rho_studio.cef_custom_html import CefCustomHtmlSession
from chi_rho_studio.html_package_policy import html_package_root_for_url
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import load_service_plan, save_service_plan


PROJECT_ROOT = Path(__file__).resolve().parents[1]
assert os.environ.get("DISPLAY"), "CEF runtime integration requires X11 DISPLAY"
app = QCoreApplication.instance() or QCoreApplication([])

with TemporaryDirectory() as temporary:
    root = Path(temporary)
    workspace = root / "workspace"
    media_root = workspace / "media"
    foreign_library = MediaLibrary(root / "foreign-media")
    host_library = MediaLibrary(media_root)

    foreign_tree = root / "foreign-source"
    foreign_tree.mkdir()
    (foreign_tree / "visual.js").write_text(
        'document.body.style.backgroundColor = "rgb(12, 190, 34)";',
        encoding="utf-8",
    )
    foreign_entry = foreign_tree / "index.html"
    foreign_entry.write_text(
        '<!doctype html><body style="margin:0;min-height:100vh;'
        'background:#000"><script src="visual.js"></script></body>',
        encoding="utf-8",
    )
    foreign = foreign_library.import_html(foreign_entry, "Guest visual")

    host_tree = root / "host-source"
    host_tree.mkdir()
    host_entry = host_tree / "index.html"
    host_entry.write_text(
        '<!doctype html><body style="background:#f00">HOST</body>',
        encoding="utf-8",
    )
    host = host_library.import_packaged_html(
        host_entry, preferred_id=foreign["id"], title="Host collision"
    )
    assert host["id"] == foreign["id"]
    host_bytes = host_library.source_path(host).read_bytes()

    foreign_url = foreign_library.source_url(foreign)
    plan = root / "guest-visual.chirho"
    saved = save_service_plan(
        plan,
        name="Guest visual",
        queue=[{
            "type": "media",
            "reference": "Guest visual",
            "media_id": foreign["id"],
            "media_kind": "html",
            "media_url": foreign_url,
            "html_url": foreign_url,
            "source_snapshot": foreign["source"],
        }],
        app_version="test",
        media_library=foreign_library,
    )
    assert saved["asset_count"] == 1

    guest_relative = Path(".guest-session") / "test-guest"
    guest_library = MediaLibrary(
        media_root / guest_relative,
        url_prefix=guest_relative.as_posix(),
    )
    loaded = load_service_plan(plan, media_library=guest_library)
    guest_item = loaded["queue"][0]
    guest_record = guest_library.get(guest_item["media_id"])
    assert guest_record is not None
    assert guest_record["id"] == host["id"]
    guest_url = guest_library.source_url(guest_record)
    assert guest_item["html_url"] == guest_url
    assert guest_url.startswith("/user-assets/.guest-session/test-guest/")
    assert html_package_root_for_url(media_root, guest_url) == (
        guest_library.items_root / guest_record["id"]
    )
    guest_dir = guest_library.source_path(guest_record).parent
    assert (guest_dir / "visual.js").read_bytes() == (
        foreign_tree / "visual.js"
    ).read_bytes()
    assert host_library.source_path(host).read_bytes() == host_bytes

    session = CefCustomHtmlSession(
        application_root=PROJECT_ROOT,
        workspace_root=workspace,
        session_name="guest-plan-runtime-test",
        package_only=True,
    )
    assert session.available(), "Build and stage the CEF helper first"
    messages: list[str] = []
    colors: list[tuple[int, int, int]] = []
    session.logMessage.connect(messages.append)
    session.errorMessage.connect(messages.append)
    session.frameReady.connect(
        lambda frame: colors.append(frame.pixelColor(20, 20).getRgb()[:3])
    )
    try:
        assert session.show_url(guest_item["html_url"])
        poll = QTimer()
        poll.setInterval(50)
        def ready() -> bool:
            return (
                (12, 190, 34) in colors
                and any(
                    "[CEF OSR] LOAD_END" in line
                    and "test-guest" in line
                    for line in messages
                )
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
        assert ready(), (
            "Guest package script did not render through CEF; "
            f"recent colors={colors[-10:]!r}; "
            f"messages={messages[-30:]!r}"
        )
        assert not any(
            "PACKAGE_RESOURCE_BLOCKED" in line and "visual.js" in line
            for line in messages
        )
        assert host_library.source_path(host).read_bytes() == host_bytes
    finally:
        session.shutdown()

print("CEF Guest HTML Service Plan runtime integration tests passed.")
