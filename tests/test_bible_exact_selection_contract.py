"""Exact Bible labels, numeric coverage, and portable occurrence identity."""

from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chi_rho_studio.bible_reference_import import (
    export_bible_references_csv, parse_bible_reference_file, resolve_bible_reference_entries,
)
from chi_rho_studio.bible_selection import verse_identity
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.queue_bible_health import bible_passage_issues
from chi_rho_studio.reference_parser import ReferenceParseError, parse_reference_progress
from chi_rho_studio.service_plans import (
    _queue_without_runtime_state, load_service_plan, queue_digest, save_service_plan,
)
from chi_rho_studio.state import OutputState

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def labels(rows):
    return [row["verse_label"] for row in rows]


class BibleSelectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db = BibleDatabase(self.root / "bibles.sqlite")
        self.records = [
            (1, 8, "8-12"), (1, 12, "12"), (1, 12, "12a"), (1, 13, "13"),
            (1, 14, "14,16"), (1, 17, "17-19"), (1, 19, "19-21"),
            (1, 23, "23a"), (1, 23, "23b"), (1, 25, "25OLD!"),
            (1, 28, "28-30"), (1, 29, "29-32"),
            (2, 4, "4"), (2, 5, "5"), (2, 1, "1"), (3, 1, "1"), (3, 2, "2"),
        ]
        self.translation_id = self.install()
        self.fingerprint = self.db.translation_fingerprint(self.translation_id)

    def install(self, records=None, **metadata):
        return self.db.replace_translation(
            {"abbreviation": "TEST", **metadata},
            [("ESG", "Есфирь", 1, chapter, number, label, f"Text {chapter}:{label}.", 0)
             for chapter, number, label in (self.records if records is None else records)],
        )

    def select(self, suffix):
        return self.db.select_passage(self.translation_id, "ESG", suffix)

    def test_point_resolves_plain_anchor_then_unique_anchor_then_coverage(self):
        for notation, expected in (("1:12", "12"), ("1:[12]", "12"), ("1:12a", "12a"),
                                   ("1:10", "8-12"), ("1:16", "14,16"), ("1:19", "19-21"),
                                   ("1:[17-19]", "17-19"), ("1:[14,16]", "14,16"),
                                   ("1:25", "25OLD!")):
            with self.subTest(notation=notation):
                self.assertEqual(labels(self.select(notation)["verses"]), [expected])
        for suffix, diagnostic in (("1:23", "ambiguous_numeric_verse"),
                                   ("1:30", "ambiguous_numeric_verse"),
                                   ("1:15", "verse_unavailable"),
                                   ("1:[12A]", "source_label_unavailable_choices"),
                                   ("1:12-[12a]", "exact_range_requires_brackets"),
                                   ("1:12a-13", "exact_range_requires_brackets")):
            with self.subTest(suffix=suffix), self.assertRaises(ReferenceParseError) as caught:
                self.select(suffix)
            self.assertEqual(caught.exception.key, diagnostic)
        self.assertEqual(self.db.translation_fingerprint(self.translation_id), self.fingerprint)

    def test_ranges_keep_source_sequence_and_distinguish_coverage_and_exact(self):
        for suffix, expected in (
            ("1:12-12", ["12", "12a"]),
            ("1:[12]-[12a]", ["12", "12a"]),
            ("1:10-12", ["8-12", "12", "12a"]),
            ("1:12-13", ["12", "12a", "13"]),
            ("1:29-30", ["28-30", "29-32"]),
            ("1:16-18", ["14,16", "17-19"]),
            ("1:14-15", ["14,16"]),
            ("1:29-9999", ["28-30", "29-32"]),
            ("2", ["4", "5", "1"]),
            ("2:1-5", ["4", "5", "1"]),
            ("2:[5]-", ["5", "1"]),
            ("2:[4]-[1]", ["4", "5", "1"]),
            ("2:[5]-3:[1]", ["5", "1", "1"]),
            ("2:1-3:2", ["4", "5", "1", "1", "2"]),
        ):
            with self.subTest(suffix=suffix):
                item = self.select(suffix)
                self.assertEqual(labels(item["verses"]), expected)
        self.assertEqual(self.select("1:29-9999")["verse_selection"]["end"]["number"], 32)
        self.assertEqual(self.select("2:[5]-")["reference"], "Есфирь 2:[5]-[1]")
        with self.assertRaisesRegex(ReferenceParseError, "cannot be before"):
            self.select("2:[1]-[5]")
        with self.assertRaisesRegex(ReferenceParseError, "Chapter 4"):
            self.select("2:1-4:1")

    def test_interval_representation_handles_uncommonly_large_bridge(self):
        huge = 2**63 - 1
        self.install([(1, 1, f"1-{huge}")], _replace_translation_id=self.translation_id)
        self.assertEqual(labels(self.select(f"1:{huge - 1}-{huge}")["verses"]), [f"1-{huge}"])

    def test_exact_cross_chapter_uses_position_even_when_numbers_reverse(self):
        self.install([(2, 1, "1"), (3, 1, "1"), (1, 2, "2")],
                     _replace_translation_id=self.translation_id)
        item = self.select("2:[1]-1:[2]")
        self.assertEqual([row["chapter"] for row in item["verses"]], [2, 3, 1])
        self.assertEqual(bible_passage_issues(item, self.db, self.translation_id), {})
        self.assertEqual(item["reference"], "Есфирь 2:[1]-1:[2]")

    def test_navigation_home_legacy_snapshot_and_missing_exact_record(self):
        item = self.select("1:12a")
        before = deepcopy(item)
        expanded = self.db.expand_passage_for_navigation(item)
        self.assertEqual(verse_identity(expanded["verses"][expanded["navigation_home_index"]]), (1, "12a"))
        legacy = {key: value for key, value in item.items() if key != "verse_selection"}
        self.assertEqual(self.db.expand_passage_for_navigation(legacy)["navigation_home_index"],
                         expanded["navigation_home_index"])
        state = OutputState()
        state.set_scroll_mode("continuous")
        state.show(expanded)
        self.assertTrue(state.step_continuous_focus(-1))
        self.assertEqual(state.snapshot()["verses"][state.snapshot()["active_verse_index"]]["verse_label"], "12")
        self.assertTrue(state.return_to_navigation_home())
        self.assertEqual(state.snapshot()["verses"][state.snapshot()["active_verse_index"]]["verse_label"], "12a")
        with closing(self.db.connect()) as conn, conn:
            conn.execute("DELETE FROM verses WHERE chapter=1 AND verse_label='12a'")
        self.assertEqual(bible_passage_issues(item, self.db, self.translation_id), {"reference": item["reference"]})
        self.assertEqual(self.db.expand_passage_for_navigation(item)["verses"], before["verses"])
        self.assertEqual(bible_passage_issues(legacy, self.db, self.translation_id),
                         {"reference": item["reference"]})
        self.assertEqual(self.db.expand_passage_for_navigation(legacy)["verses"], before["verses"])
        self.assertEqual(item, before)

    def test_reference_files_and_queue_digest_round_trip_logical_selection(self):
        source = self.root / "references.txt"
        source.write_text("ESG 1:[14,16]\nESG 1:12a\nESG 1:12-12\n", encoding="utf-8")
        entries = parse_bible_reference_file(source)["entries"]
        items = resolve_bible_reference_entries(self.db, entries, default_translation="TEST")["items"]
        self.assertEqual([item["reference"] for item in items],
                         ["Есфирь 1:[14,16]", "Есфирь 1:[12a]", "Есфирь 1:12-12"])
        self.assertEqual(labels(items[0]["verses"]), ["14,16"])
        source.write_text("ESG,1,[14,16],TEST\nESG,1,12a,TEST\n", encoding="utf-8")
        mixed = parse_bible_reference_file(source)["entries"]
        self.assertEqual([line["reference"] for line in mixed], ["ESG 1:[14,16]", "ESG 1:12a"])
        export = export_bible_references_csv(self.root / "references.csv", items)
        loaded = resolve_bible_reference_entries(
            self.db, parse_bible_reference_file(export["path"])["entries"], default_translation="TEST",
        )["items"]
        self.assertEqual(loaded, items)

        local = json.loads(json.dumps(_queue_without_runtime_state(items)))
        self.assertEqual(local[1]["verse_selection"], items[1]["verse_selection"])
        self.assertNotEqual(queue_digest([self.select("1:12")]), queue_digest([self.select("1:12-12")]))
        self.assertEqual(queue_digest(items), queue_digest([
            items[0], dict(items[1], _runtime_opening_passage_last_active_verse=(1, "12a")), items[2],
        ]))

    def test_service_plan_keeps_exact_identity_and_offline_snapshot(self):
        item = self.select("1:12a")
        item["_runtime_opening_passage_last_active_verse"] = (1, "12a")
        path = self.root / "exact.chirho"
        save_service_plan(path, name="Exact", queue=[item], app_version="0.15.1jp",
                          media_library=None)
        reopened, = load_service_plan(path, media_library=None, restore_media=False)["queue"]
        self.assertEqual(reopened["verse_selection"], item["verse_selection"])
        self.assertEqual(reopened["verses"], item["verses"])
        self.assertNotIn("_runtime_opening_passage_last_active_verse", reopened)
        unavailable = BibleDatabase(self.root / "unavailable.sqlite")
        self.assertEqual(unavailable.expand_passage_for_navigation(reopened)["verses"],
                         item["verses"])

    def test_localized_reference_keeps_exact_notation_and_snapshot(self):
        item = self.select("1:[12]-[12a]")
        old = deepcopy(item)
        item["reference"] = "Old name 1:12"
        self.assertTrue(self.db.localize_passage_item(item))
        self.assertEqual(item, old)
        progress = parse_reference_progress("ESG 1:12a", {"ESG": "Есфирь"})
        self.assertEqual((progress.book_name, progress.selection.notation()), ("Есфирь", "1:[12a]"))


class BibleExactPlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from chi_rho_studio.main_window import MainWindow
        from chi_rho_studio.output_server_settings import save_output_server_settings
        from chi_rho_studio.workspace import WorkspaceManager

        self.root = Path(self.enterContext(TemporaryDirectory()))
        workspace = WorkspaceManager(self.root / "workspace")
        paths = workspace.open()
        save_output_server_settings(paths.root, {"auto_select_port": True})
        self.db = BibleDatabase(paths.bibles_db)
        self.rows = [(1, "1"), (12, "12"), (12, "12a"), (13, "13")]
        self.translation_id = self.install(self.db, self.rows)
        self.window = MainWindow(workspace)
        self.addCleanup(self.close_window)
        self.app.processEvents()
        self.window._load_translations("TEST")

    def close_window(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        self.app.processEvents()
        self.window._restart_in_progress = True
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def install(self, db, rows, name="Greek Esther", **metadata):
        return db.replace_translation({"abbreviation": "TEST", **metadata}, [
            ("ESG", name, 1, 1, anchor, label, f"{name} {label}", 0) for anchor, label in rows
        ])

    def selection(self, text):
        self.window.reference_search.setText(text)
        return self.window._prepared_item()

    def label_on_air(self):
        state = self.window.state.snapshot()
        return state["verses"][state["active_verse_index"]]["verse_label"]

    def test_quick_add_and_detailed_selectors_are_exact_and_guest_owned(self):
        window = self.window
        item = self.selection("ESG 1:12a")
        self.assertEqual(labels(item["verses"]), ["12a"])
        self.assertEqual(window.start_combo.currentData(), "12a")
        self.assertEqual(window.reference_search.text(), "Greek Esther 1:[12a]")
        window.start_combo.setCurrentIndex(window.start_combo.findData(12))
        window.end_combo.setCurrentIndex(window.end_combo.findData(12))
        self.assertEqual(window.reference_search.text(), "Greek Esther 1:[12]")

        guest = BibleDatabase(self.root / "guest.sqlite")
        guest_id = self.install(guest, self.rows, "Guest Esther")
        window.guest_bible_db = guest
        self.addCleanup(setattr, window, "guest_bible_db", None)
        picked = guest.select_passage(guest_id, "ESG", "1:12a")
        picked["_bible_source"] = "guest"
        picked["reference"] = "Wrong 1:12"
        window._normalize_loaded_queue_item(picked)
        self.assertEqual(picked["reference"], "Guest Esther 1:[12a]")
        state = OutputState()
        window._render_queue_item_into_state(picked, state)
        self.assertEqual(state.snapshot()["verses"][state.snapshot()["active_verse_index"]]["text"],
                         "Guest Esther 12a")

    def test_detailed_selectors_follow_a_non_numeric_source_sequence(self):
        window = self.window
        self.install(self.db, [(3, "3"), (5, "5"), (2, "2"), (4, "4")],
                     _replace_translation_id=self.translation_id)
        window._chapter_changed()
        window.start_combo.setCurrentIndex(window.start_combo.findData(3))
        window.end_combo.setCurrentIndex(window.end_combo.findData(4))
        self.assertEqual(window.reference_search.text(), "Greek Esther 1:[3]-[4]")
        self.assertEqual(labels(window._prepared_item()["verses"]), ["3", "5", "2", "4"])

    def test_opening_recall_and_return_remember_label_after_positions_change(self):
        window = self.window
        opening = dict(self.selection("ESG 1:12"), opening_passage=True, opening_passage_resume_last_verse=True)
        branch = dict(self.selection("ESG 1:13"), opening_passage=False)
        window._replace_queue_contents([opening, branch])
        window.current_queue_index = 0
        window._show_item(window.queue[0])
        window.state.set_scroll_mode("continuous")
        self.assertEqual(self.label_on_air(), "12")
        self.assertTrue(window.state.step_continuous_focus(1))
        self.assertEqual(self.label_on_air(), "12a")
        window._remember_opening_passage_live_position()
        self.assertEqual(window.queue[0]["_runtime_opening_passage_last_active_verse"], (1, "12a"))

        window.current_queue_index = 1
        window._show_item(window.queue[1])
        mark = window._capture_quick_recall_mark()
        self.install(self.db, [(1, "1"), (2, "2"), *self.rows[1:]],
                     _replace_translation_id=self.translation_id)
        slot = {"recall_target": "opening_passage", "recall_exit": "return_marked"}
        window._activate_quick_recall_slot(0, slot)
        self.assertEqual(self.label_on_air(), "12a")
        self.assertTrue(window.state.return_to_navigation_home())
        self.assertEqual(self.label_on_air(), "12")
        window._activate_quick_recall_slot(0, slot)
        self.assertEqual(self.label_on_air(), "13")
        self.assertEqual(mark["active_verse"], (1, "13"))


if __name__ == "__main__":
    unittest.main()
