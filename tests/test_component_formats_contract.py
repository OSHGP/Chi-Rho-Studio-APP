"""Decorative packages cannot opt back into the host-page asset loader."""
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("_crs_component_formats")
package.__path__ = [str(ROOT / "chi_rho_studio")]
sys.modules[package.__name__] = package
TemplateManager = importlib.import_module(package.__name__ + ".template_manager").TemplateManager


class ComponentFormatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TemplateManager(self.root / "installed", self.root / "bundled")

    def write(self, root, kind, **changes):
        manifest = {"id": "test.decoration", "package_type": kind,
                    "render_mode": "html_css", "stylesheet": "style.css"} | changes
        home = root / (kind + "s") / manifest["id"]
        home.mkdir(parents=True, exist_ok=True)
        (home / "manifest.json").write_text(json.dumps(manifest))
        (home / "style.css").write_text("#stage { color: var(--crs-primary); }")
        (home / "page.js").write_text("document.body.dataset.compromised = 'yes';")
        (home / "worker.js").write_text("onmessage = () => postMessage({type:'ready'});")
        return home, manifest

    def test_page_scripts_and_unspecified_or_legacy_formats_rejected_on_install(self):
        for kind in ("background", "card"):
            for changes in ({"script": "page.js"}, {"render_mode": "legacy"}, {"render_mode": ""}):
                with self.subTest(kind=kind, changes=changes):
                    home, manifest = self.write(self.root / "source", kind, **changes)
                    archive = self.root / "decoration.zip"
                    with zipfile.ZipFile(archive, "w") as output:
                        for name in ("manifest.json", "style.css", "page.js"):
                            output.write(home / name, name)
                    with self.assertRaisesRegex(ValueError, "not supported|require render_mode"):
                        self.manager.install(archive)
                    self.assertFalse((self.manager.installed_root / (kind + "s") / manifest["id"]).exists())
            home, manifest = self.write(self.root / "source", kind)
            manifest.pop("render_mode")
            with self.assertRaisesRegex(ValueError, "require render_mode"):
                TemplateManager._validate_manifest(manifest, home)

    def test_existing_installed_and_guest_packages_cannot_bypass_validation(self):
        for source in ("installed", "guest"):
            root = self.root / source
            if source == "guest":
                self.manager.set_guest_root(root)
            for kind in ("background", "card"):
                with self.subTest(source=source, kind=kind):
                    self.write(root, kind, render_mode="legacy", script="page.js")
                    with self.assertRaises(ValueError):
                        self.manager.component_urls(kind, "test.decoration")
                    self.assertEqual(self.manager._list(kind), [])
                    self.assertTrue((root / (kind + "s") / "test.decoration/page.js").is_file())

    def test_unsupported_guest_collision_does_not_substitute_host_package(self):
        self.write(self.manager.installed_root, "card")
        self.write(self.root / "guest", "card", script="page.js")
        self.manager.set_guest_root(self.root / "guest")
        with self.assertRaisesRegex(ValueError, "page scripts"):
            self.manager.component_urls("card", "test.decoration")
        self.manager.set_guest_root(None)
        self.assertIn("/installed/", self.manager.component_urls("card", "test.decoration")["script_url"])

    def test_valid_html_and_worker_routes_never_supply_host_assets(self):
        for source in ("installed", "guest"):
            root = self.root / source
            if source == "guest":
                self.manager.set_guest_root(root)
            for kind in ("background", "card"):
                self.write(root, kind)
                urls = self.manager.component_urls(kind, "test.decoration")
                self.assertEqual(urls["script_url"], f"/component-html/{source}/{kind}s/test.decoration")
                self.assertEqual((urls["stylesheet_url"], urls["fragment_url"]), ("", ""))
            home, manifest = self.write(root, "background", worker_script="worker.js")
            manifest.pop("stylesheet"); manifest.pop("render_mode")
            (home / "manifest.json").write_text(json.dumps(manifest))
            urls = self.manager.component_urls("background", "test.decoration")
            self.assertEqual(urls["script_url"], f"/component-worker/{source}/backgrounds/test.decoration/worker.js")
            self.assertEqual((urls["stylesheet_url"], urls["fragment_url"]), ("", ""))

    def test_native_rendering_remains_reserved_for_bundled_packages(self):
        home, manifest = self.write(self.root / "bundled", "card", id="test.native", native_renderer=True)
        manifest.pop("render_mode"); manifest.pop("stylesheet")
        (home / "manifest.json").write_text(json.dumps(manifest))
        urls = self.manager.component_urls("card", "test.native")
        self.assertEqual((urls["stylesheet_url"], urls["fragment_url"], urls["script_url"]), ("", "", ""))
        with self.assertRaisesRegex(ValueError, "reserved"):
            TemplateManager._validate_manifest(manifest, home)


if __name__ == "__main__":
    unittest.main()
