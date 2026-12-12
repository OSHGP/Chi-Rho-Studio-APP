"""Exercise the Bible queue workflow through the real editor, queue and plan I/O."""

import copy
from itertools import product
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QProxyStyle, QStyle, QStyleOptionViewItem, QWidget

from chi_rho_studio.application_appearance import apply_application_appearance
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.i18n import ApplicationLanguage
from chi_rho_studio.main_window import MainWindow, _QueueDividerDelegate
from chi_rho_studio.media_bake_indicator import QUEUE_INDICATOR_SIZE, queue_repair_icon, rebake_oven_icon
from chi_rho_studio.output_server_settings import save_output_server_settings
from chi_rho_studio.queue_bible_icons import queue_row_decoration
from chi_rho_studio.queue_thumbnails import occurrence_id, occurrence_thumbnail_path
from chi_rho_studio.service_plans import load_service_plan, save_service_plan
from chi_rho_studio.workspace import WorkspaceManager


BOOKS = {"GEN": "Genesis", "JHN": "John", "ESG": "Greek Esther"}
FULL = (
    ("GEN", 1, 1, "1"),
    ("JHN", 1, 1, "1"),
    ("JHN", 1, 2, "2"),
    ("JHN", 1, 3, "3"),
    ("JHN", 2, 1, "1"),
    ("ESG", 1, 12, "12"),
    ("ESG", 1, 12, "12a"),
)


def install(database, abbreviation, records=FULL, *, text=None, rtl=False):
    return database.replace_translation(
        {"abbreviation": abbreviation, "direction": "rtl" if rtl else "ltr"},
        [(book, BOOKS[book], list(BOOKS).index(book) + 1, chapter, verse, label,
          f"{text or abbreviation} {book} {chapter}:{label}", 0)
         for book, chapter, verse, label in records],
    )


def make_preview(path, color):
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(20, 16, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path.read_bytes()


def relative_luminance(color):
    levels = color.getRgbF()[:3]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in levels]
    return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


class BibleQueueFixture(unittest.TestCase):
    locale = "en-US"

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="crs-bible-queue-follow-up-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        manager = WorkspaceManager(self.root / "app")
        paths = manager.open()
        save_output_server_settings(paths.root, {"auto_select_port": True})
        language = ApplicationLanguage(manager.application_root)
        language.select(self.locale)
        with patch.dict(os.environ, {"CRS_CEF_HELPER": ""}):
            self.window = MainWindow(manager, language)
        self.addCleanup(self.close_window)
        self.app.processEvents()
        self.window.queue_previews_enabled = False
        self.window._show_scrollable_message = lambda *_: None
        self.db = self.window.db
        self.base_id = install(self.db, "BASE")
        self.alt_id = install(self.db, "ALT")
        self.limited_id = install(self.db, "LIMIT", [row for row in FULL if row[3] != "12a"])
        self.nt_id = install(self.db, "NT", [("JHN", 1, 2, "2")], rtl=True)
        self.window.default_bible = "BASE"
        self.window._load_translations("BASE")

    def close_window(self):
        self.app.processEvents()
        self.window._restart_in_progress = True
        self.window.close()
        # The application-state lambda lives on the shared QApplication.
        # Disconnect it before destroying this test's window and returning
        # the QApplication to the next fixture.
        self.app.applicationStateChanged.disconnect()
        # Dispatch queued renderer callbacks while the closed window still owns its QObjects.
        self.app.processEvents()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def options(self, primary=None, secondary=None, layout="side_by_side"):
        w = self.window
        w._set_combo_data(w.translation_combo, primary or ("host", self.alt_id))
        w._set_combo_data(w.display_mode_combo, "parallel")
        w._set_combo_data(w.parallel_translation_combo, secondary or ("host", self.nt_id))
        w._set_combo_data(w.parallel_layout_combo, layout)

    def import_csv(self, *references):
        path = self.root / "sermon.csv"
        path.write_text("Reference\n" + "\n".join(references) + "\n", encoding="utf-8")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            self.window.import_bible_references_dialog()

    def apply(self, response=QMessageBox.StandardButton.Apply):
        with patch.object(QMessageBox, "question", return_value=response) as question:
            self.window._apply_display_mode_to_queue()
        args = question.call_args.args
        self.assertEqual(args[-1], QMessageBox.StandardButton.Cancel)
        self.assertEqual(args[-2], QMessageBox.StandardButton.Apply | QMessageBox.StandardButton.Cancel)
        return args[2]

class BibleQueueFollowUpTests(BibleQueueFixture):
    def test_csv_bulk_keeps_reference_opening_identity_order_and_foreign_notice(self):
        w = self.window
        self.import_csv("Genesis 1:1", "John 1:1-3", "John 2:1", "Greek Esther 1:[12a]")
        w.queue[1].update(opening_passage=True, opening_passage_resume_last_verse=True, notes="Sermon")
        w.queue.append({"type": "text", "reference": "Text cue", "verses": []})
        w._replace_queue_contents(w.queue)
        before = copy.deepcopy(w.queue)
        self.assertTrue(all(occurrence_id(item) for item in before))
        w.queue_list.setCurrentRow(1)
        w.show_selected_queue_item()
        w.navigate_output(1)
        snapshot = w.state.snapshot()
        expected_label = snapshot["verses"][snapshot["active_verse_index"]]["verse_label"]
        w._show_foreign_plan_review_notice([{"package_type": "card", "name": "Card from Guest"}])
        old_thumbnail = occurrence_thumbnail_path(w.workspace.paths.thumbnails, w.queue[1])
        skipped_thumbnail = occurrence_thumbnail_path(w.workspace.paths.thumbnails, w.queue[3])
        make_preview(old_thumbnail, "#344455")
        before_skip = make_preview(skipped_thumbnail, "#8899aa")
        self.options(("host", self.limited_id))

        w.queue_previews_enabled = True
        with (
            patch.object(w, "_schedule_queue_thumbnail", wraps=w._schedule_queue_thumbnail) as schedule,
            patch.object(w, "_cancel_queue_thumbnail_job", wraps=w._cancel_queue_thumbnail_job) as cancel,
            patch.object(w.cef_custom_html, "enqueue_queue_thumbnail") as render,
        ):
            prompt = self.apply()
            self.app.processEvents()
        w.queue_previews_enabled = False
        self.assertEqual(render.call_count, 3)
        for job in render.call_args_list:
            _, render_state, _ = job.args
            self.assertEqual(render_state["translation"], "LIMIT")
            self.assertEqual(render_state["parallel_enabled"], render_state["reference"] != "Genesis 1:1")
        self.assertIn("LIMIT", prompt)
        self.assertIn("NT", prompt)
        self.assertEqual([occurrence_id(item) for item in w.queue], [occurrence_id(item) for item in before])
        self.assertEqual([item["reference"] for item in w.queue], [item["reference"] for item in before])
        self.assertEqual(w.queue[0]["display_mode"], "single")
        self.assertEqual(w.queue[0]["translation"], "LIMIT")
        self.assertEqual(w.queue[3:], before[3:])
        self.assertEqual(w.queue[1]["notes"], "Sermon")
        self.assertTrue(w.queue[1]["opening_passage"] and w.queue[1]["opening_passage_resume_last_verse"])
        for row in (1, 2):
            self.assertEqual(w.queue[row]["translation"], "LIMIT")
            self.assertEqual(w.queue[row]["parallel_source"], "NT")
            self.assertEqual(w.queue[row]["parallel_layout"], "side_by_side")
            self.assertFalse(w._bible_queue_issues(w.queue[row]))
        self.assertEqual(w.queue[2]["parallel"]["verses"], [])
        self.assertEqual(cancel.call_count, 3)
        self.assertEqual({occurrence_id(call.args[0]) for call in schedule.call_args_list},
                         {occurrence_id(before[i]) for i in (0, 1, 2)})
        self.assertFalse(old_thumbnail.exists())
        self.assertEqual(skipped_thumbnail.read_bytes(), before_skip)
        updated = w.state.snapshot()
        self.assertEqual(updated["translation"], "LIMIT")
        self.assertEqual(updated["parallel_translation"], "NT")
        self.assertEqual(updated["verse_missing_text"], "Verse not available in this translation")
        self.assertEqual(updated["verses"][updated["active_verse_index"]]["verse_label"], expected_label)
        self.assertTrue(w._foreign_plan_review_notice_pending)
        review = w.foreign_plan_review_button.toolTip()
        self.assertIn("Card from Guest", review)
        self.assertIn("1. Genesis 1:1", review)
        self.assertIn("4. Greek Esther 1:[12a]", review)
        self.assertIn("Secondary Bible NT", review)

        w.queue_list.setCurrentRow(2)
        self.assertEqual(w.foreign_plan_review_button.toolTip(), review)
        w.show_selected_queue_item()
        self.assertFalse(w._foreign_plan_review_notice_pending)
        output = w.state.snapshot()
        self.assertTrue(output["parallel_enabled"])
        self.assertEqual(output["parallel_verses"], [])
        self.assertEqual([group["secondary"] for group in output["parallel_groups"]], [[]])
        self.assertEqual(output["parallel_direction"], "rtl")

        target = self.root / "sermon.chirho"
        self.assertTrue(w._write_current_service_plan(target))
        loaded = load_service_plan(target, media_library=None, restore_media=False, host_bible_database=w.db)
        self.assertEqual([item["reference"] for item in loaded["queue"]], [item["reference"] for item in w.queue])
        self.assertEqual(loaded["queue"][1]["translation"], "LIMIT")
        self.assertEqual(loaded["queue"][2]["parallel"]["direction"], "rtl")
        self.assertEqual(loaded["queue"][0]["translation"], "LIMIT")
        self.assertEqual(occurrence_id(loaded["queue"][1]), occurrence_id(w.queue[1]))

    def test_service_wide_csv_sequence_round_trip_and_single_reset(self):
        w = self.window
        kjv = install(self.db, "KJV")
        tr = install(self.db, "GRC-TR", [("JHN", 1, 2, "2")])
        spanish = install(self.db, "SPANISH")
        wlc = install(self.db, "WLC", [("GEN", 1, 1, "1")], rtl=True)
        w.default_bible = "KJV"
        w._load_translations("KJV")
        self.import_csv("Genesis 1:1", "John 1:1-3", "John 2:1")
        self.assertEqual([item["translation"] for item in w.queue], ["KJV"] * 3)
        w.queue[1].update(opening_passage=True, notes="Sermon")
        w.queue_list.setCurrentRow(1)
        w.show_selected_queue_item()
        w.navigate_output(1)
        ids = [occurrence_id(item) for item in w.queue]
        phases = [
            (tr, "stacked", ["", "GRC-TR", "GRC-TR"]),
            (spanish, "side_by_side", ["SPANISH"] * 3),
            (wlc, "stacked", ["WLC", "", ""]),
            (None, "", ["", "", ""]),
        ]
        exported = []
        for step, (secondary, layout, expected) in enumerate(phases):
            with self.subTest(step=step):
                if secondary:
                    self.options(("host", kjv), ("host", secondary), layout)
                else:
                    w._set_combo_data(w.display_mode_combo, "single")
                    self.assertFalse(w.apply_display_mode_all_button.isHidden())
                before = copy.deepcopy(w.queue)
                review = w.foreign_plan_review_button.toolTip()
                self.apply(QMessageBox.StandardButton.Cancel)
                self.assertEqual(w.queue, before)
                self.assertEqual(w.foreign_plan_review_button.toolTip(), review)
                with (
                    patch.object(w, "_schedule_queue_thumbnail", wraps=w._schedule_queue_thumbnail) as thumbnails,
                    patch.object(w, "_schedule_internal_output_change") as obs,
                ):
                    prompt = self.apply()
                self.assertEqual("will use the selected Primary Bible as Single" in prompt, bool(secondary))
                obs.assert_not_called()
                changed = [occurrence_id(item) for item, old in zip(w.queue, before) if item != old]
                self.assertEqual([occurrence_id(call.args[0]) for call in thumbnails.call_args_list], changed)
                self.assertEqual([occurrence_id(item) for item in w.queue], ids)
                self.assertTrue(w.queue[1]["opening_passage"])
                self.assertEqual(w.queue[1]["notes"], "Sermon")
                self.assertEqual([item["parallel_source"] for item in w.queue], expected)
                for item, source in zip(w.queue, expected):
                    self.assertEqual(item["translation"], "KJV")
                    self.assertEqual(item["display_mode"], "parallel" if source else "single")
                    if source:
                        self.assertEqual(item["parallel"]["translation"], source)
                        self.assertEqual(item["parallel_layout"], layout)
                    else:
                        for key in ("parallel", "_parallel_bible_source", "original_bible_source",
                                    "packaged_parallel_bible_asset", "packaged_parallel_bible_unavailable",
                                    "_runtime_opening_passage_last_parallel_verse"):
                            self.assertNotIn(key, item)
                snapshot = w.state.snapshot()
                self.assertEqual(snapshot["verses"][snapshot["active_verse_index"]]["verse_label"], "2")
                self.assertEqual(snapshot["parallel_enabled"], bool(expected[1]))
                if step == 0:
                    self.assertEqual(w.queue[2]["parallel"]["verses"], [])
                    self.assertFalse(w._bible_queue_issues(w.queue[2]))
                if step == 1:
                    # Include bindings found on saved Original/packaged occurrences.
                    w.queue[1].update(original_bible_source="SPANISH", _parallel_bible_source="host",
                                      packaged_parallel_bible_asset="previous",
                                      _runtime_opening_passage_last_parallel_verse=("SPANISH", 1, "2"))
                converted = expected.count("") if secondary else 0
                review = w.foreign_plan_review_button.toolTip()
                self.assertIn(f"Configured as selected: {3-converted}", review)
                self.assertIn(f"Applied as Single: {converted}", review)
                self.assertIn("Left unchanged: 0", review)
                if step == 2:
                    self.assertIn("2. John 1:1-3 -- Secondary Bible WLC", review)
                    self.assertNotIn("Secondary Bible GRC-TR", review)
                target = self.root / f"phase-{step}.csv"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
                    w.export_bible_references_dialog()
                exported.append(target)

        for target, (_, layout, expected) in zip(exported, phases):
            w._replace_queue_contents([])
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
                w.import_bible_references_dialog()
            self.assertEqual([item["reference"] for item in w.queue], ["Genesis 1:1", "John 1:1-3", "John 2:1"])
            self.assertEqual([item["translation"] for item in w.queue], ["KJV"] * 3)
            self.assertEqual([item["parallel_source"] for item in w.queue], expected)
            self.assertEqual(w.queue[1]["notes"], "Sermon")
            for item, source in zip(w.queue, expected):
                self.assertEqual(item["display_mode"], "parallel" if source else "single")
                if source:
                    self.assertEqual(item["parallel_layout"], layout)

    def test_cancel_and_exact_points_ranges_and_missing_primary_book(self):
        self.import_csv("Genesis 1:1", "Greek Esther 1:[12a]", "Greek Esther 1:[12]-[12a]", "Greek Esther 1:12")
        w = self.window
        w._show_foreign_plan_review_notice()
        before = copy.deepcopy(w.queue)
        review = w.foreign_plan_review_button.toolTip()
        self.options(("host", self.limited_id), ("host", self.alt_id))
        with (
            patch.object(w, "_save_session", wraps=w._save_session) as persist,
            patch.object(w, "_schedule_queue_thumbnail", wraps=w._schedule_queue_thumbnail) as schedule,
        ):
            self.apply(QMessageBox.StandardButton.Cancel)
        self.assertEqual(w.queue, before)
        self.assertEqual(w.foreign_plan_review_button.toolTip(), review)
        persist.assert_not_called()
        schedule.assert_not_called()
        self.apply()
        self.assertEqual(w.queue[0]["translation"], "LIMIT")
        self.assertEqual(w.queue[1:3], before[1:3])
        self.assertEqual(w.queue[3]["translation"], "LIMIT")
        self.assertEqual([row["verse_label"] for row in w.queue[3]["verses"]], ["12"])
        self.assertEqual(w.foreign_plan_review_button.toolTip().count("cannot resolve the saved verse identities"), 2)
        before = copy.deepcopy(w.queue)
        self.options(("host", self.nt_id), ("host", self.alt_id))
        self.apply()
        self.assertEqual(w.queue, before)
        self.assertIn("Primary Bible NT does not contain this book", w.foreign_plan_review_button.toolTip())

    def test_exact_range_does_not_pick_up_new_source_records(self):
        self.import_csv("Greek Esther 1:[12]-[12a]")
        w = self.window
        before = copy.deepcopy(w.queue)
        extra = install(self.db, "EXTRA", [*FULL[:-1], ("ESG", 1, 12, "12b"), FULL[-1]])
        w._load_translations("BASE")
        self.options(("host", extra), ("host", self.alt_id))
        self.apply()
        self.assertEqual(w.queue, before)
        self.assertIn("cannot resolve the saved verse identities", w.foreign_plan_review_button.toolTip())

    def set_reference(self, text):
        w = self.window
        w.reference_search.setText(text)
        # Queue invocation uses the typed reference as authoritative, even
        # when a partial Quick Add entry hasn't yet changed the selectors.
        w._select_book_name(text.rsplit(" ", 1)[0])
        w.reference_search.setText(text)

    def choose_single(self, action, accept, expected_button):
        opened = []
        def interact(box):
            opened.append(box)
            cancel = box.button(QMessageBox.StandardButton.Cancel)
            self.assertIs(box.defaultButton(), cancel)
            self.assertIs(box.escapeButton(), cancel)
            single, = [button for button in box.buttons() if button is not cancel]
            self.assertEqual(single.text(), expected_button)
            self.assertTrue(self.window.parallel_translation_combo.property("bible_repair_missing"))
            (single if accept else cancel).click()
            return box.result()

        with patch.object(QMessageBox, "exec", interact):
            action()
        self.assertEqual(len(opened), 1)

    def test_add_update_and_take_validate_missing_book_before_mutation(self):
        w = self.window
        self.options()
        self.set_reference("Genesis 1:1")
        self.choose_single(w.quick_add_next, False, "Add as Single")
        self.assertEqual(w.queue, [])
        self.choose_single(w.quick_add_end, True, "Add as Single")
        before = copy.deepcopy(w.queue)
        self.assertEqual(before[0]["display_mode"], "single")
        self.options()
        self.set_reference("Genesis 1:1")
        self.choose_single(w.quick_update_selected, False, "Update as Single")
        self.assertEqual(w.queue, before)
        self.choose_single(w._update_and_take_prepared_selection, False, "Update as Single")
        self.assertEqual(w.queue, before)
        self.choose_single(w._update_and_take_prepared_selection, True, "Update as Single")
        self.assertEqual(occurrence_id(w.queue[0]), occurrence_id(before[0]))
        self.assertEqual(w.state.snapshot()["reference"], "Genesis 1:1")
        self.options()
        self.set_reference("John 2:1")
        self.assertFalse(w.parallel_translation_combo.property("bible_repair_missing"))
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("Book is available")):
            w.quick_update_selected()
        self.assertEqual(w.queue[0]["display_mode"], "parallel")
        self.assertFalse(w._bible_queue_issues(w.queue[0]))

    def test_missing_installed_bible_uses_captured_scripture_and_keeps_layout(self):
        w = self.window
        self.options()
        self.set_reference("John 1:1-3")
        w.quick_add_next()
        planned = copy.deepcopy(w.queue[0])
        self.assertEqual(len(planned["parallel"]["verses"]), 1)
        self.db.remove_translation(self.nt_id)
        self.db.remove_translation(self.alt_id)
        w._refresh_queue_labels(force=True)
        w.show_selected_queue_item()
        output = w.state.snapshot()
        self.assertEqual([entry["text"] for entry in output["verses"]],
                         [entry["text"] for entry in planned["verses"]])
        self.assertEqual(output["parallel_verses"], planned["parallel"]["verses"])
        self.assertEqual(output["parallel_layout"], "side_by_side")
        self.assertEqual(w.queue[0], planned)
        self.assertFalse(w.queue_list.item(0).icon().isNull())
        self.assertNotIn("Needs repair", w.queue_list.item(0).text())
        self.assertTrue(w.queue_list.item(0).toolTip())

    def test_guest_bulk_resolves_owned_bible_and_protects_parked_host_thumbnail(self):
        w = self.window
        self.import_csv("John 1:1-3")
        host = copy.deepcopy(w.queue)
        host_thumb = occurrence_thumbnail_path(w.workspace.paths.thumbnails, host[0])
        host_bytes = make_preview(host_thumb, "#133467")
        guest = BibleDatabase(self.root / "source.sqlite")
        guest_id = install(guest, "ALT", text="Guest edition")
        foreign = self.root / "foreign.chirho"
        save_service_plan(foreign, name="Foreign", queue=[guest.select_passage(guest_id, "JHN", "1:1-3")],
                          app_version="test", media_library=None, bible_database=guest,
                          owner_workspace_id="another-workspace")
        w._open_guest_service_plan_path(foreign, mode="scripture", confirm_change=False, ignore_visuals=True)
        self.assertEqual(occurrence_id(w.queue[0]), occurrence_id(host[0]))
        fresh_id = w.guest_bible_db.translation_id("ALT")
        self.options(("guest", fresh_id))
        self.apply()
        self.assertEqual(w.queue[0]["_bible_source"], "guest")
        self.assertEqual(w.queue[0]["_parallel_bible_source"], "host")
        self.assertIn("Guest edition", w.queue[0]["verses"][0]["text"])
        self.assertEqual(w._guest_host_session_snapshot["queue"], host)
        destination = occurrence_thumbnail_path(w._queue_thumbnail_directory(w.queue[0]), w.queue[0])
        self.assertNotEqual(host_thumb, destination)
        self.assertEqual(host_thumb.read_bytes(), host_bytes)
        guest_thumbnail = make_preview(destination, "#978623")
        saved = self.root / "saved-guest.chirho"
        self.assertTrue(w._write_current_service_plan(saved, owner_workspace_id=w.guest_owner_workspace_id,
                                                       promote_to_current=False))
        saved_result = load_service_plan(saved, media_library=None, restore_media=False)
        self.assertEqual(saved_result["owner_workspace_id"], "another-workspace")
        self.assertEqual(saved_result["thumbnails"][occurrence_id(host[0])], guest_thumbnail)

        w.guest_bible_db.remove_translation(fresh_id)
        w.queue_list.setCurrentRow(0)
        w.show_selected_queue_item()
        content_text = w.state.snapshot()["verses"][0]["text"]
        self.assertIn("Guest edition", content_text)
        self.assertNotIn("ALT JHN", content_text)
        w._restore_host_session_after_guest()
        self.assertEqual(w.queue, host)
        self.assertEqual(host_thumb.read_bytes(), host_bytes)

    def test_single_clears_original_and_leaves_unresolvable_primary_intact(self):
        w = self.window
        self.import_csv("John 1:1-3", "Genesis 1:1", "Greek Esther 1:[12a]")
        w.queue[0].update(display_mode="original", parallel_source="ORIGINAL", original_bible_source="ALT",
                          parallel_layout="side_by_side", _parallel_bible_source="host",
                          parallel={"translation": "ALT", "verses": []}, packaged_parallel_bible_unavailable=True,
                          packaged_parallel_bible_asset="saved", _runtime_opening_passage_last_parallel_verse=("ALT", 1, "2"))
        w.queue[2].update(display_mode="parallel", parallel_source="BASE", parallel={"translation": "BASE"})
        before = copy.deepcopy(w.queue)
        w._set_combo_data(w.translation_combo, ("host", self.limited_id))
        w._set_combo_data(w.display_mode_combo, "single")
        self.apply()
        self.assertEqual(w.queue[0]["display_mode"], "single")
        self.assertEqual(w.queue[0]["translation"], "LIMIT")
        self.assertEqual(w.queue[0]["parallel_source"], "")
        for key in ("parallel", "original_bible_source", "_parallel_bible_source", "packaged_parallel_bible_asset",
                    "packaged_parallel_bible_unavailable", "_runtime_opening_passage_last_parallel_verse"):
            self.assertNotIn(key, w.queue[0])
        self.assertEqual(w.queue[2], before[2])
        self.assertIn("Left unchanged: 1\n3. Greek Esther 1:[12a] -- Primary Bible LIMIT",
                      w.foreign_plan_review_button.toolTip())

    def test_live_arrow_precedes_layout_and_status_in_delegate(self):
        # Inspect the compound icon and label submitted to Qt's native item style.
        class CaptureStyle(QProxyStyle):
            def drawControl(self, element, option, painter, widget=None):
                if element == QStyle.ControlElement.CE_ItemViewItem:
                    self.label = option.text
                    self.image = option.icon.pixmap(option.decorationSize).toImage()
                super().drawControl(element, option, painter, widget)

        w = self.window
        self.import_csv("Genesis 1:1")
        w.queue.extend({"type": kind, "reference": kind} for kind in ("hymn", "text", "media", "transparent_blank"))
        w._replace_queue_contents(w.queue)
        view = w.queue_list
        style_widget = QWidget()
        capture = CaptureStyle()
        capture.setParent(style_widget)
        style_widget.setStyle(capture)
        size = QUEUE_INDICATOR_SIZE
        palettes = []
        for theme in ("dark", "light"):
            apply_application_appearance(self.app, theme)
            palettes.append(view.palette())
        for row in range(view.count()):
            height = view.sizeHintForRow(row)
            w.current_queue_index = row
            with (patch.object(w, "_saved_queue_media_issue", side_effect=lambda item: "missing" if item["type"] == "media" else ""),
                  patch("chi_rho_studio.main_window.newer_named_bake", side_effect=lambda item, _: item["type"] == "media")):
                w._refresh_queue_labels(force=True)
            entry = view.item(row)
            self.assertEqual(view.sizeHintForRow(row), height)
            self.assertTrue(entry.data(_QueueDividerDelegate.LIVE_ROLE))
            if row:
                self.assertFalse(view.item(row - 1).data(_QueueDividerDelegate.LIVE_ROLE))
            self.assertTrue(entry.text().startswith("▶ "))
            shape = entry.data(_QueueDividerDelegate.BIBLE_LAYOUT_ROLE)
            wrench_and_oven = w.queue[row]["type"] == "media"
            for palette, direction, selected in product(palettes, (Qt.LeftToRight, Qt.RightToLeft), (False, True)):
                rtl = direction == Qt.RightToLeft
                opt = QStyleOptionViewItem()
                opt.initFrom(view)
                opt.palette = palette
                if selected:
                    opt.state |= QStyle.StateFlag.State_Selected
                opt.widget = style_widget
                opt.direction = direction
                opt.rect = view.visualItemRect(entry)
                canvas = QImage(640, 36, QImage.Format.Format_ARGB32)
                canvas.fill(Qt.transparent)
                painter = QPainter(canvas)
                view.itemDelegate().paint(painter, opt, view.model().index(row, 0))
                painter.end()
                self.assertEqual(capture.label, entry.text()[2:])
                image = capture.image
                self.assertEqual(image.height(), size)
                count = 1 + bool(shape) + 2 * wrench_and_oven
                self.assertEqual(image.width(), count * (size + 4) - 4)
                def glyph(index):
                    offset = (count - index - 1 if rtl else index) * (size + 4)
                    return image.copy(offset, 0, size, size)
                arrow = glyph(0)
                ink = arrow.pixelColor(4, size // 2)
                background = opt.palette.color(QPalette.Highlight if selected else QPalette.Base)
                self.assertEqual(ink, opt.palette.color(QPalette.HighlightedText if selected else QPalette.Text))
                hi, lo = sorted((relative_luminance(ink), relative_luminance(background)), reverse=True)
                self.assertGreaterEqual((hi + 0.05) / (lo + 0.05), 3.0)
                self.assertGreater(arrow.pixelColor(3, 3).alpha(), 0)
                self.assertEqual(arrow.pixelColor(10, 3).alpha(), 0)
                if shape:
                    self.assertGreater(glyph(1).pixelColor(7, 2).alpha(), 0)
                if wrench_and_oven:
                    for index, icon in enumerate((w._queue_repair_icon, w._queue_newer_bake_icon), start=1):
                        status, extent = queue_row_decoration(None, QColor("black"), [icon], 1)
                        self.assertEqual(glyph(index), status.pixmap(extent).toImage())

    def test_layout_icons_are_distinct_fit_existing_height_and_keep_repair(self):
        w = self.window
        self.import_csv("Genesis 1:1")
        list_item = w.queue_list.item(0)
        layout_role = _QueueDividerDelegate.BIBLE_LAYOUT_ROLE
        self.assertEqual(list_item.data(layout_role), "single")
        height = w.queue_list.sizeHintForRow(0)
        for mode in ("dark", "light"):
            apply_application_appearance(self.app, mode)
            palette = w.queue_list.palette()
            for selected in (False, True):
                ink = palette.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
                background = palette.color(QPalette.ColorRole.Highlight if selected else QPalette.ColorRole.Base)
                lighter, darker = sorted((relative_luminance(ink), relative_luminance(background)), reverse=True)
                self.assertGreaterEqual((lighter + 0.05) / (darker + 0.05), 3.0)
                glyphs = []
                for layout in ("single", "stacked", "side_by_side"):
                    icon, size = queue_row_decoration(layout, ink, [], 1)
                    self.assertEqual((size.width(), size.height()), (QUEUE_INDICATOR_SIZE,) * 2)
                    glyphs.append(icon.pixmap(size).toImage())
                    list_item.setData(layout_role, layout)
                    self.assertEqual(w.queue_list.sizeHintForRow(0), height)
                self.assertNotEqual(glyphs[0], glyphs[1])
                self.assertNotEqual(glyphs[1], glyphs[2])
                for status in (queue_repair_icon(), rebake_oven_icon(color="#4e9fd1")):
                    icon, size = queue_row_decoration("stacked", ink, [status], 2)
                    self.assertEqual(size.height(), QUEUE_INDICATOR_SIZE)
                    self.assertGreater(size.width(), QUEUE_INDICATOR_SIZE * 2)
                    self.assertFalse(icon.isNull())


class RussianBibleQueueTests(BibleQueueFixture):
    locale = "ru-RU"

    def test_russian_bulk_review_prompt_and_missing_verse_notice(self):
        self.import_csv("Genesis 1:1", "John 2:1")
        self.options()
        prompt = self.apply()
        self.assertIn("Применить Библию ALT", prompt)
        self.assertIn("в режиме «Один перевод»", prompt)
        details = self.window.foreign_plan_review_button.toolTip()
        self.assertIn("По выбранным настройкам: 1", details)
        self.assertIn("Применён режим «Один перевод»: 1", details)
        self.assertIn("Без изменений: 0", details)
        self.assertIn("Во второй Библии NT нет этой книги", self.window.foreign_plan_review_button.toolTip())
        self.assertEqual(self.window.state.snapshot()["verse_missing_text"], "Стих недоступен в этом переводе")


if __name__ == "__main__":
    unittest.main()
