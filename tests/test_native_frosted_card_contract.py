"""Native Frosted Glass routing, local preferences and package trust boundary."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.template_manager import TemplateManager

BUNDLED = ROOT / "chi_rho_studio/component_packages/bundled"


class NativeFrostedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TemplateManager(self.root / "installed", BUNDLED)

    def test_builtin_has_controls_but_no_package_execution_urls(self):
        card = self.manager.get_card("frosted_glass")
        self.assertTrue(card["native_renderer"])
        self.assertTrue(card["built_in"])
        self.assertEqual(card["theme_compatibility"], "full")
        self.assertTrue(card["capabilities"]["blur"])
        self.assertTrue(card["capabilities"]["frost"])
        self.assertEqual(card["visual_defaults"], {"blur": 50, "frost": 20})
        self.assertFalse((BUNDLED / "cards/frosted_glass/style.css").exists())
        urls = self.manager.component_urls("card", "frosted_glass")
        for key in ("stylesheet_url", "fragment_url", "script_url"):
            self.assertEqual(urls[key], "")

    def test_saved_local_controls_survive_manager_recreation(self):
        self.manager.update_component_visual_defaults("card", "frosted_glass",
                                                     {"blur": 83, "frost": 37})
        reopened = TemplateManager(self.root / "installed", BUNDLED)
        self.assertEqual(reopened.get_card("frosted_glass")["visual_defaults"],
                         {"blur": 83, "frost": 37})
        self.assertEqual(reopened.component_urls("card", "frosted_glass")["stylesheet_url"], "")

    def test_installed_and_guest_packages_cannot_claim_native_rendering(self):
        manifest = json.loads((BUNDLED / "cards/frosted_glass/manifest.json").read_text())
        manifest["id"] = "test.native-card"
        manifest["native_renderer"] = True
        manifest["built_in"] = True  # An author-supplied flag cannot grant trust.
        archive = self.root / "pretend.chirho-card"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("manifest.json", json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "reserved for bundled"):
            self.manager.install(archive, expected_type="card")
        home = self.root / "guest/cards/test.native-card"
        home.mkdir(parents=True)
        (home / "manifest.json").write_text(json.dumps(manifest))
        self.manager.set_guest_root(self.root / "guest")
        with self.assertRaisesRegex(ValueError, "reserved for bundled"):
            self.manager.get_card("test.native-card")
        self.assertFalse((self.root / "installed/cards/test.native-card").exists())

    def test_guest_same_id_cannot_replace_native_stock_card(self):
        home = self.root / "guest/cards/frosted_glass"
        home.mkdir(parents=True)
        (home / "manifest.json").write_text(json.dumps({
            "format_version": 1, "package_type": "card", "id": "frosted_glass",
            "name": "Guest impostor", "stylesheet": "style.css", "script": "script.js"
        }))
        (home / "style.css").write_text(".content-window{display:none}")
        (home / "script.js").write_text("window.bad=true")
        self.manager.set_guest_root(self.root / "guest")
        card = self.manager.get_card("frosted_glass")
        self.assertEqual(card["name"], "Frosted Glass")
        self.assertTrue(card["built_in"])
        self.assertEqual(self.manager.component_urls("card", "frosted_glass")["script_url"], "")


if __name__ == "__main__":
    unittest.main()
