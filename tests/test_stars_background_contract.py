from __future__ import annotations

import json
from pathlib import Path
import sys
import shutil
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.template_manager import TemplateManager

PACKAGE = ROOT / "chi_rho_studio/component_packages/bundled/backgrounds/stars"


class StarsBackgroundContract(unittest.TestCase):
    def test_bundled_assets_use_normal_package_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / "installed")
            component = manager.get_background("stars")
            self.assertTrue(component["built_in"])
            self.assertFalse(component["native_renderer"])
            self.assertEqual(component["theme_compatibility"], "full")
            urls = manager.component_urls("background", "stars")
            self.assertEqual(urls["stylesheet_url"], "/component-assets/bundled/backgrounds/stars/style.css")
            self.assertEqual(urls["script_url"], "/component-assets/bundled/backgrounds/stars/script.js")
            self.assertEqual(urls["fragment_url"], "")
            capabilities = component["capabilities"]
            self.assertTrue(capabilities["animation"])
            self.assertTrue(capabilities["static_mode"])
            self.assertTrue(capabilities["reduced_motion"])
            self.assertTrue(capabilities["speed"])
            self.assertFalse(capabilities["angle"])
            self.assertFalse(capabilities["travel"])
            self.assertEqual(len(capabilities["directions"]), 4)

    def test_installed_package_cannot_replace_stars(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = TemplateManager(Path(directory) / "installed")
            archive = Path(directory) / "stars.zip"
            with zipfile.ZipFile(archive, "w") as package:
                for path in PACKAGE.iterdir():
                    package.write(path, path.name)
            with self.assertRaisesRegex(ValueError, "bundled"):
                manager.install(archive)

    def test_secondary_accent_variables_are_accepted_in_custom_css(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "manifest.json").write_text(json.dumps({
                "format_version": 1, "package_type": "background",
                "id": "test.secondary_accent", "name": "Secondary Accent",
            }))
            (root / "style.css").write_text(
                "#backgroundHost { color: var(--crs-accent-secondary); "
                "background: rgba(var(--crs-accent-secondary-rgb), .2); }"
            )
            component = TemplateManager._validate_manifest(
                json.loads((root / "manifest.json").read_text()), root,
                expected_type="background"
            )
            self.assertEqual(component["theme_compatibility"], "full")

    @unittest.skipUnless(shutil.which("node"), "Node is optional for script lifecycle checks")
    def test_script_lifecycle_and_motion(self):
        subprocess.run(
            [shutil.which("node"), str(ROOT / "tests/test_stars_background_runtime.cjs")],
            check=True, capture_output=True, text=True, timeout=10,
        )

    def test_stars_names_and_descriptions_are_localized(self):
        for locale in ("en-US", "ru-RU"):
            payload = json.loads((ROOT / "locales" / f"{locale}.json").read_text())
            entry = payload["builtin_content"]["backgrounds"]["stars"]
            self.assertTrue(entry["name"])
            self.assertTrue(entry["description"])
        self.assertEqual(entry["name"], "Звёзды")


if __name__ == "__main__":
    unittest.main()
