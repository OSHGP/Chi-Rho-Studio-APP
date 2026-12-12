from pathlib import Path
import json
import os
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QListWidget

from chi_rho_studio import main_window
from chi_rho_studio.html_security import html_security_review_status
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.media_library import MediaLibrary

ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

en = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(
        encoding="utf-8"
    )
)

assert (
    "self.guest_media_library: MediaLibrary | None = None"
    in source
)
assert 'self.guest_owner_workspace_id = ""' in source
assert (
    "self._guest_host_session_snapshot: dict | None = None"
    in source
)

assert "def _is_guest_plan(self) -> bool:" in source
assert "def _capture_host_session_for_guest(self) -> None:" in source
assert "def _restore_host_session_after_guest(self) -> None:" in source
assert "def save_guest_service_plan_as(self) -> bool:" in source
assert "def close_guest_service_plan(self) -> None:" in source
assert "def _open_guest_service_plan_path(" in source

# There is now one File -> Open path; foreign ownership routes automatically.
menu = source.split(
    "def _build_menu_bar",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert '"Open Service Plan…"' in menu
assert '"Open Guest Plan…"' not in menu
assert "open_guest_service_plan_dialog" not in menu

# Template menu is reused as Guest rather than adding another top-level menu.
assert "self.service_plan_mode_menu" in menu
assert "self.guest_save_as_action" in menu
assert "self.guest_close_action" in menu

refresh = source.split(
    "def _refresh_service_plan_template_actions",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert '"Guest"' in refresh
assert "template_action.setVisible(not guest_mode)" in refresh
assert "guest_save.setVisible(guest_mode)" in refresh
assert "guest_close.setVisible(guest_mode)" in refresh
assert "normal_save.setEnabled(not guest_mode)" in refresh
assert "normal_save_as.setEnabled(not guest_mode)" in refresh

guest_open = source.split(
    "def _open_guest_service_plan_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert 'Path(".guest-session")' in guest_open
assert "guest_library = MediaLibrary(" in guest_open
assert "media_library=guest_library" in guest_open
assert "_capture_host_session_for_guest()" in guest_open
assert 'item["_guest_media"] = True' in guest_open
assert "guest_owner_workspace_id" in guest_open
assert "preserve_existing_thumbnails=True" in guest_open
assert "_remember_recent_service_plan" not in guest_open
assert not any(
    line.strip().startswith("self._save_session(")
    for line in guest_open.splitlines()
)

save_session = source.split(
    "def _save_session",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "if self._is_guest_plan():" in save_session
assert "Host session.json" in save_session

guest_save = source.split(
    "def save_guest_service_plan_as",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "owner_workspace_id=self.guest_owner_workspace_id" in guest_save
assert "guest_media_library=self.guest_media_library" in guest_save
assert "promote_to_current=False" in guest_save

writer = source.split(
    "def _write_current_service_plan",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "guest_media_library=guest_media_library" in writer
assert "if promote_to_current:" in writer
assert "Guest -> Save As" in writer

restore = source.split(
    "def _restore_host_session_after_guest",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "_set_settings(host_settings)" in restore
assert "_replace_queue_contents(host_queue)" in restore
assert "self.current_queue_index" in restore
assert "_show_item(" not in restore
assert "self._save_session()" in restore


# Full Guest Media is visible and selectable from the front Media tab,
# with Host/Guest ownership carried separately from media_id so a same-ID
# Guest record can never resolve through the permanent Host library.
front_media_refresh = source.split(
    "def _refresh_media_library",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert '"media_source": media_source' in front_media_refresh
assert "media_source == current_source" in front_media_refresh
assert "self._sync_media_queue_editor(bound_item, bound_row)" in front_media_refresh

selected_media = source.split(
    "def _selected_media_record",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "_front_media_library_for_source" in selected_media
assert 'data.get("media_source", "host")' in selected_media

queue_media = source.split(
    "def _selected_media_queue_item",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "_selected_media_source()" in queue_media
assert "_front_media_library_for_source" in queue_media
assert 'item["_guest_media"] = True' in queue_media

load_media_editor = source.split(
    "def _load_media_queue_item_into_editor",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "self._sync_media_queue_editor(item, self.queue_list.currentRow())" in load_media_editor

sync_media_editor = source.split("def _sync_media_queue_editor", 1)[1].split("\n    def ", 1)[0]
assert "_queue_media_identity(item)" in sync_media_editor
assert "_front_media_library_for_source(source)" in sync_media_editor
assert '"media_source": source' in sync_media_editor


resolver = source.split(
    "def _resolve_queue_media",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert 'resolved.get("_guest_media", False)' in resolver
assert "self.guest_media_library" in resolver

assert en["service_plans"]["guest_plan"] == "GUEST PLAN"
assert en["service_plans"]["guest_menu"] == "Guest"
assert en["service_plans"]["guest_save_as"] == "Save As…"
assert en["service_plans"]["guest_close"] == "Close"

def test_front_media_preserves_guest_eligibility_and_ownership() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    main = main_window.MainWindow
    with TemporaryDirectory() as folder:
        directory = Path(folder)
        host = MediaLibrary(directory / "host")
        guest = MediaLibrary(directory / "guest", url_prefix=".guest-session/test")
        for library, display, color in (
            (host, "Host image", Qt.GlobalColor.red),
            (guest, "Guest image", Qt.GlobalColor.blue),
        ):
            path = directory / f"{library.root.name}.png"
            image = QImage(2, 2, QImage.Format.Format_RGB32)
            image.fill(color)
            assert image.save(str(path))
            record = library.import_packaged_file(
                path, kind="image", preferred_id="same-id", title=display
            )
            assert record["id"] == "same-id"

        for status, html in (
            ("ready", "<p>Local guest content</p>"),
            ("blocked", '<img src="https://example.invalid/image.png">'),
        ):
            entry = directory / status / "index.html"
            entry.parent.mkdir()
            entry.write_text(html, encoding="utf-8")
            record = guest.import_packaged_html(entry, preferred_id=f"{status}-html")
            assert html_security_review_status(record) == status

        widget = QListWidget()
        window = SimpleNamespace(
            media_list=widget, media_library=host, guest_media_library=guest,
            queue=[], _media_selected=Mock(), _selected_media_id="",
            i18n=TranslationManager(ROOT / "locales"),
        )
        for name in ("_front_media_library_for_source", "_selected_media_record", "_selected_media_source"):
            setattr(window, name, getattr(main, name).__get__(window))

        def visible_rows():
            return [widget.item(row).data(Qt.ItemDataRole.UserRole)
                    for row in range(widget.count())]

        try:
            with patch.object(main_window, "refresh_media_bake_indicators"):
                main._refresh_media_library(window, "same-id", "guest")
                rows = visible_rows()
                assert {"media_id": "ready-html", "media_source": "guest"} in rows
                assert {"media_id": "blocked-html", "media_source": "guest"} not in rows
                assert {"media_id": "same-id", "media_source": "host"} in rows
                assert "[Guest]" in widget.currentItem().text()
                assert main._selected_media_record(window)["title"] == "Guest image"
                item = main._selected_media_queue_item(window)
                assert item["_guest_media"] is True
                assert item["media_url"] == guest.source_url("same-id")

                queued = dict(item, media_url="/guest/saved-snapshot")
                assert main._resolve_queue_media(window, queued)["media_url"] == guest.source_url("same-id")
                window.guest_media_library = None
                assert main._resolve_queue_media(window, queued)["media_url"] == "/guest/saved-snapshot"
                main._refresh_media_library(window, "same-id", "host")
                assert main._selected_media_record(window)["title"] == "Host image"
                assert all(row.get("media_source") != "guest" for row in visible_rows())
        finally:
            widget.close()
    app.processEvents()


if __name__ == "__main__":
    test_front_media_preserves_guest_eligibility_and_ownership()
    print("Guest Plan UI/session contract tests passed.")
