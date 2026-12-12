"""Old queued Bakes keep their preset default through portable export."""

import json
import unittest

from chi_rho_studio.html_view_state import preset_default
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import save_service_plan, load_service_plan
import test_named_bakes as named_fixtures


class LegacyPortableDefaultTests(unittest.TestCase):
    def setUp(self):
        self.case = named_fixtures.NamedBakeTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        path = self.case.root / "package/crs-scene.json"
        manifest = json.loads(path.read_text())
        manifest["view_state"] = {"version": 1, "schema": "legacy-camera-v1"}
        path.write_text(json.dumps(manifest))
        self.library = self.case.library = MediaLibrary(self.case.root / "capable")
        source = self.library.import_html(path.parent / "index.html", "Older map")
        self.case.sid = self.sid = source["id"]
        self.legacy = self.case.bake()
        self.original_bytes = self.library.source_path(self.legacy).read_bytes()
        source = self.library.ensure_named_bakes(self.sid)
        self.entry = source["crs_named_selected_id"]
        self.save_default(True)
        self.current = self.case.bake()
        self.assertNotEqual(self.current["id"], self.legacy["id"])
        self.assertNotIn("crs_named_bake_id", self.legacy)

    def save_default(self, remember):
        self.library.save_named_draft(self.sid, "Original preset", {"place": "New"},
                                      entry_id=self.entry, remember_last_view=remember)

    def roundtrip(self):
        path = self.case.root / "legacy.chirho"
        queue = [{"type": "media", "media_kind": "html", "media_id": self.legacy["id"],
                  "reference": "Older map", "html_remember_last_view": False}]
        save_service_plan(path, name="Study", app_version="0.15.1jp",
                          queue=queue, media_library=self.library)
        guest = MediaLibrary(self.case.root / ("guest-" + str(len(list(self.case.root.glob('guest-*'))))))
        item = load_service_plan(path, media_library=guest)["queue"][0]
        return guest, item, guest.get(item["media_id"])

    def test_original_checked_default_travels_with_exact_old_queued_scene(self):
        self.assertTrue(preset_default(self.library, self.legacy))
        guest, queued, record = self.roundtrip()
        self.assertIs(record["html_remember_last_view_default"], True)
        self.assertTrue(preset_default(guest, record))
        self.assertFalse(queued["html_remember_last_view"])
        self.assertEqual(guest.source_path(record).read_bytes(), self.original_bytes)
        self.assertEqual(self.library.source_path(self.legacy).read_bytes(), self.original_bytes)

    def test_default_tracks_original_preset_not_new_selection_or_matching_name(self):
        other = self.library.save_named_draft(self.sid, "Other", {"place": "Elsewhere"},
                                              entry_id="", remember_last_view=False)
        other_id = other["crs_named_selected_id"]
        self.case.bake()
        self.library.select_named_bake(self.sid, other_id)
        self.assertTrue(preset_default(self.library, self.legacy))
        self.save_default(False)
        self.library.save_named_draft(self.sid, "Other", {"place": "Elsewhere"},
                                      entry_id=other_id, remember_last_view=True)
        self.library.select_named_bake(self.sid, other_id)
        self.assertFalse(preset_default(self.library, self.legacy))
        guest, queued, record = self.roundtrip()
        self.assertIs(record["html_remember_last_view_default"], False)
        self.assertEqual(guest.source_path(record).read_bytes(), self.original_bytes)

    def test_removed_original_preset_does_not_borrow_another_preset_default(self):
        other = self.library.save_named_draft(self.sid, "Other", {"place": "Other"},
                                              entry_id="", remember_last_view=True)
        self.case.bake()
        self.library.remove_named_bake(self.sid, self.entry, retain_revision_ids={self.legacy["id"]})
        self.assertIsNotNone(self.library.get(self.legacy["id"]))
        self.assertFalse(preset_default(self.library, self.legacy))
        self.assertNotEqual(other["crs_named_selected_id"], self.entry)


if __name__ == "__main__":
    unittest.main()
