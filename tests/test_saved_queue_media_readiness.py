"""Check exact saved Media and the operator's navigation through repair rows."""

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QLabel, QListWidget, QListWidgetItem, QPushButton, QStyle,
    QStyleOptionViewItem,
)

from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.idle_branding import CRS_IDLE_LAYOUT
from chi_rho_studio.main_window import LocalHtmlPreloadTracker, MainWindow, ServiceQueueList
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.media_bake_indicator import queue_repair_icon, rebake_oven_icon
from chi_rho_studio.queue_media_readiness import UNRESOLVED_MEDIA_IDENTITY
from chi_rho_studio.service_plans import load_service_plan, save_service_plan
from chi_rho_studio.state import OutputState
from chi_rho_studio.queue_thumbnails import assign_new_occurrence_id


class Window:
    for name in (
        "take_next", "previous_item", "show_selected_queue_item",
        "_allow_saved_queue_take", "_hold_queue_item_for_repair", "_queue_repair_row",
        "_saved_queue_media_issue", "_queue_detached_media_record", "_queue_media_repair_message", "_queue_label",
        "_refresh_queue_labels", "_refresh_queue_repair_notice", "_queue_selection_changed",
        "_resolve_queue_media", "_refresh_local_html_preload", "_local_html_preload_url_for_item",
        "_playable_queue_index", "_enqueue_queue_thumbnail", "_save_session",
        "_restore_queue_from_session_payload", "_normalize_loaded_queue_item",
        "_migrate_queue_media_item", "_recover_modal_dialog_after_activation",
        "_update_and_take_prepared_selection",
        "_service_plan_open_warnings", "_apply_opened_service_plan_output",
        "_apply_startup_output", "_take_automatic_queue_row",
        "_cancel_pending_internal_output_change", "_reset_live_outputs_to_idle",
        "_restore_host_session_after_guest", "_clear_guest_plan_state", "_replace_queue_contents",
        "_remove_guest_session_root", "_guest_sessions_root",
        "_queue_thumbnail_directory", "_delete_active_queue_thumbnails",
    ):
        locals()[name] = getattr(MainWindow, name)

    def __init__(self, root):
        self.user_assets_dir = root / "media"
        self.media_library = MediaLibrary(self.user_assets_dir)
        self.guest_media_library = None
        self.guest_session_root = None
        self._guest_bulk_thumbnail_ids = set()
        self.i18n = TranslationManager(Path(__file__).resolve().parents[1] / "locales")
        self.queue_list = QListWidget()
        self.queue_list.currentRowChanged.connect(self._queue_selection_changed)
        self.passage_boundary_label = QLabel()
        self.state = OutputState()
        self.workspace = SimpleNamespace(paths=SimpleNamespace(thumbnails=root / "thumbnails"))
        self._queue_repair_icon = queue_repair_icon()
        self._queue_newer_bake_icon = rebake_oven_icon(color="#4e9fd1")
        self._detached_media = {}
        self._loading_session = self._restart_in_progress = False
        self.session_path = root / "session.json"
        self.current_queue_index = -1
        self.queue = []
        self.scene_styles = {}
        self.shown = []
        self._bible_queue_issues = lambda item: {}
        self._settings_snapshot = lambda: {}
        self._active_verse_details = lambda: (self.state.snapshot(), [], 0, "")
        for name in (
            "_raise_active_modal_dialog", "_refresh_queue_remove_reminder",
            "_refresh_bible_queue_health_cache", "_refresh_quick_recall_availability",
            "_trace_queue_preview_event", "_refresh_queue_divider_editor",
            "_sync_shared_queue_actions", "_load_queue_item_into_editor",
            "_cancel_quick_recall_for_manual_queue_take", "_set_idle_button",
            "_update_window_title", "_set_queue_thumbnail_busy",
        ):
            setattr(self, name, Mock())
        self.cef_custom_html = SimpleNamespace(enqueue_queue_thumbnail=Mock())
        self._queue_thumbnail_renderer_state = Mock(return_value={})
        self.statusBar = Mock(return_value=Mock())

    def _is_guest_plan(self):
        return self.guest_media_library is not None

    def _refresh_active_verse_label(self):
        self.passage_boundary_label.setText("Normal notice")

    def _boundary_notice_style(self, active):
        return ""

    def _show_item(self, item):
        self.shown.append(item)
        if item["type"] == "media":
            item = dict(self._resolve_queue_media(item), type="announcement")
        self.state.show(item)

    def set_queue(self, rows, live):
        self._loading_session = True
        try:
            self.current_queue_index = live
            self.queue = rows
            self.queue_list.clear()
            for item in rows:
                assign_new_occurrence_id(item)
                self.queue_list.addItem(self._queue_label(item))
            self.queue_list.setCurrentRow(live)
        finally:
            self._loading_session = False
        if live >= 0:
            self._show_item(rows[live])
            self.shown.clear()
        else:
            self.state.set_idle(True)
        self._refresh_queue_labels(force=True)

    def reactivate(self):
        self._recover_modal_dialog_after_activation(Qt.ApplicationState.ApplicationActive)
        QApplication.processEvents()


class SavedQueueMediaReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.window = Window(self.root)
        self.addCleanup(self.window.queue_list.close)
        self.addCleanup(self.window.passage_boundary_label.close)
        self.library = self.window.media_library

    def html(self, name, text, library=None, preferred_id=None):
        folder = self.root / name
        folder.mkdir()
        entry = folder / "index.html"
        entry.write_text(text, encoding="utf-8")
        library = self.library if library is None else library
        return library.import_packaged_html(entry, title=name, preferred_id=preferred_id)

    def approve(self, record, approved, library=None):
        library = self.library if library is None else library
        review = library.get(record["id"])["html_security_review"]
        review["approvals"]["external_embeds"] = approved
        library.update_html_security_review(record["id"], review)

    def row(self, record, library=None, guest=False):
        library = self.library if library is None else library
        kind = record["kind"]
        url = library.source_url(record)
        return {
            "type": "media", "media_kind": kind, "media_id": record["id"],
            "reference": record["title"], "source_snapshot": record["source"],
            "media_url": url, kind + "_url": url, **({"_guest_media": True} if guest else {}),
        }

    def assert_live(self, reference, content_revision, row, verse=0):
        self.assertEqual(self.window.current_queue_index, row)
        snapshot = self.window.state.snapshot()
        self.assertEqual(snapshot["reference"], reference)
        self.assertEqual(snapshot["content_revision"], content_revision)
        self.assertEqual(snapshot["active_verse_index"], verse)

    def test_plan_open_diagnoses_exact_restored_occurrences_using_local_review(self):
        author = MediaLibrary(self.root / "author")
        blocked = self.html("Blocked", '<img src="https://example.invalid/p.png">', author)
        pending = self.html("Needs local approval", '<iframe src="https://example.invalid/f"></iframe>', author)
        self.approve(pending, True, author)
        legacy = self.library.items_root / "legacy" / "index.html"
        legacy.parent.mkdir(parents=True)
        legacy.write_text("<p>Legacy HTML</p>", encoding="utf-8")
        rows = [
            self.row(blocked, author),
            dict(self.row(blocked, author), reference="Repeated blocked"),
            self.row(pending, author),
            {"type": "media", "media_kind": "html", "reference": "Unreviewed",
             "html_url": "/user-assets/items/legacy/index.html"},
            {"type": "media", "media_kind": "video", "reference": "Missing",
             "video_url": "/user-assets/missing.mp4"},
        ]
        plan = self.root / "readiness.chirho"
        save_service_plan(plan, name="Readiness", queue=rows, app_version="0.15.1jp",
                          media_library=author)
        result = load_service_plan(plan, media_library=self.library, defer_media_readiness=True)
        self.assertEqual(result["imported_assets"], 2)
        self.assertEqual(result["warnings"], [])
        window = self.window
        for row in result["queue"]:
            window._normalize_loaded_queue_item(row)
        window.set_queue(result["queue"], live=-1)
        occurrences = [dict(row) for row in window.queue]
        self.assertEqual([window._saved_queue_media_issue(row) for row in window.queue],
                         ["blocked", "blocked", "needs_approval", "unreviewed", "missing"])
        self.assertEqual(window._service_plan_open_warnings(result), [
            f"{window._queue_label(row)}\n{window._queue_media_repair_message(issue)}"
            for row, issue in zip(
                (window.queue[0], *window.queue[2:]),
                ("blocked", "needs_approval", "unreviewed", "missing"),
            )
        ])
        self.assertEqual(window.queue, occurrences)
        window.i18n.set_locale("ru-RU")
        russian = window._service_plan_open_warnings(result)
        self.assertEqual(len(russian), 4)
        self.assertIn(window.i18n.tr("media.html_security_blocked"), russian[0])
        self.assertIn(window.i18n.tr("media.html_security_needs_approval"), russian[1])
        self.approve(pending, True)
        local = load_service_plan(plan, media_library=self.library, defer_media_readiness=True)
        window.set_queue(local["queue"], live=-1)
        self.assertEqual(local["imported_assets"], 0)
        self.assertEqual(len(window._service_plan_open_warnings(local)), 3)
        scripture = load_service_plan(plan, media_library=None, restore_media=False,
                                      defer_media_readiness=True)
        self.assertEqual(scripture["imported_assets"], 0)
        self.assertEqual(window._service_plan_open_warnings(scripture, check_media=False), [])

    def test_failed_archive_restore_reports_original_error_once(self):
        author = MediaLibrary(self.root / "author")
        media = self.html("Article", "<p>Article</p>", author)
        original = self.root / "complete.chirho"
        damaged = self.root / "damaged.chirho"
        rows = [self.row(media, author), dict(self.row(media, author), reference="Repeat")]
        save_service_plan(original, name="Article", queue=rows, app_version="0.15.1jp",
                          media_library=author)
        with ZipFile(original) as source, ZipFile(damaged, "w") as target:
            omitted = [name for name in source.namelist() if name.endswith("/index.html")]
            self.assertEqual(len(omitted), 1)
            for name in source.namelist():
                if name not in omitted:
                    target.writestr(name, source.read(name))
        result = load_service_plan(damaged, media_library=self.library, defer_media_readiness=True)
        self.assertEqual([row["media_id"] for row in result["queue"]], [media["id"]] * 2)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("Could not restore media Article:", result["warnings"][0])
        self.window.set_queue(result["queue"], live=-1)
        technical, readiness = self.window._service_plan_open_warnings(result)
        self.assertEqual(technical, result["warnings"][0])
        self.assertIn(self.window._queue_media_repair_message("identity"), readiness)

    def test_unresolved_identity_survives_restore_restart_and_save_as(self):
        author = MediaLibrary(self.root / "author")
        window = self.window
        self.prepare_automatic_output()
        for kind, filename in (("html", "index.html"), ("image", "art.png"), ("video", "clip.mp4")):
            with self.subTest(kind=kind):
                def media_at(library, folder, content):
                    folder.mkdir()
                    source = folder / filename
                    source.write_bytes(content)
                    if kind == "html":
                        return library.import_packaged_html(source, preferred_id=kind)
                    return library.import_packaged_file(source, kind=kind, preferred_id=kind)

                expected = media_at(author, self.root / f"{kind}-expected", b"Original")
                wrong = media_at(self.library, self.root / f"{kind}-wrong", b"Different")
                self.assertEqual(expected["id"], wrong["id"])
                self.assertEqual(author.source_url(expected), self.library.source_url(wrong))
                original = self.root / f"{kind}-original.chirho"
                damaged = self.root / f"{kind}-damaged.chirho"
                saved = self.root / f"{kind}-saved-as.chirho"
                ready = {"type": "text", "reference": "Later", "text": "Later"}
                save_service_plan(original, name="Original", queue=[self.row(expected, author), ready],
                                  app_version="0.15.1jp", media_library=author)
                with ZipFile(original) as source, ZipFile(damaged, "w") as target:
                    for name in source.namelist():
                        if not name.startswith("assets/media/"):
                            target.writestr(name, source.read(name))

                result = load_service_plan(damaged, media_library=self.library, defer_media_readiness=True)
                self.assertEqual(result["imported_assets"], 0)
                self.assertTrue(result["warnings"])
                window.set_queue(result["queue"], live=-1)
                row = window.queue[0]
                checksum_field = "package_checksum_sha256" if kind == "html" else "checksum_sha256"
                identity = {"kind": kind, "sha256": expected[checksum_field]}
                self.assertEqual(row[UNRESOLVED_MEDIA_IDENTITY], identity)
                self.assertEqual(window._saved_queue_media_issue(row), "identity")
                self.assertNotIn(kind + "_url", window._resolve_queue_media(row))
                self.assertFalse(window._local_html_preload_url_for_item(row))
                window._apply_opened_service_plan_output()
                self.assertEqual(window.queue_list.currentRow(), 0)
                self.assertTrue(window.state.is_idle())
                window.show_selected_queue_item()
                MainWindow._show_item_now(window, row)
                self.assertTrue(window.state.is_idle())
                self.assertEqual(window.shown, [])
                window._save_session()

                restarted = Window(self.root)
                self.addCleanup(restarted.queue_list.close)
                self.addCleanup(restarted.passage_boundary_label.close)
                restarted._loading_session = True
                restarted._restore_queue_from_session_payload(json.loads(window.session_path.read_bytes()))
                restarted._loading_session = False
                self.assertEqual(restarted.queue[0][UNRESOLVED_MEDIA_IDENTITY], identity)
                self.assertEqual(restarted._saved_queue_media_issue(restarted.queue[0]), "identity")
                self.prepare_automatic_output(restarted)
                restarted.startup_mode = "restore_last"
                restarted._apply_startup_output()
                self.assertTrue(restarted.state.is_idle())
                self.assertEqual(restarted.queue_list.currentRow(), 0)

                # A valid occurrence of the conflicting ID is already in this
                # save. It must not supply the unresolved row's asset reference.
                save_result = save_service_plan(
                    saved, name="Saved", queue=[self.row(wrong), *restarted.queue],
                    app_version="0.15.1jp", media_library=self.library,
                )
                self.assertEqual(save_result["missing_assets"], [row["reference"]])
                with ZipFile(saved) as archive:
                    manifest = json.loads(archive.read("manifest.json"))
                    queue = json.loads(archive.read("queue.json"))["queue"]
                    self.assertEqual(len(manifest["assets"]), 1)
                    self.assertNotIn("portable_media_asset", queue[1])
                reopened = load_service_plan(saved, media_library=self.library, defer_media_readiness=True)
                self.assertNotIn(UNRESOLVED_MEDIA_IDENTITY, reopened["queue"][0])
                self.assertEqual(reopened["queue"][1][UNRESOLVED_MEDIA_IDENTITY], identity)
                self.assertEqual(window._saved_queue_media_issue(reopened["queue"][1]), "identity")

                intact = load_service_plan(original, media_library=self.library, defer_media_readiness=True)
                self.assertNotEqual(intact["queue"][0]["media_id"], wrong["id"])
                self.assertEqual(self.library.get(wrong["id"])[checksum_field], wrong[checksum_field])
                self.library.relink(wrong["id"], author.source_path(expected))
                self.assertEqual(window._saved_queue_media_issue(row), "")
                exact = load_service_plan(damaged, media_library=self.library, defer_media_readiness=True)
                self.assertEqual(exact["warnings"], [])
                self.assertEqual(exact["imported_assets"], 0)
                self.assertEqual(exact["queue"][0]["media_id"], wrong["id"])
                window.take_next()
                self.assertEqual(window.state.snapshot()["reference"], "Later")
                window.shown.clear()

    def test_preserved_identity_accepts_detached_host_record_and_isolates_guest(self):
        window = self.window
        host = self.html("Original", "<p>Original</p>", preferred_id="shared")
        row = self.row(host)
        row[UNRESOLVED_MEDIA_IDENTITY] = {"kind": "html", "sha256": host["package_checksum_sha256"]}
        self.library.remove(host["id"], delete_files=False)
        window._detached_media["shared"] = {"records": {"shared": host}}
        self.assertEqual(window._saved_queue_media_issue(row), "")
        self.assertEqual(window._resolve_queue_media(row)["html_url"], row["html_url"])
        path = self.root / "detached.chirho"
        result = save_service_plan(path, name="Detached", queue=[row, dict(row)],
                                   app_version="0.15.1jp", media_library=self.library,
                                   detached_media_records={"shared": host})
        self.assertEqual(result["missing_assets"], [])
        with ZipFile(path) as archive:
            self.assertEqual(len(json.loads(archive.read("manifest.json"))["assets"]), 1)

        guest = MediaLibrary(window.user_assets_dir / ".guest-session" / "guest",
                             url_prefix=".guest-session/guest")
        window.guest_media_library = guest
        conflicting = self.html("Guest", "<p>Different</p>", guest, preferred_id="shared")
        guest_row = self.row(conflicting, guest, guest=True)
        guest_row[UNRESOLVED_MEDIA_IDENTITY] = row[UNRESOLVED_MEDIA_IDENTITY]
        self.assertEqual(window._saved_queue_media_issue(guest_row), "identity")
        self.assertNotIn("html_url", window._resolve_queue_media(guest_row))
        result = save_service_plan(self.root / "guest.chirho", name="Guest", queue=[guest_row],
                                   app_version="0.15.1jp", media_library=self.library,
                                   guest_media_library=guest, detached_media_records={"shared": host})
        self.assertEqual(result["missing_assets"], [guest_row["reference"]])

    def test_declared_asset_without_metadata_cannot_fall_back_to_its_id(self):
        local = self.html("Local", "<p>Local</p>")
        original = self.root / "original.chirho"
        missing_metadata = self.root / "missing-metadata.chirho"
        save_service_plan(original, name="Original", queue=[self.row(local)],
                          app_version="0.15.1jp", media_library=self.library)
        with ZipFile(original) as source, ZipFile(missing_metadata, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "manifest.json":
                    manifest = json.loads(data)
                    manifest["assets"] = []
                    data = json.dumps(manifest)
                target.writestr(name, data)
        result = load_service_plan(
            missing_metadata, media_library=self.library, defer_media_readiness=True,
        )
        self.assertIn("Missing packaged media metadata", result["warnings"][0])
        row = result["queue"][0]
        self.assertEqual(row[UNRESOLVED_MEDIA_IDENTITY], {})
        self.assertEqual(self.window._saved_queue_media_issue(row), "identity")

    def prepare_automatic_output(self, window=None):
        window = self.window if window is None else window
        window._html_preload_tracker = LocalHtmlPreloadTracker(window.state)
        window._html_preload_tracker.log_preload = Mock()
        window._obs_midpoint_timer = Mock()
        window._obs_midpoint_timer.isActive.return_value = True
        window._pending_internal_output_change = Mock()
        window._pending_internal_output_item = {}
        window._pending_internal_output_scene = "Old Take"
        window.default_bible = "WEB"
        window.parallel_layout = "stacked"
        window.idle_title = "Idle title"
        window.idle_subtitle = ""
        window.idle_layout = CRS_IDLE_LAYOUT
        window.idle_image_fit = "contain"
        window.idle_show_title = True
        window.idle_show_subtitle = False
        window.obs_idle_scene = "CRS Idle"
        window._effective_idle_logo_url = lambda: ""
        for name in ("_clear_quick_output_toggle", "_clear_quick_recall",
                     "_apply_output_settings", "_set_output_content_pending", "_switch_obs_scene",
                     "_set_blank_button", "_set_transparent_button", "_update_scroll_controls",
                     "_reconcile_detached_media"):
            setattr(window, name, Mock())

    def test_open_unavailable_first_row_retires_previous_scene_and_waits(self):
        window = self.window
        prior = self.html("Previous plan", "<p>Previous</p>")
        missing = self.html("Missing", "<p>Missing</p>")
        self.library.source_path(missing).unlink()
        pending = self.html("Pending", '<iframe src="https://example.invalid/f"></iframe>')
        ready = {"type": "text", "reference": "Ready", "text": "Ready"}
        rows = [{"type": "divider", "reference": "Opening"}, self.row(missing),
                self.row(pending), ready]
        window.set_queue(rows, live=-1)
        window._show_item(self.row(prior))
        window.shown.clear()
        prior_url = self.library.source_url(prior)
        window.state.set_local_html_preload(prior_url)
        self.prepare_automatic_output()

        window._apply_opened_service_plan_output()

        idle = window.state.snapshot()
        self.assertTrue(idle["idle"])
        self.assertNotEqual(idle.get("html_url"), prior_url)
        self.assertFalse(idle["local_html_preload_url"])
        self.assertEqual(window._html_preload_tracker.last_retired_source, prior_url)
        window._switch_obs_scene.assert_called_once_with("CRS Idle")
        window._obs_midpoint_timer.stop.assert_called_once()
        self.assertIsNone(window._pending_internal_output_change)
        self.assertIsNone(window._pending_internal_output_item)
        self.assertEqual(window.current_queue_index, -1)
        self.assertEqual(window.queue_list.currentRow(), 1)
        self.assertEqual(window._queue_repair_row(), 1)
        self.assertEqual(window.passage_boundary_label.text(),
                         window.i18n.tr("queue.media_repair_idle_notice"))
        self.assertEqual(window.shown, [])
        window.take_next()
        self.assertEqual(window.queue_list.currentRow(), 2)
        self.assertEqual(window.state.snapshot()["content_revision"], idle["content_revision"])
        window.take_next()
        self.assertEqual(window.shown, [ready])
        self.assertEqual(window.queue, rows)

    def test_startup_restore_last_holds_the_saved_row_and_retains_idle(self):
        window = self.window
        missing = self.html("Unavailable at startup", "<p>Missing</p>")
        self.library.source_path(missing).unlink()
        rows = [{"type": "text", "reference": "First", "text": "First"}, self.row(missing),
                {"type": "text", "reference": "Later", "text": "Later"}]
        window.set_queue(rows, live=-1)
        window.current_queue_index = 1
        window.startup_mode = "restore_last"
        self.prepare_automatic_output()
        window._apply_startup_output()
        self.assertTrue(window.state.is_idle())
        self.assertEqual(window.queue_list.currentRow(), 1)
        self.assertEqual(window.shown, [])
        window.take_next()
        self.assertEqual(window.shown, [rows[2]])

    def test_guest_close_retires_guest_output_before_delayed_asset_removal(self):
        window = self.window
        host = self.html("Host item", "<p>Host</p>", preferred_id="same-id")
        self.library.source_path(host).unlink()
        guest = MediaLibrary(window.user_assets_dir / ".guest-session" / "guest",
                             url_prefix=".guest-session/guest")
        guest_item = self.html("Guest item", "<p>Guest</p>", guest, preferred_id="same-id")
        self.assertEqual(host["id"], guest_item["id"])
        window.guest_media_library = guest
        window.guest_session_root = guest.root
        window.set_queue([self.row(guest_item, guest, guest=True)], live=0)
        self.prepare_automatic_output()
        window._guest_host_session_snapshot = {
            "queue": [self.row(host)],
            "current_queue_index": 0,
            "selected_queue_row": 0,
        }
        window.startup_mode = "restore_last"
        window.workspace.paths.thumbnails.mkdir()
        window.template_manager = Mock()
        window.server = Mock()
        window._session_uses_startup_plan = lambda: False
        window._session_restores_queue = lambda: True
        child = Mock()
        child.release_assets.return_value = False
        window.presentation_windows = [child]
        for name in ("_set_settings", "_cancel_all_queue_thumbnail_jobs",
                     "_retire_guest_media_thumbnails", "_clear_foreign_plan_review_notice",
                     "_refresh_service_mode_indicator", "_load_translations",
                     "_refresh_hymn_results", "_refresh_service_plan_template_actions",
                     "_refresh_media_library"):
            setattr(window, name, Mock())
        with patch("chi_rho_studio.main_window.QTimer.singleShot") as schedule:
            window._restore_host_session_after_guest()

        self.assertTrue(window.state.is_idle())
        self.assertFalse(window.state.snapshot()["html_url"])
        self.assertIsNone(window.guest_media_library)
        self.assertEqual(window._queue_repair_row(), 0)
        saved = json.loads(window.session_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["current_queue_index"], -1)
        self.assertEqual(saved["queue"][0]["media_id"], host["id"])
        self.assertNotIn("_guest_media", saved["queue"][0])
        self.assertTrue(guest.root.is_dir())
        child.release_assets.assert_not_called()
        schedule.assert_called_once()
        delay, remove = schedule.call_args.args
        self.assertEqual(delay, 1000)
        remove()
        child.release_assets.assert_called_once_with(guest.root)
        self.assertTrue(guest.root.is_dir())
        child.release_assets.return_value = True
        remove()
        self.assertFalse(guest.root.exists())
        self.assertIsNotNone(self.library.get(host["id"]))

    def test_space_and_next_visit_each_unavailable_row_before_taking_valid_item(self):
        missing = self.html("Missing", "<p>Missing</p>")
        self.library.source_path(missing).unlink()
        pending = self.html("Pending", '<iframe src="https://example.invalid/frame"></iframe>')
        rows = [{"type": "bible", "reference": "Opening", "verses": [{"text": "A"}, {"text": "B"}]},
                {"type": "divider", "reference": "Divider"}, self.row(missing), self.row(pending),
                {"type": "hymn", "reference": "Last"}]
        self.window.set_queue(rows, live=0)
        self.window.state.set_scroll_mode("verse_by_verse")
        self.assertTrue(self.window.state.set_active_verse_index(1))
        self.window._save_session()
        original = self.window.session_path.read_bytes()
        revision = self.window.state.snapshot()["content_revision"]
        window = self.window
        # Exercise the real shortcut callback with an offscreen shortcut target.
        for name in ("quick_live", "_focus_bible_quick_add", "remove_queue_item",
                     "navigate_to_top", "_refresh_pending_output_settings", "_focus_output_preview"):
            setattr(window, name, Mock())
        shortcut = QShortcut(QKeySequence("Space"), window.queue_list)
        shortcut.activated.connect(MainWindow._operator_shortcut_callback(window, "take_next"))
        next_button = QPushButton("NEXT ITEM", window.queue_list)
        next_button.clicked.connect(window.take_next)
        window.queue_list.show()
        window.queue_list.setFocus()
        self.app.processEvents()
        QTest.keyClick(window.queue_list, Qt.Key.Key_Space)
        self.assertEqual(window.queue_list.currentRow(), 2)
        self.assert_live("Opening", revision, 0, verse=1)
        next_button.click()
        self.assertEqual(window.queue_list.currentRow(), 3)
        self.assert_live("Opening", revision, 0, verse=1)
        self.assertEqual(window.session_path.read_bytes(), original)
        self.assertEqual(window.passage_boundary_label.text(), window.i18n.tr("queue.media_repair_notice"))
        self.assertEqual(window.queue_list.item(2).icon().cacheKey(), window._queue_repair_icon.cacheKey())
        self.assertEqual(window.queue_list.item(2).text(), window._queue_label(rows[2]))
        self.assertIn("Needs approval", window.queue_list.item(3).toolTip())
        window._cancel_quick_recall_for_manual_queue_take.assert_not_called()
        QTest.keyClick(window.queue_list, Qt.Key.Key_Space)
        self.assertEqual(window.queue_list.currentRow(), 4)
        self.assertEqual(window.state.snapshot()["reference"], "Last")
        self.assertEqual(window.shown, [rows[-1]])
        self.assertEqual(window.passage_boundary_label.text(), "Normal notice")
        self.assertEqual(len(window.queue), len(rows))
        self.assertEqual(json.loads(window.session_path.read_bytes())["current_queue_index"], 4)

    def test_previous_and_show_selected_hold_output_and_keep_idle(self):
        missing = self.html("Missing", "<p>Missing</p>")
        self.library.source_path(missing).unlink()
        rows = [{"type": "hymn", "reference": "Beginning"}, self.row(missing),
                {"type": "bible", "reference": "Live"}]
        self.window.set_queue(rows, live=2)
        revision = self.window.state.snapshot()["content_revision"]
        self.window.previous_item()
        self.assertEqual(self.window.queue_list.currentRow(), 1)
        self.window.show_selected_queue_item()
        self.assert_live("Live", revision, 2)
        self.window.previous_item()
        self.assertEqual(self.window.state.snapshot()["reference"], "Beginning")

        self.window.set_queue([self.row(missing), rows[2]], live=-1)
        self.window.take_next()
        self.assertEqual(self.window.queue_list.currentRow(), 0)
        self.assertTrue(self.window.state.is_idle())
        self.assertEqual(self.window.current_queue_index, -1)
        self.window.take_next()
        self.assertEqual(self.window.state.snapshot()["reference"], "Live")

    def test_file_and_approval_recovery_refresh_feedback_without_a_take(self):
        missing = self.html("Missing", "<p>Missing</p>")
        path = self.library.source_path(missing)
        data = path.read_bytes()
        path.unlink()
        pending = self.html("Pending", '<iframe src="https://example.invalid/frame"></iframe>')
        window = self.window
        window.set_queue([self.row(missing), self.row(pending)], live=-1)
        window.take_next()
        path.write_bytes(data)
        self.approve(pending, True)
        window.reactivate()
        for index in (0, 1):
            item = window.queue_list.item(index)
            self.assertTrue(item.icon().isNull())
            self.assertEqual(item.toolTip(), "")
        self.assertEqual(window.shown, [])
        self.assertTrue(window.state.is_idle())
        self.assertEqual(window.passage_boundary_label.text(), "Normal notice")
        window.show_selected_queue_item()
        self.assertEqual(window.state.snapshot()["html_url"], self.library.source_url(missing))

    def test_update_and_take_cannot_publish_same_unavailable_artifact(self):
        pending = self.html("Pending", '<iframe src="https://example.invalid/frame"></iframe>')
        window = self.window
        window.set_queue([{"type": "hymn", "reference": "Live"}, self.row(pending)], live=0)
        window.queue_list.setCurrentRow(1)
        window._active_selection_type = lambda: "media"
        window._prepared_item = lambda: dict(window.queue[1])
        window._replace_selected_queue_item = Mock()
        revision = window.state.snapshot()["content_revision"]
        window._update_and_take_prepared_selection()
        window._replace_selected_queue_item.assert_not_called()
        self.assert_live("Live", revision, 0)
        self.assertEqual(window._queue_repair_row(), 1)
        self.assertEqual(window.passage_boundary_label.text(), window.i18n.tr("queue.media_repair_notice"))
        self.assertFalse(window.session_path.exists())

    def test_preload_and_thumbnail_require_readiness_at_dispatch(self):
        pending = self.html("Pending", '<iframe src="https://example.invalid/frame"></iframe>')
        window = self.window
        window.set_queue([{"type": "text", "reference": "Live"}, self.row(pending)], live=0)
        item = window.queue[1]
        window._refresh_local_html_preload()
        self.assertFalse(window.state.snapshot()["local_html_preload_url"])
        window._enqueue_queue_thumbnail(item)
        window.cef_custom_html.enqueue_queue_thumbnail.assert_not_called()
        self.approve(pending, True)
        window._refresh_local_html_preload()
        self.assertEqual(window.state.snapshot()["local_html_preload_url"], self.library.source_url(pending))
        window._enqueue_queue_thumbnail(item)
        window.cef_custom_html.enqueue_queue_thumbnail.assert_called_once()
        revision = window.state.snapshot()["content_revision"]
        self.approve(pending, False)
        window.reactivate()
        self.assertFalse(window.state.snapshot()["local_html_preload_url"])
        self.assert_live("Live", revision, 0)

    def test_exact_older_ready_bake_keeps_revision_and_repair_icon_precedence(self):
        package = self.root / "package"
        package.mkdir()
        entry = package / "index.html"
        entry.write_text("<p>Map</p>", encoding="utf-8")
        (package / "crs-scene.json").write_text(json.dumps({
            "schema": "chi-rho-studio.scene", "version": 1,
            "package_id": "org.example.maps", "package_version": "1.0.0", "uses": [],
            "controls": [{"id": "place", "type": "text", "default": "A"}],
        }), encoding="utf-8")
        source = self.library.import_html(entry)
        assets = self.root / "assets"
        assets.mkdir()
        self.library.save_named_draft(source["id"], "Map", {"place": "A"})
        old = bake_html_scene_media(self.library, source["id"], user_assets_dir=assets)
        self.library.save_named_draft(source["id"], "Map", {"place": "B"})
        new = bake_html_scene_media(self.library, source["id"], user_assets_dir=assets)
        window = self.window
        window.set_queue([self.row(old)], live=-1)
        row = window.queue_list.item(0)
        self.assertEqual(row.icon().cacheKey(), window._queue_newer_bake_icon.cacheKey())
        original = self.library.source_path(old).read_bytes()
        self.library.source_path(old).unlink()
        window.take_next()
        self.assertEqual(row.icon().cacheKey(), window._queue_repair_icon.cacheKey())
        self.assertIn("Newer bake available", row.toolTip())
        self.assertIn("missing", row.toolTip())
        self.library.source_path(old).write_bytes(original)
        window.reactivate()
        self.assertEqual(row.icon().cacheKey(), window._queue_newer_bake_icon.cacheKey())
        window.show_selected_queue_item()
        self.assertEqual(window.state.snapshot()["html_url"], self.library.source_url(old))
        self.assertNotEqual(window.state.snapshot()["html_url"], self.library.source_url(new))
        plan = self.root / "older-bake.chirho"
        save_service_plan(plan, name="Older bake", queue=window.queue,
                          app_version="0.15.1jp", media_library=self.library)
        opened = load_service_plan(plan, media_library=self.library, defer_media_readiness=True)
        window.set_queue(opened["queue"], live=-1)
        self.assertEqual(window._service_plan_open_warnings(opened), [])
        window._apply_opened_service_plan_output()
        self.assertEqual(window.state.snapshot()["html_url"], self.library.source_url(old))
        self.assertEqual(window.queue[0]["media_id"], old["id"])

    def test_guest_and_detached_records_keep_ownership_and_legacy_files_work(self):
        host_record = self.html("Host", "<p>Host</p>", preferred_id="shared")
        window = self.window
        guest = MediaLibrary(window.user_assets_dir / ".guest-session" / "guest",
                             url_prefix=".guest-session/guest")
        window.guest_media_library = guest
        guest_record = self.html("Guest", '<iframe src="https://example.invalid/frame"></iframe>',
                                 guest, preferred_id="shared")
        guest_row = self.row(guest_record, guest, guest=True)
        self.assertEqual(window._saved_queue_media_issue(guest_row), "needs_approval")
        self.approve(guest_record, True, guest)
        self.assertFalse(window._saved_queue_media_issue(guest_row))
        guest.remove(guest_record["id"], delete_files=False)
        self.assertEqual(window._saved_queue_media_issue(guest_row), "unreviewed")
        self.assertEqual(window._saved_queue_media_issue(dict(guest_row, _guest_media=False, media_id="")),
                         "missing")
        window.guest_media_library = None
        self.assertEqual(window._saved_queue_media_issue(guest_row), "missing")

        self.library.remove(host_record["id"], delete_files=False)
        host_row = self.row(host_record)
        self.assertEqual(window._saved_queue_media_issue(host_row), "unreviewed")
        window._detached_media["shared"] = {"records": {"shared": host_record}}
        self.assertFalse(window._saved_queue_media_issue(host_row))
        legacy = window.user_assets_dir / "legacy.mp4"
        legacy.write_bytes(b"legacy fixture")
        video = {"type": "announcement", "video_url": "/user-assets/legacy.mp4"}
        self.assertFalse(window._saved_queue_media_issue(video))
        window.set_queue([host_row, video], live=-1)
        self.assertEqual(window._service_plan_open_warnings({}), [])
        legacy.unlink()
        self.assertEqual(window._saved_queue_media_issue(video), "missing")

    def test_session_restores_rows_and_derives_repair_without_saving_cursor(self):
        missing = self.html("Missing", "<p>Missing</p>")
        self.library.source_path(missing).unlink()
        window = self.window
        window.set_queue([{"type": "text", "reference": "Live", "text": "Test"},
                          self.row(missing)], live=0)
        window._save_session()
        original = window.session_path.read_bytes()
        window.take_next()
        self.assertEqual(window.queue_list.currentRow(), 1)
        self.assertEqual(window.session_path.read_bytes(), original)

        restored = Window(self.root)
        self.addCleanup(restored.queue_list.close)
        self.addCleanup(restored.passage_boundary_label.close)
        restored._loading_session = True
        restored._restore_queue_from_session_payload(json.loads(original))
        restored._loading_session = False
        restored._refresh_queue_labels(force=True)
        self.assertEqual(restored.current_queue_index, 0)
        self.assertEqual(restored.queue_list.currentRow(), 0)
        self.assertEqual(restored._queue_repair_row(), -1)
        row = restored.queue_list.item(1)
        suffix = restored.i18n.tr("queue.up_next")
        self.assertEqual(row.text(), restored._queue_label(restored.queue[1]) + suffix)
        self.assertEqual(row.icon().cacheKey(), restored._queue_repair_icon.cacheKey())
        self.assertEqual(restored.queue[1], window.queue[1])

    def test_repair_and_bake_use_identical_queue_decoration(self):
        def visible_size(icon):
            image = icon.pixmap(QSize(14, 14), 1.0).toImage()
            visible = [
                (x, y) for y in range(image.height()) for x in range(image.width())
                if image.pixelColor(x, y).alpha() > 63
            ]
            xs, ys = zip(*visible)
            return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1

        repair = self.window._queue_repair_icon
        bake = self.window._queue_newer_bake_icon
        self.assertEqual(repair.availableSizes(), bake.availableSizes())
        for ratio in (1.0, 2.0):
            repair_image = repair.pixmap(QSize(14, 14), ratio)
            bake_image = bake.pixmap(QSize(14, 14), ratio)
            self.assertEqual(repair_image.size(), bake_image.size())
            self.assertEqual(repair_image.devicePixelRatio(), bake_image.devicePixelRatio())
        for repair_size, bake_size in zip(visible_size(repair), visible_size(bake)):
            self.assertLessEqual(abs(repair_size - bake_size), 2)

        queue = ServiceQueueList()
        self.addCleanup(queue.close)
        plain = QListWidgetItem("Ordinary row")
        queue.addItem(plain)
        row = QListWidgetItem("Queue item")
        queue.addItem(row)

        def geometry(icon):
            row.setIcon(icon)
            queue.doItemsLayout()
            option = QStyleOptionViewItem()
            queue.initViewItemOption(option)
            option.rect = queue.visualItemRect(row)
            queue.itemDelegate().initStyleOption(option, queue.indexFromItem(row))
            style = queue.style()
            decoration = style.subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration, option, queue)
            title = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, option, queue)
            return (
                option.rect.getRect(),
                decoration.getRect(),
                title.getRect(),
                queue.visualItemRect(plain).getRect(),
            )

        for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
            with self.subTest(direction=direction):
                queue.setLayoutDirection(direction)
                self.assertEqual(geometry(repair), geometry(bake))

    def test_bible_repair_retains_icon_color_and_tooltip_without_suffix(self):
        window = self.window
        window._bible_queue_issues = lambda item: {"translation": "TEST"}
        window._bible_queue_repair_message = MainWindow._bible_queue_repair_message.__get__(window)
        bible = {"type": "bible", "reference": "Scripture"}
        window.set_queue([bible], live=-1)
        row = window.queue_list.item(0)
        self.assertEqual(
            row.text(),
            window._queue_label(bible)
            + window.i18n.tr("queue.up_next"),
        )
        self.assertTrue(row.font().italic())
        self.assertEqual(row.foreground().color(), QColor("#d94b4b"))
        self.assertIn("TEST", row.toolTip())
        self.assertEqual(row.icon().cacheKey(), window._queue_repair_icon.cacheKey())


if __name__ == "__main__":
    unittest.main()
