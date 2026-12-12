"""Build/import/bake/export the actual small Controller demonstration package."""

import copy
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.html_scene_publish import bake_html_scene_media
from chi_rho_studio.html_scene_bake import assemble_html_scene_bake
from chi_rho_studio.html_view_state import view_definition
from chi_rho_studio.package_operator_help import read_operator_tooltip
from chi_rho_studio.service_plans import save_service_plan, load_service_plan

ROOT = Path(__file__).resolve().parents[1]


class ControllerPackageTests(unittest.TestCase):
    def test_real_import_authored_defaults_bake_help_source_isolation_and_guest_plan(
        self,
    ):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            library = MediaLibrary(root / "library")
            archive = root / "test.zip"
            with zipfile.ZipFile(archive, "w") as zipped:
                for source in (ROOT / "examples/controller-test").iterdir():
                    zipped.write(source, source.name)
            record = library.import_html_package(archive)
            self.assertEqual(record["title"], "Controller Test")
            sid = record["id"]
            before = library.source_path(record).read_bytes()
            source = library.ensure_named_bakes(sid)
            entry = source["crs_named_selected_id"]
            values = assemble_html_scene_bake(source)["controls"]
            self.assertEqual(values["layout"], "All controls")
            self.assertTrue(values["cities"])
            self.assertIn(
                "single-click",
                read_operator_tooltip(library.source_path(record).parent).lower(),
            )
            library.save_named_draft(
                sid, "Main", values, entry_id=entry, remember_last_view=True
            )
            assets = root / "assets"
            assets.mkdir()
            baked = bake_html_scene_media(library, sid, user_assets_dir=assets)
            self.assertEqual(
                view_definition(baked), {"version": 1, "schema": "controller-demo-v1"}
            )
            self.assertEqual(
                (library.source_path(baked).parent / "controller.js").read_bytes(),
                (ROOT / "examples/controller-test/controller.js").read_bytes(),
            )
            self.assertEqual(library.source_path(library.get(sid)).read_bytes(), before)
            plan = root / "controller.chirho"
            queue = [
                {
                    "type": "media",
                    "media_kind": "html",
                    "media_id": baked["id"],
                    "html_remember_last_view": True,
                    "reference": "Controller Test",
                    "source_snapshot": copy.deepcopy(baked.get("source", {})),
                }
            ]
            save_service_plan(
                plan,
                name="Controller Test",
                queue=queue,
                app_version="0.15.1jp",
                media_library=library,
            )
            guest = MediaLibrary(root / "guest")
            loaded = load_service_plan(plan, media_library=guest)
            item = loaded["queue"][0]
            self.assertTrue(item["html_remember_last_view"])
            self.assertEqual(
                view_definition(guest.get(item["media_id"])), view_definition(baked)
            )


if __name__ == "__main__":
    unittest.main()
