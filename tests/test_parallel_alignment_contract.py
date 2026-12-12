"""Parallel Bible alignment, runtime focus, and ordinary source availability."""

from contextlib import closing
from itertools import permutations
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chi_rho_studio.bible_alignment import active_alignment, align_bible_rows
from chi_rho_studio.bible_reference_import import BibleReferenceImportError, resolve_bible_reference_entries
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.queue_bible_health import bible_passage_issues
from chi_rho_studio.service_plans import GUEST_PARALLEL_BIBLE_BINDING, _queue_without_runtime_state, queue_digest, save_service_plan
from chi_rho_studio.state import OutputState

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def rows(*labels, book="Primary", chapter=1):
    return [dict(
        book_name=book, chapter=chapter, verse=int(label.split("-")[0].split(",")[0].rstrip("abcdefghijklmnopqrstuvwxyz")),
        verse_label=label, text=f"{book} {label}", paragraph_start=0,
    ) for label in labels]


def source_order(groups, lane):
    return [index for group in groups for index in group[lane]]


def current_group(state):
    snapshot = state.snapshot()
    groups, index = active_alignment(snapshot)
    return groups[index]


class AlignmentTests(unittest.TestCase):
    def test_exact_matches_take_precedence_and_split_records_remain_visible(self):
        primary = rows("12", "12a", "12b", "13")
        secondary = rows("12", "12b", "13", book="Secondary")
        groups = align_bible_rows(primary, secondary)
        self.assertEqual([(g["primary"], g["secondary"]) for g in groups],
                         [([0], [0]), ([1], []), ([2], [1]), ([3], [2])])
        self.assertEqual(groups[2]["reference"], "Primary 1:12b • Secondary 1:12b")
        for left, right in (
            (rows("12", "12a"), rows("12", book="Secondary")),
            (rows("12"), rows("12", "12a", book="Secondary")),
        ):
            split = align_bible_rows(left, right)
            self.assertEqual(len(split), 1)
            self.assertEqual(split[0]["primary"], list(range(len(left))))
            self.assertEqual(split[0]["secondary"], list(range(len(right))))

    def test_bridges_and_list_labels_group_without_duplicate_records(self):
        groups = align_bible_rows(rows("12", "13", "14"), rows("12-13", "14", book="Secondary"))
        self.assertEqual([(g["primary"], g["secondary"]) for g in groups], [([0, 1], [0]), ([2], [1])])
        self.assertEqual(groups[0]["reference"], "Primary 1:12, 13 • Secondary 1:12-13")
        backwards = align_bible_rows(rows("12-13", "14"), rows("12", "13", "14"))
        self.assertEqual([(g["primary"], g["secondary"]) for g in backwards], [([0], [0, 1]), ([1], [2])])
        huge = str(2**63 - 1)
        spanning = align_bible_rows(rows(f"1-{huge}"), rows(huge))
        self.assertEqual(len(spanning), 1)
        self.assertEqual(spanning[0]["secondary"], [0])
        discontinuous = align_bible_rows(rows("12,14"), rows("13"))
        self.assertTrue(all(not group["primary"] or not group["secondary"] for group in discontinuous))

    def test_equal_numbers_across_chapters_are_independent(self):
        main = rows("1", chapter=7) + rows("1", chapter=8)
        secondary = rows("1", chapter=8, book="Secondary")
        groups = align_bible_rows(main, secondary)
        self.assertEqual([(g["primary"], g["secondary"]) for g in groups], [([0], []), ([1], [0])])

    def test_crossing_exact_matches_form_a_minimal_order_preserving_group(self):
        primary = rows("4", "5", "1", "6")
        secondary = rows("4", "1", "5", "6", book="Secondary")
        groups = align_bible_rows(primary, secondary)
        self.assertEqual([(g["primary"], g["secondary"]) for g in groups],
                         [([0], [0]), ([1, 2], [1, 2]), ([3], [3])])
        self.assertEqual(groups[1]["reference"], "Primary 1:5, 1 • Secondary 1:1, 5")
        records = ("1", "2", "3", "4")
        for left in permutations(records):
            for right in permutations(records):
                groups = align_bible_rows(rows(*left), rows(*right))
                self.assertEqual(source_order(groups, "primary"), list(range(4)))
                self.assertEqual(source_order(groups, "secondary"), list(range(4)))

    def test_group_focus_retains_primary_home_and_can_visit_secondary_only(self):
        item = {
            "type": "bible", "translation": "PRIMARY", "parallel_translation": "SECONDARY",
            "verses": rows("1", "1a", "3"), "parallel_verses": rows("1", "2", "3", book="Secondary"),
            "navigation_home_index": 1, "direction": "ltr", "parallel_direction": "rtl",
        }
        for mode, layout in (("verse_by_verse", "stacked"), ("continuous", "side_by_side")):
            with self.subTest(mode=mode):
                state = OutputState()
                state.set_parallel_options(True, "SECONDARY", layout)
                state.set_scroll_mode(mode)
                state.show(item)
                self.assertEqual(state.snapshot()["active_verse_index"], 1)
                self.assertEqual(current_group(state)["primary"], [0, 1])
                revision = state.snapshot()["content_revision"]
                step = state.step_verse if mode == "verse_by_verse" else state.step_continuous_focus
                self.assertTrue(step(1))
                self.assertEqual(state.snapshot()["content_revision"] > revision, mode == "verse_by_verse")
                self.assertEqual(current_group(state)["reference"], "Secondary 1:2")
                self.assertEqual(current_group(state)["primary"], [])
                self.assertTrue(step(1))
                self.assertFalse(step(1))
                self.assertTrue(state.return_to_navigation_home())
                self.assertEqual(state.snapshot()["active_verse_index"], 1)
                self.assertEqual(current_group(state)["primary"], [0, 1])
                state.show(dict(item, initial_active_parallel_verse=("SECONDARY", 1, "2")))
                self.assertEqual(current_group(state)["secondary"], [1])
                state.show(dict(item, initial_active_parallel_verse=("OTHER", 1, "2")))
                self.assertEqual(current_group(state)["primary"], [0, 1])
                state.show(dict(item, parallel_verses=[], parallel_translation=""))
                self.assertEqual(state.snapshot()["parallel_groups"], [])


def install(database, abbreviation, source, *, book="GEN", rtl=False):
    return database.replace_translation({"abbreviation": abbreviation, "direction": "rtl" if rtl else "ltr"}, [
        (book, row["book_name"], 1, row["chapter"], row["verse"], row["verse_label"], row["text"], 0)
        for row in source
    ])


class LibraryAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.database = BibleDatabase(self.root / "bibles.sqlite")

    def test_secondary_bridge_starting_outside_range_is_available(self):
        database = self.database
        primary = install(database, "PRIM", rows("3", "5"))
        secondary = install(database, "SEC", rows("1", "2-3", "4", "5", "6", book="Secondary"))
        prior = [database.translation_fingerprint(pk) for pk in (primary, secondary)]
        point = database.select_passage(primary, "GEN", "1:3")
        parallel = database.parallel_passage(point, "SEC")
        self.assertEqual([row["verse_label"] for row in parallel["verses"]], ["2-3"])
        self.assertEqual(bible_passage_issues(point, database, secondary, parallel=True), {})
        live = database.parallel_passage(database.expand_passage_for_navigation(point), "SEC")
        self.assertEqual([row["verse_label"] for row in live["verses"]], ["1", "2-3", "4", "5", "6"])
        self.assertEqual([database.translation_fingerprint(pk) for pk in (primary, secondary)], prior)

    def test_detached_list_point_does_not_pull_unselected_secondary_number(self):
        database = self.database
        primary = install(database, "PRIM", rows("12,14"))
        install(database, "SEC", rows("12", "13", "14", book="Secondary"))
        point = database.select_passage(primary, "GEN", "1:[12,14]")
        parallel = database.parallel_passage(point, "SEC")
        self.assertEqual([row["verse_label"] for row in parallel["verses"]], ["12", "14"])
        live = database.parallel_passage(database.expand_passage_for_navigation(point), "SEC")
        self.assertEqual([row["verse_label"] for row in live["verses"]], ["12", "13", "14"])

    def test_import_requires_the_book_and_accepts_missing_verses(self):
        database = self.database
        primary = install(database, "PRIM", rows("2", "4"))
        secondary = install(database, "SEC", rows("2-3", book="Secondary"))
        different = install(database, "DIFF", rows("3", book="Different"))
        entry = {"line": 1, "reference": "GEN 1:2-4", "translation": "PRIM", "translation_2": "SEC"}
        item, = resolve_bible_reference_entries(database, [entry], default_translation="PRIM")["items"]
        self.assertEqual(item["parallel_source"], "SEC")
        self.assertEqual(bible_passage_issues(item, database, secondary, parallel=True), {})
        self.assertEqual(bible_passage_issues(item, database, different, parallel=True), {})
        sparse, = resolve_bible_reference_entries(database, [dict(entry, translation_2="DIFF")],
                                                default_translation="PRIM")["items"]
        self.assertEqual(sparse["display_mode"], "parallel")
        missing = install(database, "NT", rows("2", book="Luke"), book="LUK")
        self.assertEqual(bible_passage_issues(item, database, missing, parallel=True), {"book_code": "GEN"})
        with self.assertRaisesRegex(BibleReferenceImportError, "NT does not contain"):
            resolve_bible_reference_entries(database, [dict(entry, translation_2="NT")],
                                             default_translation="PRIM")
        self.assertEqual(database.select_passage(primary, "GEN", "1:2-4")["verses"], item["verses"])


class DesktopAlignmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from chi_rho_studio.main_window import MainWindow
        from chi_rho_studio.output_server_settings import save_output_server_settings
        from chi_rho_studio.workspace import WorkspaceManager

        root = Path(self.enterContext(TemporaryDirectory()))
        self.workspace = WorkspaceManager(root)
        layout = self.workspace.open()
        save_output_server_settings(layout.root, {"auto_select_port": True})
        database = self.database = BibleDatabase(layout.bibles_db)
        self.primary = install(database, "PRIM", rows("1", "1a", "3", book="Genesis"))
        install(database, "WLC", rows("1", "2", "3", book="Hebrew Genesis"), rtl=True)
        install(database, "PRNT", rows("1", "2", book="John"), book="JHN")
        install(database, "TR", rows("1-2", book="Greek John"), book="JHN")
        self.window = MainWindow(self.workspace)
        self.addCleanup(self.close_window)
        self.app.processEvents()
        self.window.original_text_ot_source = "WLC"
        self.window.original_text_nt_source = "TR"

    def close_window(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        self.app.processEvents()
        self.window._restart_in_progress = True
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_original_sources_share_alignment_and_keep_independent_direction(self):
        cases = ((self.primary, "GEN", "WLC", "rtl"),
                 (self.database.translation_id("PRNT"), "JHN", "TR", "ltr"))
        for translation, book, source, direction in cases:
            for layout in ("stacked", "side_by_side"):
                with self.subTest(book=book, layout=layout):
                    item = self.database.select_passage(translation, book, "1")
                    state = OutputState()
                    self.window._render_queue_item_into_state(
                        dict(item, display_mode="original", parallel_layout=layout), state,
                    )
                    snapshot = state.snapshot()
                    self.assertEqual((snapshot["direction"], snapshot["parallel_direction"]), ("ltr", direction))
                    self.assertEqual(snapshot["parallel_translation"], source)
                    self.assertEqual(snapshot["scroll_mode"] == "verse_by_verse", layout == "stacked")
                    self.assertIn(" • ", current_group(state)["reference"])
                    self.assertEqual(source_order(snapshot["parallel_groups"], "secondary"),
                                     list(range(len(snapshot["parallel_verses"]))))
        self.window.original_text_ot_source = "MISSING"
        state = self.window.state
        item = self.database.select_passage(self.primary, "GEN", "1")
        self.window._render_queue_item_into_state(dict(item, display_mode="original"), state)
        self.window.display_mode = "parallel"
        self.window._apply_output_settings()
        self.assertEqual(state.snapshot()["parallel_groups"], [])
        self.assertFalse(state.snapshot()["parallel_enabled"])
        self.assertEqual(state.snapshot()["verses"], item["verses"])

    def test_guest_secondary_routes_to_the_captured_source(self):
        guest = BibleDatabase(self.workspace.root / "guest.sqlite")
        install(guest, "WLC", rows("1-3", book="Guest Genesis"), rtl=True)
        self.window.guest_bible_db = guest
        self.addCleanup(setattr, self.window, "guest_bible_db", None)
        item = self.database.select_passage(self.primary, "GEN", "1:1a")
        state = OutputState()
        self.window._render_queue_item_into_state(
            dict(item, display_mode="parallel", parallel_source="WLC", _parallel_bible_source="guest"),
            state,
        )
        snapshot = state.snapshot()
        self.assertEqual([row["text"] for row in snapshot["parallel_verses"]], ["Guest Genesis 1-3"])
        self.assertIn("Guest Genesis 1:1-3", current_group(state)["reference"])
        self.assertEqual(snapshot["parallel_direction"], "rtl")
        self.assertEqual(len(snapshot["parallel_groups"]), 1)

    def show_exceptional_parallel(self, *, reference="1:1a"):
        window = self.window
        window.queue_previews_enabled = False
        passage = self.database.select_passage(self.primary, "GEN", reference)
        window._replace_queue_contents([dict(passage, display_mode="parallel",
                                             parallel_source="WLC", parallel_layout="stacked")])
        window.queue_list.setCurrentRow(0)
        window.show_selected_queue_item()
        return window

    def apply_parallel(self, primary, secondary, layout):
        from PySide6.QtWidgets import QMessageBox
        window = self.window
        window._set_combo_data(window.translation_combo, ("host", primary))
        window._set_combo_data(window.display_mode_combo, "parallel")
        window._set_combo_data(window.parallel_translation_combo, secondary)
        window._set_combo_data(window.parallel_layout_combo, layout)
        with (
            patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Apply),
            patch.object(window, "_schedule_internal_output_change") as route,
        ):
            window._apply_display_mode_to_queue()
        route.assert_not_called()
        self.assertEqual(window.state.snapshot()["parallel_layout"], layout)

    def test_bulk_layout_preserves_secondary_only_group_and_primary_focus(self):
        window = self.show_exceptional_parallel()
        secondary = ("host", self.database.translation_id("WLC"))
        window.navigate_output(1)

        def assert_secondary_only():
            snapshot, groups, focused, footer = window._active_verse_details()
            group = groups[focused]
            self.assertEqual(group["primary"], [])
            self.assertEqual([snapshot["parallel_verses"][i]["text"] for i in group["secondary"]],
                             ["Hebrew Genesis 2"])
            self.assertEqual(footer, "Hebrew Genesis 1:2")

        assert_secondary_only()
        window._show_foreign_plan_review_notice()
        notice = window.foreign_plan_review_button.toolTip()
        self.apply_parallel(self.primary, secondary, "side_by_side")
        assert_secondary_only()
        self.assertTrue(window._foreign_plan_review_notice_pending)
        self.assertIn(notice, window.foreign_plan_review_button.toolTip())
        self.assertIn("Configured as selected: 1", window.foreign_plan_review_button.toolTip())
        self.assertNotIn("initial_active_parallel_verse", window.queue[0])
        window.navigate_output(1)
        self.assertEqual(current_group(window.state)["reference"], "Genesis 1:3 • Hebrew Genesis 1:3")
        self.apply_parallel(self.primary, secondary, "stacked")
        self.assertEqual(current_group(window.state)["reference"], "Genesis 1:3 • Hebrew Genesis 1:3")

    def test_bulk_secondary_change_uses_exact_primary_cursor_then_passage_home(self):
        # Enter secondary-only verse 2 backwards from primary 3, away from Home.
        other = install(self.database, "OTHER", rows("1", "3", book="Other Genesis"))
        short = install(self.database, "SHORT", rows("1", book="Short Genesis"))
        self.window._load_translations("PRIM")
        for primary, expected in ((self.primary, "3"), (short, "1")):
            with self.subTest(primary=primary):
                window = self.show_exceptional_parallel(reference="1:1")
                for direction in (1, 1, -1):
                    window.navigate_output(direction)
                self.assertEqual(current_group(window.state)["reference"], "Hebrew Genesis 1:2")
                self.apply_parallel(primary, ("host", other), "side_by_side")
                snapshot, groups, focused, footer = window._active_verse_details()
                self.assertEqual(snapshot["verses"][snapshot["active_verse_index"]]["verse_label"], expected)
                self.assertTrue(groups[focused]["primary"])
                self.assertIn(f"Other Genesis 1:{expected}", footer)

    def test_bulk_secondary_focus_is_scoped_to_its_host_or_guest_edition(self):
        window = self.show_exceptional_parallel()
        guest = BibleDatabase(self.workspace.root / "guest-secondary.sqlite")
        guest_id = install(guest, "WLC", rows("1", "2", "3", book="Guest Genesis"))
        plan = self.workspace.root / "foreign.chirho"
        save_service_plan(plan, name="Guest WLC", queue=[guest.select_passage(guest_id, "GEN", "1")],
                          app_version="test", media_library=None, bible_database=guest,
                          owner_workspace_id="another-workspace")
        window._open_guest_service_plan_path(plan, mode="scripture", confirm_change=False, ignore_visuals=True)
        self.addCleanup(window._restore_host_session_after_guest)
        guest_id = window.guest_bible_db.translation_id("WLC")
        window.queue_list.setCurrentRow(0)
        window.show_selected_queue_item()
        window.navigate_output(1)
        self.assertEqual(current_group(window.state)["reference"], "Hebrew Genesis 1:2")
        self.apply_parallel(self.primary, ("guest", guest_id), "side_by_side")
        self.assertEqual(current_group(window.state)["reference"], "Genesis 1:1, 1a • Guest Genesis 1:1")
        window.navigate_output(1)
        self.assertEqual(current_group(window.state)["reference"], "Guest Genesis 1:2")
        # A Host thumbnail rendered while the Guest verse is live cannot
        # claim the cursor, even though the two editions share an abbreviation.
        host_item = dict(window.queue[0], _parallel_bible_source="host")
        host_item.pop(GUEST_PARALLEL_BIBLE_BINDING)
        window._capture_guest_bible_selection(host_item)
        host_thumbnail = window._queue_thumbnail_renderer_state(host_item)
        self.assertEqual(host_thumbnail["parallel_verses"][1]["text"], "Hebrew Genesis 2")
        self.apply_parallel(self.primary, ("guest", guest_id), "stacked")
        self.assertEqual(current_group(window.state)["reference"], "Guest Genesis 1:2")

    def test_secondary_only_quick_recall_and_opening_resume_stay_runtime_only(self):
        window = self.window
        selected = self.database.select_passage(self.primary, "GEN", "1:1a")
        opening = dict(selected, display_mode="parallel", parallel_source="WLC", parallel_layout="stacked",
                       opening_passage=True, opening_passage_resume_last_verse=True)
        window._replace_queue_contents([opening, dict(selected, opening_passage=False)])
        window.current_queue_index = 0
        window._show_item(window.queue[0])
        self.assertTrue(window.state.step_verse(1))
        self.assertEqual(current_group(window.state)["reference"], "Hebrew Genesis 1:2")
        window._remember_opening_passage_live_position()
        item = window.queue[0]
        field = "_runtime_opening_passage_last_parallel_verse"
        self.assertEqual(item[field], ("WLC", 1, "2"))
        mark = window._capture_quick_recall_mark()
        self.assertEqual(mark["active_parallel_verse"], ("WLC", 1, "2"))
        self.assertNotIn(field, _queue_without_runtime_state([item])[0])
        self.assertEqual(queue_digest([item]), queue_digest([{key: value for key, value in item.items() if key != field}]))
        window.current_queue_index = 1
        window._show_item(window.queue[1])
        slot = {"recall_target": "opening_passage", "recall_exit": "return_marked"}
        window._activate_quick_recall_slot(0, slot)
        self.assertEqual(current_group(window.state)["reference"], "Hebrew Genesis 1:2")
        self.assertTrue(window.state.return_to_navigation_home())
        self.assertIn("1a", current_group(window.state)["reference"])
        window._restore_quick_recall_mark(mark)
        self.assertEqual(current_group(window.state)["reference"], "Hebrew Genesis 1:2")


if __name__ == "__main__":
    unittest.main()
