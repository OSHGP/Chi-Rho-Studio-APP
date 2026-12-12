from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chi_rho_studio.template_manager import TemplateManager


class GraphicsDemandTests(unittest.TestCase):
    def test_missing_and_malformed_ratings_are_unknown(self):
        for performance in (None, [], "high", {}, {"graphics_demand": True},
                            {"graphics_demand": "extreme"}):
            with self.subTest(performance=performance):
                self.assertEqual(TemplateManager.graphics_demand(
                    {"performance": performance}), "unknown")
        self.assertEqual(TemplateManager.graphics_demand({}), "unknown")

    def package(self, home, kind, performance, css=".decoration { color: red; }"):
        manifest = {"format_version": 1, "package_type": kind,
                    "id": "example.clouds", "name": "Clouds",
                    "render_mode": "html_css", "stylesheet": "style.css"}
        if performance is not None:
            manifest["performance"] = performance
        archive = home / "package.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("manifest.json", json.dumps(manifest))
            z.writestr("style.css", css)
        return archive

    def test_install_and_reload_preserve_author_rating_for_both_types(self):
        for kind in ("background", "card"):
            for rating in ("low", "moderate", "high", "unknown"):
                with self.subTest(kind=kind, rating=rating), tempfile.TemporaryDirectory() as td:
                    home = Path(td)
                    manager = TemplateManager(home / "installed", home / "bundled")
                    archive = self.package(home, kind, {"graphics_demand": rating})
                    installed = manager.install(archive, kind)
                    self.assertEqual(installed["performance"]["graphics_demand"], rating)
                    fresh = TemplateManager(home / "installed", home / "bundled")
                    reloaded = fresh.get_background(installed["id"]) if kind == "background" else fresh.get_card(installed["id"])
                    self.assertEqual(reloaded["performance"]["graphics_demand"], rating)
                    stored = json.loads((home / "installed" / ("backgrounds" if kind == "background" else "cards") / installed["id"] / "manifest.json").read_text())
                    self.assertEqual(stored["performance"]["graphics_demand"], rating)

    def test_package_without_graphics_declaration_installs_as_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            manager = TemplateManager(home / "installed", home / "bundled")
            result = manager.install(self.package(home, "background", None))
            self.assertEqual(result["performance"]["graphics_demand"], "unknown")

    def test_every_rating_keeps_external_resource_rejection(self):
        for rating in ("low", "moderate", "high", "unknown"):
            with self.subTest(rating=rating), tempfile.TemporaryDirectory() as td:
                home = Path(td)
                manager = TemplateManager(home / "installed", home / "bundled")
                archive = self.package(home, "background", {"graphics_demand": rating},
                                       '@import url("https://example.invalid/clouds.css");')
                with self.assertRaises(ValueError):
                    manager.install(archive)
                self.assertFalse((home / "installed/backgrounds/example.clouds").exists())


if __name__ == "__main__":
    unittest.main()
