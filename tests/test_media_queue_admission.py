"""Queue admission using real Host and Guest Media records and queue handlers."""

import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QMessageBox

from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.html_security import html_security_review_status
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.queue_media_readiness import UNRESOLVED_MEDIA_IDENTITY


ROOT = Path(__file__).resolve().parents[1]
OCCURRENCE_ID = "0123456789abcdef0123456789abcdef"


class QueueHarness:
    for method in (
        "_active_selection_type", "_front_media_library_for_source",
        "_selected_media_source", "_selected_media_record", "_selected_media_queue_item",
        "_prepared_media_queue_update_item", "_prepared_item", "_queue_insert_index",
        "_replace_selected_queue_item", "add_media_next", "add_media_end",
        "update_selected_media", "_update_and_take_prepared_selection",
        "_saved_queue_media_issue", "_queue_detached_media_record",
    ):
        locals()[method] = getattr(MainWindow, method)

    def __init__(self, root):
        self.user_assets_dir = root
        self.media_library = MediaLibrary(root / "host", url_prefix="host")
        self.guest_media_library = MediaLibrary(root / "guest", url_prefix="guest")
        self.i18n = TranslationManager(ROOT / "locales", "en-US")
        self.workspace = SimpleNamespace(paths=SimpleNamespace(thumbnails=root / "thumbnails"))
        self.media_list = QListWidget()
        self.queue_list = QListWidget()
        self.selection_tabs = SimpleNamespace(currentIndex=lambda: 2)
        self.queue = [{"type": "text", "reference": "Live", "queue_occurrence_id": OCCURRENCE_ID}]
        self.current_queue_index = 0
        self.queue_list.addItem("Live")
        self.queue_list.setCurrentRow(0)
        self._queue_label = lambda item: item["reference"]
        self._apply_front_scene_image_selection = lambda item, *_args, **_kwargs: item
        self._html_media_uses_audio_controls = MainWindow._html_media_uses_audio_controls
        self._status_bar = Mock()
        for name in (
            "_trace_queue_preview_event", "_snapshot_queue_background_visual_style",
            "_schedule_queue_thumbnail", "_cancel_queue_thumbnail_job",
            "_refresh_queue_labels", "_refresh_front_scene_image_controls",
            "_save_session", "_reset_front_view_choice", "_load_queue_item_into_editor",
            "_cancel_quick_recall_for_manual_queue_take", "_show_item",
        ):
            setattr(self, name, Mock())

    def statusBar(self):
        return self._status_bar

    def select(self, record, owner="host"):
        self.media_list.clear()
        item = QListWidgetItem(record["title"])
        item.setData(Qt.ItemDataRole.UserRole,
                     {"media_id": record["id"], "media_source": owner})
        self.media_list.addItem(item)
        self.media_list.setCurrentRow(0)

    def queued_html(self, record):
        self.queue[0] = {
            "type": "media", "media_kind": "html", "media_id": record["id"],
            "reference": record["title"], "queue_occurrence_id": OCCURRENCE_ID,
            "html_url": self.media_library.source_url(record), "html_remember_last_view": True,
        }


class MediaQueueAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.window = QueueHarness(self.root)
        self.addCleanup(self.window.media_list.close)
        self.addCleanup(self.window.queue_list.close)
        self.host = self.window.media_library
        self.guest = self.window.guest_media_library

    def html(self, name, body, library=None, *, preferred_id=None):
        entry = self.root / name / "index.html"
        entry.parent.mkdir()
        entry.write_text("<!doctype html><html><body>" + body + "</body></html>", encoding="utf-8")
        library = self.host if library is None else library
        return library.import_packaged_html(entry, preferred_id=preferred_id)

    def approve_embed(self, library, media_id, approved):
        record = library.get(media_id)
        review = record["html_security_review"]
        review["approvals"]["external_embeds"] = approved
        library.update_html_security_review(media_id, review)

    def assert_denied(self, action, key="media.presentation_unavailable"):
        queue = copy.deepcopy(self.window.queue)
        selection = self.window.queue_list.currentRow()
        live = self.window.current_queue_index
        with patch.object(QMessageBox, "warning") as warning:
            action()
        warning.assert_called_once()
        self.assertEqual(warning.call_args.args[2], self.window.i18n.tr(key))
        self.assertEqual(self.window.queue, queue)
        self.assertEqual(self.window.queue_list.currentRow(), selection)
        self.assertEqual(self.window.queue_list.count(), len(queue))
        self.assertEqual(self.window.current_queue_index, live)
        self.window._cancel_quick_recall_for_manual_queue_take.assert_not_called()
        self.window._cancel_queue_thumbnail_job.assert_not_called()
        self.window._schedule_queue_thumbnail.assert_not_called()
        self.window._show_item.assert_not_called()
        self.window._save_session.assert_not_called()

    def test_add_next_rechecks_approval_of_retained_selection(self):
        record = self.html("embed", '<iframe src="https://example.invalid/frame"></iframe>')
        self.approve_embed(self.host, record["id"], True)
        self.window.select(record)
        self.assertEqual(self.window._selected_media_queue_item()["media_id"], record["id"])
        self.approve_embed(self.host, record["id"], False)
        self.assert_denied(self.window.add_media_next)
        self.approve_embed(self.host, record["id"], True)
        self.window.add_media_next()
        self.assertEqual(self.window.queue[1]["media_id"], record["id"])
        self.window._show_item.assert_not_called()
        self.window._save_session.assert_called_once()

    def test_add_end_rejects_blocked_record_and_preserves_file_missing_diagnostic(self):
        blocked = self.html("blocked", '<img src="https://example.invalid/image.png">')
        self.assertEqual(html_security_review_status(blocked), "blocked")
        self.window.i18n = TranslationManager(ROOT / "locales", "ru-RU")
        self.window.select(blocked)
        self.assert_denied(self.window.add_media_end)
        ready = self.html("ready", "Text")
        self.window.select(ready)
        self.host.source_path(ready).unlink()
        self.assert_denied(self.window.add_media_end, "media.missing_error")

    def test_same_id_in_other_library_is_a_replacement(self):
        host = self.html("host-item", "Text", preferred_id="shared")
        guest = self.html("guest-item", '<iframe src="https://example.invalid/frame"></iframe>',
                          self.guest, preferred_id="shared")
        self.assertEqual(host["id"], guest["id"])
        self.window.queued_html(host)
        self.window.select(guest, "guest")
        self.assert_denied(self.window.update_selected_media)
        self.assert_denied(self.window._update_and_take_prepared_selection)
        self.approve_embed(self.guest, guest["id"], True)
        self.window.update_selected_media()
        self.assertEqual(self.window.queue[0]["media_id"], host["id"])
        self.assertEqual(self.window.queue[0]["queue_occurrence_id"], OCCURRENCE_ID)
        self.assertTrue(self.window.queue[0]["_guest_media"])
        self.assertEqual(self.window.queue[0]["html_url"], self.guest.source_url(guest))
        self.window._load_queue_item_into_editor.assert_called_once()
        editor_item = self.window._load_queue_item_into_editor.call_args.args[0]
        self.assertTrue(editor_item["_guest_media"])
        self.assertEqual(editor_item["html_url"], self.guest.source_url(guest))
        self.window._show_item.assert_not_called()

    def test_update_and_take_checks_actual_new_bake_and_keeps_old_on_denial(self):
        entry = self.root / "named" / "index.html"
        entry.parent.mkdir()
        entry.write_text('<iframe src="https://example.invalid/frame"></iframe>', encoding="utf-8")
        (entry.parent / "crs-scene.json").write_text(json.dumps({
            "schema": "chi-rho-studio.scene", "version": 1,
            "package_id": "org.example.maps", "package_version": "1.0.0",
            "uses": [], "controls": [{"id": "place", "type": "text", "default": "A"}],
        }), encoding="utf-8")
        source = self.host.import_html(entry)
        assets = self.root / "assets"
        assets.mkdir()
        self.host.save_named_draft(source["id"], "Map", {"place": "A"})
        old = bake_html_scene_media(self.host, source["id"], user_assets_dir=assets)
        self.host.save_named_draft(source["id"], "Map", {"place": "B"})
        latest = bake_html_scene_media(self.host, source["id"], user_assets_dir=assets)
        self.assertNotEqual(old["id"], latest["id"])
        self.approve_embed(self.host, old["id"], True)
        self.assertEqual(html_security_review_status(self.host.get(latest["id"])), "needs_approval")
        self.window.queued_html(old)
        self.window.select(old)
        self.assert_denied(self.window._update_and_take_prepared_selection)
        self.assert_denied(self.window.update_selected_media)
        self.assert_denied(self.window.add_media_end)
        self.approve_embed(self.host, latest["id"], True)
        path = self.host.source_path(latest)
        held = path.with_suffix(".held")
        path.rename(held)
        try:
            self.assert_denied(self.window.update_selected_media, "media.missing_error")
        finally:
            held.rename(path)
        self.window._update_and_take_prepared_selection()
        self.assertEqual(self.window.queue[0]["media_id"], latest["id"])
        self.assertEqual(self.window.queue[0]["queue_occurrence_id"], OCCURRENCE_ID)
        self.assertEqual(self.window.queue[0]["html_url"], self.host.source_url(latest))
        self.window._show_item.assert_called_once_with(self.window.queue[0])
        self.window._save_session.assert_called_once()

    def test_updating_same_saved_media_does_not_apply_new_admission_policy(self):
        record = self.html("embed", '<iframe src="https://example.invalid/frame"></iframe>')
        self.window.queued_html(record)
        self.window.select(record)
        self.assertEqual(html_security_review_status(record), "needs_approval")
        self.window.update_selected_media()
        self.assertEqual(self.window.queue[0]["media_id"], record["id"])
        self.assertEqual(self.window.queue[0]["queue_occurrence_id"], OCCURRENCE_ID)
        self.window._show_item.assert_not_called()
        self.window._save_session.assert_called_once()

    def test_same_id_conflict_requires_explicit_admitted_replacement(self):
        window = self.window
        record = self.html("embed", '<iframe src="https://example.invalid/frame"></iframe>')
        original = self.html("original", "<p>Original</p>", self.guest)
        window.queued_html(record)
        window.queue[0][UNRESOLVED_MEDIA_IDENTITY] = {
            "kind": "html", "sha256": original["package_checksum_sha256"],
        }
        window.select(record)
        window.selection_tabs.setCurrentIndex = Mock()
        window._refresh_media_library = Mock()
        window._media_selected = Mock()
        window._loading_queue_media_editor = False
        window._sync_media_queue_editor = MainWindow._sync_media_queue_editor.__get__(window)
        window.media_audio_editor = Mock()
        window.media_save_defaults_button = Mock()
        window._queue_media_repair_message = MainWindow._queue_media_repair_message.__get__(window)
        window._set_media_queue_info_text = Mock()
        MainWindow._load_media_queue_item_into_editor(window, window.queue[0])
        self.assertEqual(window.media_list.currentRow(), -1)
        window._refresh_media_library.assert_not_called()
        window._set_media_queue_info_text.assert_called_once_with(
            window.i18n.tr("queue.media_identity_repair_tooltip"),
        )

        window.select(record)
        self.assert_denied(window.update_selected_media)
        self.assert_denied(window._update_and_take_prepared_selection)
        self.approve_embed(self.host, record["id"], True)
        window._update_and_take_prepared_selection()
        self.assertNotIn(UNRESOLVED_MEDIA_IDENTITY, window.queue[0])
        self.assertEqual(window.queue[0]["media_id"], record["id"])
        self.assertEqual(window.queue[0]["queue_occurrence_id"], OCCURRENCE_ID)
        window._show_item.assert_called_once_with(window.queue[0])
        window._load_queue_item_into_editor.assert_called_once()
        rebound = window._load_queue_item_into_editor.call_args.args[0]
        self.assertNotIn(UNRESOLVED_MEDIA_IDENTITY, rebound)
        self.assertEqual(rebound["html_url"], self.host.source_url(record))
        window._save_session.assert_called_once()

    def test_editing_a_matching_occurrence_retains_its_expected_identity(self):
        window = self.window
        record = self.html("exact", "<p>Original</p>")
        window.queued_html(record)
        identity = {"kind": "html", "sha256": record["package_checksum_sha256"]}
        window.queue[0][UNRESOLVED_MEDIA_IDENTITY] = identity
        window.select(record)
        window.update_selected_media()
        self.assertEqual(window.queue[0][UNRESOLVED_MEDIA_IDENTITY], identity)
        window._save_session.assert_called_once()


if __name__ == "__main__":
    unittest.main()
