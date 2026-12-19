"""New media names stay compact; titles, legacy IDs and package trees stay intact."""
import json
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chi_rho_studio.html_scene_bake import build_html_scene_bake_snapshot
from chi_rho_studio.html_scene_manifest import CRS_SCENE_SCHEMA, CRS_SCENE_VERSION
from chi_rho_studio.media_library import MAX_GENERATED_MEDIA_SLUG, MediaLibrary, _copy_html_tree


LONG_TITLE = "Announcements - " + "1234567890" * 20


class ManagedMediaPathTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.library = MediaLibrary(self.root / "media")

    def assert_compact_id(self, item):
        self.assertLessEqual(len(item["id"]), MAX_GENERATED_MEDIA_SLUG + 9)
        self.assertRegex(item["id"], r"-[a-f0-9]{8}$")

    def package(self, name="package"):
        package = self.root / name
        package.mkdir()
        entry = package / "index.html"
        entry.write_text("<!doctype html><title>Announcements</title>", encoding="utf-8")
        (package / "crs-scene.json").write_text(json.dumps({
            "schema": CRS_SCENE_SCHEMA,
            "version": CRS_SCENE_VERSION,
            "uses": [],
            "controls": [],
        }), encoding="utf-8")
        return entry

    def snapshot(self, item):
        return build_html_scene_bake_snapshot(
            package_checksum_sha256=item["package_checksum_sha256"],
            entry_point="index.html", controls={}, resolved_uses={},
        )

    def artifact(self):
        artifact = self.root / "artifact"
        artifact.mkdir()
        (artifact / "index.html").write_text("<!doctype html><title>Baked</title>", encoding="utf-8")
        child = artifact / "nested-assets"
        child.mkdir()
        (child / "style.css").write_text("body {}", encoding="utf-8")
        return artifact

    def test_import_file_packaged_file_and_relink_keep_long_original_name(self):
        source = self.root / ("original-" + "a" * 112 + ".png")
        source.write_bytes(b"image sample")
        item = self.library.import_file(source, "image", LONG_TITLE)
        self.assert_compact_id(item)
        self.assertEqual(item["title"], LONG_TITLE)
        self.assertEqual(item["original_filename"], source.name)
        self.assertLessEqual(len(self.library.source_path(item).stem), MAX_GENERATED_MEDIA_SLUG)
        self.assertEqual(self.library.source_path(item).suffix, ".png")

        replacement = self.root / ("replacement-" + "b" * 112 + ".png")
        replacement.write_bytes(b"replacement image")
        relinked = self.library.relink(item["id"], replacement)
        self.assertEqual(relinked["id"], item["id"])
        self.assertEqual(relinked["title"], LONG_TITLE)
        self.assertEqual(relinked["original_filename"], replacement.name)
        self.assertLessEqual(len(self.library.source_path(relinked).stem), MAX_GENERATED_MEDIA_SLUG)
        self.assertEqual(self.library.source_path(relinked).read_bytes(), b"replacement image")

        restored = self.library.import_packaged_file(source, kind="image", title=LONG_TITLE)
        self.assert_compact_id(restored)
        self.assertNotEqual(restored["id"], item["id"])
        self.assertEqual(restored["original_filename"], source.name)
        self.assertLessEqual(len(self.library.source_path(restored).stem), MAX_GENERATED_MEDIA_SLUG)
        self.assertEqual(self.library.source_path(restored).read_bytes(), b"image sample")
        self.library.reload()
        self.assertEqual(self.library.get(item["id"])["title"], LONG_TITLE)

    def test_long_title_bake_uses_compact_paths_and_preserves_title(self):
        source = self.library.import_html(self.package(), "Announcements")
        # This mirrors renaming the short imported item before the first Bake.
        source = self.library.rename(source["id"], LONG_TITLE)
        artifact = self.artifact()
        staging = []
        def capture_copy(src, dst):
            staging.append(dst)
            return _copy_html_tree(src, dst)

        with patch("chi_rho_studio.media_library._copy_html_tree", side_effect=capture_copy):
            baked = self.library.publish_html_scene_bake(source["id"], artifact, self.snapshot(source))
        self.assert_compact_id(baked)
        self.assertIn("-baked-", baked["id"])
        self.assertEqual(baked["title"], LONG_TITLE)
        self.assertEqual(self.library.get(source["id"])["title"], LONG_TITLE)
        self.assertEqual(self.library.get(source["id"])["crs_scene_baked_media_id"], baked["id"])
        self.assertLessEqual(len(staging[0].name), 36)
        self.assertFalse(staging[0].exists())
        path = self.library.source_path(baked)
        self.assertTrue((path.parent / "nested-assets" / "style.css").is_file())
        # Exercise the Windows path budget from the reported portable layout.
        root = PureWindowsPath(r"C:\Users\OSHGP\Desktop") / ("CRS-portable-windows64-" + "a" * 40) / "New folder" / "media"
        staged_path = root / "items" / staging[0].name / "nested-assets" / "style.css"
        final_path = root / PureWindowsPath(baked["source"]["root"]) / "nested-assets" / "style.css"
        self.assertLess(len(str(staged_path)), 260)
        self.assertLess(len(str(final_path)), 260)

    def test_legacy_id_and_existing_bake_survive_rebake_and_reload(self):
        source = self.library.import_html(self.package(), LONG_TITLE)
        # An older build could allocate a long ID. Restore an original preferred
        # ID to verify that this maintenance fix does not migrate identities.
        artifact = self.artifact()
        legacy_id = "legacy-baked-" + "x" * 76
        first = self.library.publish_html_scene_bake(source["id"], artifact, self.snapshot(source))
        legacy_root = self.library.items_root / legacy_id
        self.library.source_path(first).parent.rename(legacy_root)
        original_record = self.library._items.pop(first["id"])
        original_record["id"] = legacy_id
        original_record["source"]["root"] = legacy_root.relative_to(self.library.root).as_posix()
        self.library._items[legacy_id] = original_record
        self.library._items[source["id"]]["crs_scene_baked_media_id"] = legacy_id
        self.library.save()
        self.library.reload()
        self.assertEqual(self.library.get(legacy_id)["id"], legacy_id)
        self.assertEqual(self.library.get(source["id"])["crs_scene_baked_media_id"], legacy_id)

        paths = []
        original = self.library._new_staging_path
        def collect(operation, item_id):
            path = original(operation, item_id)
            paths.append(path)
            return path

        (artifact / "index.html").write_text("<title>Rebaked</title>", encoding="utf-8")
        with patch.object(self.library, "_new_staging_path", side_effect=collect):
            second = self.library.publish_html_scene_bake(source["id"], artifact, self.snapshot(source))
        self.assertEqual(second["id"], legacy_id)
        self.assertEqual(second["source"]["root"], original_record["source"]["root"])
        self.assertEqual(second["title"], LONG_TITLE)
        self.assertEqual(self.library.source_path(second).read_text(encoding="utf-8"), "<title>Rebaked</title>")
        self.assertEqual(len(paths), 2)
        self.assertTrue(all(len(path.name) <= 36 and not path.exists() for path in paths))
        self.library.reload()
        self.assertEqual(self.library.get(legacy_id)["id"], legacy_id)

    def test_packaged_html_preferred_id_is_not_truncated(self):
        source = self.package()
        legacy_id = "existing-legacy-" + "z" * 65
        restored = self.library.import_packaged_html(source, preferred_id=legacy_id, title=LONG_TITLE)
        self.assertEqual(restored["id"], legacy_id)
        self.assertEqual(restored["title"], LONG_TITLE)
        self.library.reload()
        self.assertEqual(self.library.get(legacy_id)["source"], restored["source"])


if __name__ == "__main__":
    unittest.main()
