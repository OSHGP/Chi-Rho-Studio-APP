"""A logical named Media row previews its selected published revision."""

import unittest

from chi_rho_studio.named_bakes import selected_bake_preview_record


class PreviewRecordTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "id": "source",
            "kind": "html",
            "crs_scene_manifest": {},
            "crs_named_selected_id": "one",
            "crs_named_bakes": [
                {"id": "one", "baked_media_id": "revision-one"},
                {"id": "two", "baked_media_id": "revision-two"},
            ],
        }
        self.revisions = {
            name: {
                "id": f"revision-{name}",
                "kind": "html",
                "crs_named_source_id": "source",
                "crs_named_bake_id": name,
                "crs_scene_bake": {},
            }
            for name in ("one", "two")
        }

    def test_switching_presets_selects_their_own_thumbnail_record(self):
        library = _Library(self.revisions)
        self.assertEqual(
            selected_bake_preview_record(self.source, library)["id"],
            "revision-one",
        )
        self.source["crs_named_selected_id"] = "two"
        self.assertEqual(
            selected_bake_preview_record(self.source, library)["id"],
            "revision-two",
        )

    def test_unbaked_and_mismatched_revisions_remain_source_rows(self):
        library = _Library(self.revisions)
        self.source["crs_named_bakes"][0]["baked_media_id"] = ""
        self.assertIs(selected_bake_preview_record(self.source, library), self.source)

        self.source["crs_named_bakes"][0]["baked_media_id"] = "revision-two"
        self.assertIs(selected_bake_preview_record(self.source, library), self.source)

        self.source["crs_named_bakes"][0]["baked_media_id"] = "revision-one"
        library.revisions["one"]["crs_named_source_id"] = "other-source"
        self.assertIs(selected_bake_preview_record(self.source, library), self.source)

    def test_ordinary_media_keeps_its_own_preview(self):
        ordinary = {"id": "plain", "kind": "html"}
        self.assertIs(selected_bake_preview_record(ordinary, _Library({})), ordinary)

class _Library:
    def __init__(self, revisions):
        self.revisions = revisions

    def get(self, media_id):
        return next(
            (record for record in self.revisions.values() if record["id"] == media_id),
            None,
        )


if __name__ == "__main__":
    unittest.main()
