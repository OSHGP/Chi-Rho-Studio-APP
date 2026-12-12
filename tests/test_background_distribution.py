"""Stock distribution and production fallback paths, without launching CEF."""
import ast
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.scene_styles import normalize_scene_style, normalize_scene_styles, normalize_presentation_appearance
from chi_rho_studio.scene_preview import build_scene_preview_state
from chi_rho_studio.state import OutputState
from chi_rho_studio.scene_component_fallback import resolve_scene_components

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
BUNDLED = ROOT / "chi_rho_studio/component_packages/bundled"


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manager = TemplateManager(Path(self.temp.name) / "installed", BUNDLED)

    def test_stock_inventory_and_retired_native_lookup(self):
        self.assertEqual({x["id"] for x in self.manager.list_backgrounds()},
            {"transparent", "single_color", "two_color_gradient", "gradient", "stars"})
        for old in ("gentle_rain", "quiet_clouds"):
            with self.assertRaises(KeyError):
                self.manager.get_background(old)
        self.assertTrue(self.manager.get_card("simple_frame")["built_in"])
        self.assertTrue(self.manager.get_card("none")["built_in"])

    def test_live_queue_and_preview_resolve_scene_default_without_losing_card(self):
        method = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == "_scene_component_urls")
        namespace = dict(json=json, resolve_scene_components=resolve_scene_components)
        exec(compile(ast.Module(body=[method], type_ignores=[]), "<production resolver>", "exec"), namespace)
        owner = SimpleNamespace(template_manager=self.manager)
        translator = SimpleNamespace(tr=lambda key, default, **kw: default.format(**kw))
        for old in ("gentle_rain", "quiet_clouds"):
            style = normalize_scene_style("bible", {"background_id": old, "card_id": "simple_frame"})
            preview = build_scene_preview_state("bible", style, self.manager, translator, {})
            self.assertEqual(preview["background_id"], "two_color_gradient")
            background, card = namespace["_scene_component_urls"](owner, style)
            state = OutputState()
            state.set_scene_style(style, background, card)
            self.assertEqual(state.snapshot()["background_id"], "two_color_gradient")
            self.assertEqual(state.snapshot()["card_id"], "simple_frame")

    def test_saved_scene_and_fixed_presentation_startup_fallback(self):
        # Execute the production startup normalization block, including its
        # available-library checks, without constructing the main window.
        function = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == "_set_settings"
            and any(isinstance(x, ast.Assign) and ast.unparse(x.targets[0]) == "self.scene_styles" for x in n.body))
        start = next(i for i,n in enumerate(function.body) if isinstance(n,ast.Assign)
            and ast.unparse(n.targets[0]) == "self.scene_styles")
        end = next(i for i,n in enumerate(function.body[start:], start) if isinstance(n,ast.Assign)
            and ast.unparse(n.targets[0]) == "self.presentation_aspect_ratio")
        module = ast.Module(body=function.body[start:end], type_ignores=[])
        for old in ("gentle_rain", "quiet_clouds"):
            owner = SimpleNamespace(template_manager=self.manager,
                _normalize_front_scene_image_selections=lambda value: {})
            settings = {"scene_styles": {"bible": {"background_id": old}},
                "presentation_appearance": {"background_mode": "fixed", "background_id": old}}
            namespace = dict(self=owner, settings=settings, legacy_scene={},
                normalize_scene_styles=normalize_scene_styles, resolve_scene_components=resolve_scene_components,
                normalize_presentation_appearance=normalize_presentation_appearance)
            exec(compile(module, "<production startup fallback>", "exec"), namespace)
            self.assertEqual(owner.scene_styles["bible"]["background_id"], "two_color_gradient")
            self.assertEqual(owner.presentation_appearance["background_id"], "gradient")
            self.assertEqual(owner.presentation_appearance["background_mode"], "fixed")

    def test_installed_and_guest_worker_with_retired_id_remains_confined(self):
        # Removal must not turn an installed worker into an old native effect.
        for component_id in ("gentle_rain", "quiet_clouds", "oshgp.gentle_rain_test"):
            archive = Path(self.temp.name) / "worker.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("manifest.json", json.dumps(dict(format_version=1,
                    package_type="background", id=component_id, worker_script="worker.js")))
                z.writestr("worker.js", "onmessage = () => {};")
            self.manager.install(archive, "background")
            url = self.manager.component_urls("background", component_id)["script_url"]
            self.assertTrue(url.startswith("/component-worker/installed/"))
        self.manager.set_guest_root(self.manager.installed_root)
        self.assertTrue(self.manager.component_urls("background", "gentle_rain")["script_url"].startswith("/component-worker/guest/"))


if __name__ == "__main__":
    unittest.main()
