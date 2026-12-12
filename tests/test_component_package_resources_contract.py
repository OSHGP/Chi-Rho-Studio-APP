"""Exercise real component ZIP installs without a GUI or application workspace."""
from __future__ import annotations

import importlib
import json
import stat
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Load the real modules in an isolated namespace; do not initialize the GUI.
package = types.ModuleType("_crs_component_boundary")
package.__path__ = [str(ROOT / "chi_rho_studio")]
sys.modules[package.__name__] = package
TemplateManager = importlib.import_module(package.__name__ + ".template_manager").TemplateManager
validate_resources = importlib.import_module(package.__name__ + ".component_security").validate_component_resources


class ComponentResourceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.manager = TemplateManager(self.root / "installed", self.root / "bundled")

    def archive(self, kind, files, **manifest_changes):
        manifest = {"format_version": 1, "package_type": kind, "id": "test." + kind,
                    "name": "Test decoration", "stylesheet": "style.css", "render_mode": "html_css"}
        manifest.update(manifest_changes)
        archive = self.root / (kind + ".zip")
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("manifest.json", json.dumps(manifest))
            for name, contents in files.items():
                output.writestr(name, contents)
        return archive

    def test_missing_outside_web_and_api_dependencies_are_rejected(self):
        cases = [
            ({"style.css": "body {background:url(missing.png)}"}, {}),
            ({"style.css": "body {background:url(../../outside.png)}"}, {}),
            ({"style.css": "body {background:url(%2e%2e/%2e%2e/outside.png)}"}, {}),
            ({"style.css": '@import "https://example.invalid/design.css";'}, {}),
            ({"style.css": "body {background:url(//example.invalid/picture.png)}"}, {}),
            ({"style.css": "", "fragment.html": '<img src="/api/state">'}, {"fragment": "fragment.html"}),
            ({"style.css": "", "fragment.html": '<iframe src="https://example.invalid/"></iframe>'}, {"fragment": "fragment.html"}),
            ({"style.css": "", "script.js": "fetch('/api/continuous-step');"}, {"script": "script.js"}),
            ({"style.css": "", "script.js": "fetch('https://example.invalid/');"}, {"script": "script.js"}),
            ({"style.css": "", "art.svg": '<svg xmlns="http://www.w3.org/2000/svg"><image href="../../outside.png"/></svg>'}, {}),
        ]
        for kind in ("card", "background"):
            for index, (files, manifest) in enumerate(cases):
                with self.subTest(kind=kind, case=index):
                    with self.assertRaises(ValueError):
                        self.manager.install(self.archive(kind, files, **manifest), expected_type=kind)
                    self.assertFalse((self.root / "installed" / (kind + "s") / ("test." + kind)).exists())

    def test_nested_local_dependencies_and_inline_data_are_portable(self):
        for kind in ("card", "background"):
            with self.subTest(kind=kind):
                files = {
                    "style.css": '@import "assets/detail.css"; body {background:url(data:image/png;base64,AA==)}',
                    "assets/detail.css": '.edge {background:url("../picture.png")}',
                    "picture.png": b"fixture",
                    "fragment.html": '<img src="picture.png"><div class="edge"></div>',
                }
                installed = self.manager.install(self.archive(kind, files, fragment="fragment.html"))
                self.assertEqual(installed["id"], "test." + kind)
                target = self.root / "installed" / (kind + "s") / installed["id"]
                self.assertEqual((target / "picture.png").read_bytes(), b"fixture")

    def test_zip_symlinks_and_platform_ambiguous_paths_are_rejected(self):
        for name in ("link.css", "assets\\escape.css", "C:escape.css", "../escape.css"):
            with self.subTest(name=name):
                archive = self.archive("card", {"style.css": ""})
                with zipfile.ZipFile(archive, "a") as output:
                    entry = zipfile.ZipInfo(name)
                    if name == "link.css":
                        entry.create_system = 3
                        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                    output.writestr(entry, "../outside.css")
                with self.assertRaises(ValueError):
                    self.manager.install(archive)

    def test_existing_directory_symlinks_are_rejected(self):
        package = self.root / "package"
        package.mkdir()
        outside = self.root / "outside.css"
        outside.write_text("body {}")
        (package / "style.css").symlink_to(outside)
        with self.assertRaises(ValueError):
            validate_resources(package)

    def test_missing_declared_file_remains_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.install(self.archive("card", {"style.css": ""}, script="missing.js"))

    def test_computed_page_script_requests_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "page scripts are not supported"):
            self.manager.install(self.archive("background", {
                "style.css": "", "script.js": "fetch(computedDestination);"
            }, script="script.js"))


if __name__ == "__main__":
    unittest.main()
