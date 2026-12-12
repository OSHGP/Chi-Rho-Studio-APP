"""Actual media resolution/Recall/queue IDs feed independent live view memories."""

import copy
import json
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QImage
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.html_view_state import prepare_view_take
from chi_rho_studio.queue_thumbnails import (
    assign_new_occurrence_id,
    ensure_unique_occurrence_ids,
    occurrence_id,
    preserve_occurrence_id,
)
from chi_rho_studio.service_plans import (
    save_service_plan,
    load_service_plan,
    _queue_without_runtime_state,
    queue_digest,
)
from chi_rho_studio.media_library import MediaLibrary
import test_html_view_memory as memory_fixtures
from test_quick_recall_media import RecallHarness


class InstanceViewTests(unittest.TestCase):
    def setUp(self):
        self.fixture = memory_fixtures.PresetViewTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.save_default()
        self.library, self.record = self.fixture.library, self.fixture.record
        self.owner = SimpleNamespace(
            media_library=self.library, guest_media_library=None
        )
        self.recall = RecallHarness(self.library)
        self.recall.assign({"id": self.library.named_recall_reference(self.record)})

    def item(self, remember=True):
        item = {
            "type": "media",
            "media_id": self.record["id"],
            "media_kind": "html",
            "reference": "Road map - Main view",
            "html_remember_last_view": remember,
        }
        assign_new_occurrence_id(item)
        return item

    def resolve(self, item):
        return MainWindow._resolve_queue_media(self.owner, item)

    def function(self, slot=3):
        return self.recall._quick_recall_media_item(
            self.library.named_recall_reference(self.record), view_slot=slot
        )

    def test_same_preset_queue_copies_have_different_keys_and_retake_is_stable(self):
        a, b = self.item(), self.item()
        first = self.resolve(a)
        self.assertNotEqual(first["html_view_key"], self.resolve(b)["html_view_key"])
        self.assertEqual(
            first["html_view_key"], self.resolve(copy.deepcopy(a))["html_view_key"]
        )
        self.assertNotIn("html_view_key", a)

    def test_reorder_edit_and_rename_keep_instance_but_duplicate_starts_fresh(self):
        a, b = self.item(), self.item()
        old = self.resolve(a)["html_view_key"]
        queue = [a, b]
        queue.reverse()
        self.assertEqual(self.resolve(queue[1])["html_view_key"], old)
        edited = {"media_id": a["media_id"], "html_remember_last_view": False}
        preserve_occurrence_id(edited, a)
        self.assertEqual(self.resolve(edited)["html_view_key"], old)
        source = self.library.get(self.fixture.sid)
        self.library.save_named_draft(
            self.fixture.sid,
            "New preset name",
            source["crs_scene_values"],
            entry_id=self.fixture.identity,
        )
        self.assertEqual(self.resolve(a)["html_view_key"], old)
        duplicate = copy.deepcopy(a)
        assign_new_occurrence_id(duplicate)
        self.assertNotEqual(self.resolve(duplicate)["html_view_key"], old)

    def test_real_function_dispatch_keeps_each_button_separate_from_queue(self):
        a = self.item()
        self.recall.queue = [a]
        original = copy.deepcopy(self.recall.queue)
        self.recall._activate_quick_output_slot(3)
        first = self.recall.shown[-1]
        self.recall._activate_quick_output_slot(3)  # Return to marked occurrence.
        returned = self.recall.shown[-1]
        self.recall._activate_quick_output_slot(3)
        again = self.recall.shown[-1]
        self.assertEqual(occurrence_id(first), occurrence_id(again))
        self.assertEqual(occurrence_id(returned), occurrence_id(a))
        self.assertNotEqual(
            self.resolve(first)["html_view_key"], self.resolve(a)["html_view_key"]
        )
        self.assertEqual(self.recall.queue, original)
        self.recall.quick_output_slot_count = 5
        self.recall.quick_output_slots.append(
            copy.deepcopy(self.recall.quick_output_slots[3])
        )
        self.recall._activate_quick_output_slot(4)
        second = self.recall.shown[-1]
        self.assertNotEqual(
            self.resolve(first)["html_view_key"], self.resolve(second)["html_view_key"]
        )

    def test_function_recall_without_queue_and_renaming_button_keeps_memory_owner(self):
        self.recall.queue = []
        self.recall.current_queue_index = -1
        self.recall._activate_quick_output_slot(3)
        first = self.recall.shown[-1]
        self.recall.quick_output_slots[3]["label"] = "Study diagram"
        again = self.function()
        self.assertEqual(occurrence_id(first), occurrence_id(again))
        self.assertEqual(
            self.resolve(first)["html_view_key"], self.resolve(again)["html_view_key"]
        )
        self.assertTrue(again["html_remember_last_view"])

    def test_new_window_has_new_function_instance_and_session_cache_is_empty(self):
        a = self.function()
        other = RecallHarness(self.library)
        b = other._quick_recall_media_item(
            self.library.named_recall_reference(self.record), view_slot=3
        )
        self.assertNotEqual(
            self.resolve(a)["html_view_key"], self.resolve(b)["html_view_key"]
        )
        memory = memory_fixtures.MemoryTests()
        memory.setUp()
        self.addCleanup(memory.doCleanups)
        memory.m.cache[self.resolve(a)["html_view_key"]] = {"view": "explored"}
        memory.m.shutdown()
        self.assertEqual(memory.m.cache, {})

    def test_rebake_new_revision_is_fresh_and_old_queued_revision_keeps_owner(self):
        a = self.item()
        old = self.resolve(a)["html_view_key"]
        old_function = self.resolve(self.function())["html_view_key"]
        new = self.fixture.case.bake()
        b = {**a, "media_id": new["id"]}
        self.assertNotEqual(self.resolve(b)["html_view_key"], old)
        self.assertEqual(self.resolve(a)["html_view_key"], old)
        self.record = new
        self.assertNotEqual(
            self.resolve(self.function())["html_view_key"], old_function
        )

    def test_duplicate_or_missing_queue_ids_repaired_before_memory_resolution(self):
        a = self.item()
        duplicate = copy.deepcopy(a)
        queue = [
            a,
            duplicate,
            {"media_id": a["media_id"], "html_remember_last_view": True},
        ]
        self.assertTrue(ensure_unique_occurrence_ids(queue))
        keys = [self.resolve(item)["html_view_key"] for item in queue]
        self.assertEqual(len(set(keys)), 3)
        self.assertFalse(ensure_unique_occurrence_ids(queue))
        self.assertEqual([self.resolve(item)["html_view_key"] for item in queue], keys)

    def test_unqueued_takes_start_fresh_and_invalid_slot_cannot_claim_button_owner(
        self,
    ):
        raw = {"media_id": self.record["id"], "html_remember_last_view": True}
        a, b = self.resolve(raw), self.resolve(raw)
        self.assertNotEqual(a["html_view_key"], b["html_view_key"])
        self.assertNotIn("queue_occurrence_id", raw)
        for slot in (None, True, -1, 12, "3"):
            direct = self.recall._quick_recall_media_item(
                self.library.named_recall_reference(self.record), view_slot=slot
            )
            self.assertNotEqual(
                self.resolve(direct)["html_view_key"],
                self.resolve(self.function())["html_view_key"],
            )

    def test_same_occurrence_id_guest_and_other_library_cannot_share_host_view(self):
        a = self.item()
        host = self.resolve(a)["html_view_key"]
        guest = {**a, "_guest_media": True}
        prepare_view_take(guest, self.library, self.record)
        self.assertNotEqual(guest["html_view_key"], host)
        alternate = SimpleNamespace(root=self.fixture.case.root / "another-library")
        other = copy.deepcopy(a)
        prepare_view_take(other, alternate, self.record)
        self.assertNotEqual(other["html_view_key"], host)

    def test_plan_roundtrip_preserves_queue_instances_but_carries_no_live_memory(self):
        a, b = self.item(), self.item()
        queue = [a, b]
        original = copy.deepcopy(queue)
        digest = queue_digest(queue)
        resolved = [self.resolve(item) for item in queue]
        function = self.function()
        self.assertEqual(queue, original)
        self.assertEqual(queue_digest(queue), digest)
        plan = self.fixture.case.root / "instances.chirho"
        save_service_plan(
            plan,
            name="Instances",
            queue=queue,
            app_version="0.15.1jp",
            media_library=self.library,
        )
        destination = MediaLibrary(self.fixture.case.root / "guest")
        loaded = load_service_plan(plan, media_library=destination)["queue"]
        self.assertEqual(
            [occurrence_id(item) for item in loaded],
            [occurrence_id(item) for item in queue],
        )
        self.assertNotIn(
            occurrence_id(function), [occurrence_id(item) for item in loaded]
        )
        for item in loaded:
            self.assertTrue(item["html_remember_last_view"])
            self.assertNotIn("html_view_key", item)
            self.assertNotIn("_runtime_html_view", item)
        cleaned = _queue_without_runtime_state(resolved)
        for expected, actual in zip(original, cleaned):
            for key, value in expected.items():
                self.assertEqual(actual[key], value)
            self.assertNotIn("html_view_key", actual)
            self.assertNotIn("html_view_schema", actual)

    def test_same_url_handoffs_keep_queue_and_function_views_independent(self):
        memory = memory_fixtures.MemoryTests()
        memory.setUp()
        self.addCleanup(memory.doCleanups)
        manager, m = memory.manager, memory.m
        revision, document, live = 0, 10, {"view": "baked start"}

        def take(item, expected=None):
            nonlocal revision, document, live
            resolved = self.resolve(item)
            source = resolved["html_url"]
            revision += 1
            ready = m.before_navigation(resolved, source, revision)
            if not ready:
                memory.reply(live, document=document)
                self.assertTrue(m.before_navigation(resolved, source, revision))
            manager._live_source, manager._live_content_revision = source, revision
            manager.session._current_url = source
            manager.session._first_frame_seen = False
            m.tick()
            manager.session._first_frame_seen = True
            document += 1
            m.tick()
            if resolved["html_remember_last_view"]:
                memory.reply({"view": "baked start"}, document=document)
                if expected is not None:
                    self.assertEqual(m.pending["purpose"], "restore")
                    packet = json.loads(manager.session.commands[-1].partition(" ")[2])
                    self.assertEqual(packet["view"], expected)
                    memory.reply(expected, document=document)
                    manager.session.frameReady.emit(QImage())
                else:
                    self.assertIsNone(m.pending)
            live = copy.deepcopy(expected or {"view": "baked start"})

        a, b, off, f4, f5 = (
            self.item(),
            self.item(),
            self.item(False),
            self.function(),
            self.function(4),
        )
        take(a)
        live = {"view": "A"}
        take(b)
        live = {"view": "B"}
        take(f4)
        live = {"view": "F4"}
        take(f5)
        live = {"view": "F5"}
        take(off)
        live = {"view": "unchecked exploration"}
        take(a, {"view": "A"})
        take(b, {"view": "B"})
        take(f4, {"view": "F4"})
        take(f5, {"view": "F5"})
        take(off)
        take(a, {"view": "A"})
        self.assertEqual(len(m.cache), 4)


if __name__ == "__main__":
    unittest.main()
