"""Exact Guest editions in shared live state and bounded offline playback."""

import copy
import json
import tempfile
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.service_plans import GUEST_PARALLEL_BIBLE_BINDING, GUEST_PRIMARY_BIBLE_BINDING, queue_digest, save_service_plan
from test_guest_bible_save_as import BASE, NT, OT, GuestBibleSaveFixture, add


def genesis(label):
    return [
        ("GEN", "Genesis", 1, 1, 1, "1a", f"{label} suffix", 0),
        ("GEN", "Genesis", 1, 1, 2, "2", f"{label} two", 0),
        ("GEN", "Genesis", 1, 1, 3, "3-4", f"{label} bridge", 1),
    ]


def john(label):
    return [("JHN", "John", 43, 1, verse, str(verse), f"{label} {verse}", 0) for verse in (1, 2, 3)]


class BibleReadSnapshotTests(unittest.TestCase):
    def test_guard_and_verse_read_share_the_same_sqlite_snapshot(self):
        for parallel in (False, True):
            with self.subTest(parallel=parallel), tempfile.TemporaryDirectory() as temporary:
                database = BibleDatabase(Path(temporary) / "bibles.sqlite")
                with closing(database.connect()) as connection:
                    connection.execute("PRAGMA journal_mode = WAL").fetchone()
                translation_id = add(database, BASE, genesis("Edition A"))
                item = database.select_passage(translation_id, "GEN", "1:1a")
                translation = database.translation_by_abbreviation(BASE)
                installation = translation_id, database.bible_installation_stamp(translation)
                original = database._passage_translation

                def replace_after_check(connection, abbreviation, expected):
                    found = original(connection, abbreviation, expected)
                    database.replace_translation(
                        {**translation, "_replace_translation_id": translation_id},
                        genesis("Edition B"),
                    )
                    return found

                if parallel:
                    # Also cover the numeric-only compatibility path without
                    # captured verses, which must reuse the same connection.
                    item.pop("verses")
                    read_passage = lambda: database.parallel_passage(item, BASE, installation=installation)
                else:
                    read_passage = lambda: database.expand_passage_for_navigation(item, installation=installation)

                with patch.object(database, "_passage_translation", side_effect=replace_after_check) as guarded:
                    published = read_passage()
                guarded.assert_called_once()
                self.assertEqual(published["verses"][0]["text"], "Edition A suffix")
                stale = read_passage()
                if parallel:
                    self.assertIsNone(stale)
                else:
                    self.assertEqual(stale["verses"], item["verses"])


class GuestBibleLiveLookupTests(GuestBibleSaveFixture):
    def open_edition_plan(self, mode, *, testament="ot"):
        name = f"{mode}-{testament}"
        origin = BibleDatabase(self.root / f"{name}.sqlite")
        identifier = add(origin, BASE, [
            genesis("Primary A")[0], genesis("Primary A")[2], *john("Primary A"),
        ])
        add(origin, OT, genesis("Hebrew A"), rtl=True, language_code="hbo")
        add(origin, NT, john("Greek A"), language_code="grc")
        book, abbreviation, reference = ("GEN", OT, "1:1a") if testament == "ot" else ("JHN", NT, "1:1")
        item = origin.select_passage(identifier, book, reference)
        item.update(display_mode=mode, parallel_layout="side_by_side", opening_passage=True,
                    opening_passage_resume_last_verse=True)
        if mode == "original":
            item.update(parallel_source="ORIGINAL", original_bible_source=abbreviation)
        elif mode == "parallel":
            item["parallel_source"] = abbreviation
        path = self.root / f"{name}.chirho"
        save_service_plan(path, name=name, queue=[item], app_version="test", media_library=None,
                          bible_database=origin, owner_workspace_id="origin",
                          presentation={"original_text_ot_source": OT, "original_text_nt_source": NT})
        if mode == "parallel":
            add(self.db, abbreviation, genesis("Unrelated Host") if testament == "ot" else john("Unrelated Host"))
        self.assertEqual(self.open_guest(path), [])
        self.window.queue_list.setCurrentRow(0)
        self.window.scene_styles["bible"]["scroll_mode"] = "continuous"
        return abbreviation

    def publish(self):
        self.window.show_selected_queue_item()
        return self.window.state.snapshot()

    def assert_published_consistently(self, expected):
        window = self.window
        root = window.server.url.rsplit("/", 1)[0]
        with urlopen(root + "/api/state", timeout=3) as response:
            snapshot = json.load(response)
        for field in ("verses", "parallel_verses", "parallel_groups", "direction", "parallel_direction",
                      "active_verse_index", "parallel_focus_index", "content_revision"):
            self.assertEqual(snapshot[field], expected[field], field)
        self.assertEqual(window.state.presentation_snapshot()["content_revision"], expected["content_revision"])

    def forbid_bible_scans(self):
        with ExitStack() as stack:
            for database in (self.db, self.window.guest_bible_db):
                for method in ("translation_fingerprint", "_translation_fingerprint_from_db", "packaged_bible_snapshot"):
                    stack.enter_context(patch.object(database, method, side_effect=AssertionError(method)))
            return stack.pop_all()

    def test_primary_swap_bounds_recall_to_captured_labels_and_keeps_live_buffer(self):
        self.open_edition_plan("parallel")
        window = self.window
        item = copy.deepcopy(window.queue[0])
        saved_digest = queue_digest(window.queue)
        initial = self.publish()
        self.assertEqual(initial["scroll_mode"], "continuous")
        self.assertEqual([row["verse_label"] for row in initial["verses"]], ["1a", "3-4"])
        database = window.guest_bible_db
        identifier = database.translation_id(BASE)
        metadata = database.translation_by_abbreviation(BASE)
        database.replace_translation({**metadata, "_replace_translation_id": identifier}, genesis("Wrong edition"))
        with (
            patch.object(database, "connect", side_effect=AssertionError("navigation opened Guest SQLite")),
            patch.object(self.db, "connect", side_effect=AssertionError("navigation opened Host SQLite")),
        ):
            window.navigate_output(1)  # Secondary-only verse 2.
            window.navigate_output(1)  # Primary bridge.
            window._remember_opening_passage_live_position()
        self.assertEqual(window.state.snapshot()["verses"], initial["verses"])
        self.assertEqual(window.queue[0]["_runtime_opening_passage_last_active_verse"], (1, "3-4"))

        with self.forbid_bible_scans():
            window._activate_quick_recall_slot(0, {"recall_target": "opening_passage"})
            recalled = window.state.snapshot()
            preview = window._queue_thumbnail_renderer_state(window.queue[0])
        self.assertEqual(recalled["verses"], item["verses"])
        self.assertEqual([row["verse_label"] for row in recalled["parallel_verses"]], ["1a"])
        self.assertEqual(recalled["active_verse_index"], 0)
        self.assertEqual(recalled["navigation_home_index"], 0)
        self.assertFalse(window.state.step_continuous_focus(1))
        self.assertEqual(preview["verses"], recalled["verses"])
        self.assertEqual(preview["parallel_verses"], recalled["parallel_verses"])
        self.assert_published_consistently(recalled)
        window._restore_quick_recall_mark(window._quick_recall_mark)
        self.assertEqual(window.state.snapshot()["verses"], item["verses"])
        self.assertEqual(queue_digest(window.queue), saved_digest)
        self.assertFalse(window._service_plan_is_dirty())

    def test_parallel_swap_does_not_use_guest_replacement_or_host_namesake(self):
        abbreviation = self.open_edition_plan("parallel")
        window = self.window
        database = window.guest_bible_db
        captured = copy.deepcopy(window.queue[0]["parallel"])
        self.publish()
        self.assertTrue(window.state.step_continuous_focus(1))
        window._remember_opening_passage_live_position()
        mark = window.queue[0]["_runtime_opening_passage_last_parallel_verse"]
        self.assertEqual(mark[:3], (abbreviation, 1, "2"))
        identifier = database.translation_id(abbreviation)
        database.remove_translation(identifier)
        add(database, abbreviation, genesis("Wrong Guest secondary"), rtl=False)
        with self.forbid_bible_scans():
            window._activate_quick_recall_slot(0, {"recall_target": "opening_passage"})
        fallback = window.state.snapshot()
        self.assertEqual(fallback["parallel_verses"], captured["verses"])
        self.assertEqual(fallback["parallel_direction"], "rtl")
        self.assertEqual(fallback["parallel_layout"], "side_by_side")
        self.assertIn("Primary A suffix", fallback["verses"][0]["text"])
        self.assertEqual(fallback["active_verse_index"], fallback["navigation_home_index"])
        self.assert_published_consistently(fallback)
        window._refresh_queue_labels(force=True)
        self.assertIn("parallel_source", window._bible_queue_issues(window.queue[0]))
        without_capture = dict(window.queue[0], parallel=None)
        self.assertEqual(window._queue_thumbnail_renderer_state(without_capture)["parallel_verses"], [])
        self.assertFalse(window._service_plan_is_dirty())

    def test_same_scripture_fingerprint_does_not_restore_a_replaced_bst_installation(self):
        for testament in ("ot", "nt"):
            with self.subTest(testament=testament):
                abbreviation = self.open_edition_plan("original", testament=testament)
                window = self.window
                database = window.guest_bible_db
                captured = copy.deepcopy(window.queue[0]["parallel"])
                before = self.publish()
                old_fingerprint = database.translation_by_abbreviation(abbreviation)["content_fingerprint"]
                if testament == "ot":
                    identifier = database.translation_id(abbreviation)
                    metadata, rows = database.packaged_bible_snapshot(identifier)
                    edited = [
                        (code, "Changed Book Name", order, chapter, verse, label, text, 1 - paragraph)
                        for code, _name, order, chapter, verse, label, text, paragraph in rows
                    ]
                    database.replace_translation({**metadata, "_replace_translation_id": identifier}, edited)
                else:
                    database.update_translation_metadata(
                        database.translation_id(abbreviation),
                        {**database.translation_by_abbreviation(abbreviation), "direction": "rtl"},
                    )
                self.assertEqual(database.translation_by_abbreviation(abbreviation)["content_fingerprint"], old_fingerprint)
                with self.forbid_bible_scans():
                    window._refresh_queue_labels(force=True)
                    after = self.publish()
                self.assertEqual(after["verses"], before["verses"])
                self.assertEqual(after["parallel_verses"], captured["verses"])
                self.assertEqual(after["parallel_direction"], captured["direction"])
                self.assertIn("parallel_source", window._bible_queue_issues(window.queue[0]))
                self.assertTrue(window.queue_list.item(0).toolTip())
                self.assert_published_consistently(after)
                self.assertFalse(window._service_plan_is_dirty())
                window.close_guest_service_plan()

    def test_unchanged_bound_secondary_only_cursor_survives_recall(self):
        self.open_edition_plan("parallel")
        window = self.window
        self.publish()
        self.assertTrue(window.state.step_continuous_focus(1))
        window._remember_opening_passage_live_position()
        window._activate_quick_recall_slot(0, {"recall_target": "opening_passage"})
        state, groups, focus, footer = window._active_verse_details()
        self.assertEqual(groups[focus]["primary"], [])
        self.assertEqual(state["parallel_verses"][groups[focus]["secondary"][0]]["text"], "Hebrew A two")
        self.assertEqual(footer, "Genesis 1:2")
        self.assertFalse(window._service_plan_is_dirty())

    def test_single_uses_only_cached_guest_text_after_bound_edition_is_removed(self):
        self.open_edition_plan("single")
        window = self.window
        database = window.guest_bible_db
        captured = copy.deepcopy(window.queue[0]["verses"])
        add(self.db, BASE, genesis("Host namesake"))
        self.assertEqual(len(self.publish()["verses"]), 2)
        database.remove_translation(database.translation_id(BASE))
        with self.forbid_bible_scans():
            state = self.publish()
        self.assertEqual(state["verses"], captured)
        self.assertEqual(state["parallel_verses"], [])
        window._refresh_queue_labels(force=True)
        self.assertIn("translation", window._bible_queue_issues(window.queue[0]))
        self.assertFalse(window._service_plan_is_dirty())
        self.assert_published_consistently(state)

    def test_deliberate_rebind_uses_new_edition_and_drops_previous_secondary_only_mark(self):
        abbreviation = self.open_edition_plan("parallel")
        window = self.window
        database = window.guest_bible_db
        self.publish()
        self.assertTrue(window.state.step_continuous_focus(1))
        window._remember_opening_passage_live_position()
        previous = copy.deepcopy(window.queue[0])
        old_mark = window._capture_quick_recall_mark()
        for edition, text in ((BASE, "Primary B"), (abbreviation, "Parallel B")):
            translation = database.translation_by_abbreviation(edition)
            rows = genesis(text)
            if edition == BASE:
                rows.pop(1)
            database.replace_translation({**translation, "_replace_translation_id": translation["id"]}, rows)

        window._load_bible_queue_item_into_editor(window.queue[0])
        window.translation_combo.activated.emit(window.translation_combo.currentIndex())
        window.parallel_translation_combo.activated.emit(window.parallel_translation_combo.currentIndex())
        window._update_and_take_prepared_selection()
        for field in (GUEST_PRIMARY_BIBLE_BINDING, GUEST_PARALLEL_BIBLE_BINDING):
            self.assertNotEqual(previous[field], window.queue[0][field])
        live = window.state.snapshot()
        self.assertEqual(live["verses"][0]["text"], "Primary B suffix")
        self.assertEqual(live["parallel_verses"][0]["text"], "Parallel B suffix")
        self.assertNotIn("_runtime_opening_passage_last_parallel_verse", window.queue[0])
        self.assertEqual(live["parallel_focus_index"], 0)
        self.assertTrue(window._service_plan_is_dirty())
        self.assert_published_consistently(live)
        window._restore_quick_recall_mark(old_mark)
        self.assertEqual(window.state.snapshot()["parallel_focus_index"], 0)

    def test_unverified_foreign_legacy_passage_expands_only_after_selection(self):
        add(self.db, BASE, genesis("Receiving library"))
        source = self.root / "legacy.chirho"
        item = self.db.select_passage(self.db.translation_id(BASE), "GEN", "1:1a")
        item["verses"][0]["text"] = "Original archived legacy text"
        save_service_plan(source, name="Legacy", queue=[item], app_version="test", media_library=None,
                          owner_workspace_id="another", bible_database=None)
        self.assertEqual(self.open_guest(source), [])
        window = self.window
        window.queue_list.setCurrentRow(0)
        self.assertEqual(self.publish()["verses"], item["verses"])
        window._load_bible_queue_item_into_editor(window.queue[0])
        window.quick_update_selected()
        self.assertNotIn(GUEST_PRIMARY_BIBLE_BINDING, window.queue[0])
        self.assertEqual(self.publish()["verses"], item["verses"])
        window.translation_combo.activated.emit(window.translation_combo.currentIndex())
        window._update_and_take_prepared_selection()
        live = window.state.snapshot()
        self.assertIn(GUEST_PRIMARY_BIBLE_BINDING, window.queue[0])
        self.assertEqual(len(live["verses"]), 3)
        self.assertEqual(live["verses"][0]["text"], "Receiving library suffix")


if __name__ == "__main__":
    unittest.main()
