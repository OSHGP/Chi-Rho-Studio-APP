from __future__ import annotations
import ast
import copy
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.state import OutputState
from chi_rho_studio.scene_component_fallback import resolve_scene_component

def ui_method(owner, name):
    """Execute the production method without constructing Qt or media devices."""
    source = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
    cls = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == owner)
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    fn.decorator_list = []
    namespace = {"json": json, "resolve_scene_component": resolve_scene_component}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(ROOT / "chi_rho_studio/main_window.py"), "exec"), namespace)
    return namespace[name]

def asset(identity, script=""):
    return {"id": identity, "stylesheet_url": "/" + identity + ".css",
            "fragment_url": "", "script_url": script, "capabilities": {}}

class Library:
    def get_background(self, identity): return {}
    def get_card(self, identity): return {}
    def _normalize_background_visual_defaults(self, component, values): return values
    def _normalize_card_visual_defaults(self, component, values): return values
    def component_urls(self, role, identity):
        if identity == "deleted": raise KeyError(identity)
        return asset(identity)

class Editor:
    def __init__(self, values):
        self.saved = copy.deepcopy(values); self.calls = 0
        self.background_combo = types.SimpleNamespace(choice="background:" + values.get("background_id", ""))
        self.card_combo = types.SimpleNamespace(choice="card:" + values.get("card_id", ""))
    @staticmethod
    def _select_data(combo, value): combo.choice = value
    def values(self): return copy.deepcopy(self.saved)
    def set_values(self, values):
        # Real refresh_components reads the previous encoded choice first.
        for role in ("background", "card"):
            if values.get(f"{role}_source", "component") == "component":
                assert getattr(self, f"{role}_combo").choice == f"{role}:" + values.get(f"{role}_id", "")
        self.saved = copy.deepcopy(values); self.calls += 1

class RemovalTests(unittest.TestCase):
    def setUp(self):
        clock = patch("chi_rho_studio.state.time.time", return_value=100.0)
        clock.start()
        self.addCleanup(clock.stop)
        monotonic = patch("chi_rho_studio.gradient_timeline.time.monotonic", return_value=100.0)
        monotonic.start()
        self.addCleanup(monotonic.stop)
        self.state = OutputState()
        self.state._state.update({
            "background_id": "deleted", "background_source": "component",
            "background_stylesheet_url": "", "background_fragment_url": "",
            "background_script_url": "/component-worker/installed/backgrounds/deleted/worker.js",
            "background_capabilities": {"motion": True},
            "card_id": "frosted_glass", "card_stylesheet_url": "/frosted_glass.css",
            "presentation_background_id": "deleted", "presentation_background_source": "component",
            "presentation_background_script_url": "/deleted/worker.js",
            "presentation_card_id": "simple_frame", "presentation_card_stylesheet_url": "/simple_frame.css",
            "card_position": "bottom", "font_size": 38, "scroll_top": 725,
            "verse_index": 4, "media_url": "/media/live.mp4", "announcement_position": 17.5,
            "announcement_playback_state": "playing", "presentation_background_mode": "fixed",
        })

    def test_background_repairs_both_outputs_preserving_content_and_card(self):
        before = self.state.snapshot()
        self.assertTrue(self.state.repair_removed_scene_components({"background": {"deleted": asset("transparent")}}))
        after = self.state.snapshot()
        for prefix in ("", "presentation_"):
            self.assertEqual(after[prefix + "background_id"], "transparent")
            self.assertEqual(after[prefix + "background_script_url"], "")
        changed = {key for key in after if after[key] != before.get(key)}
        allowed = {"revision"} | {prefix + "background_" + suffix
            for prefix in ("", "presentation_")
            for suffix in ("id", "stylesheet_url", "fragment_url", "script_url", "capabilities")}
        self.assertLessEqual(changed, allowed)
        self.assertEqual(after["content_revision"], before["content_revision"])
        self.assertEqual(after["revision"], before["revision"] + 1)
        self.assertEqual(after["card_id"], "frosted_glass")

    def test_removed_card_keeps_background_and_independent_presentation_card(self):
        before = self.state.snapshot()
        self.state.repair_removed_scene_components({"card": {"frosted_glass": asset("plain_panel")}})
        after = self.state.snapshot()
        self.assertEqual(after["card_id"], "plain_panel")
        self.assertEqual(after["presentation_card_id"], "simple_frame")
        for key in before:
            if "background" in key: self.assertEqual(after[key], before[key])

    def test_repeated_or_unrelated_removal_is_quiet(self):
        replacements = {"background": {"deleted": asset("transparent")}}
        self.assertTrue(self.state.repair_removed_scene_components(replacements))
        before = self.state.snapshot()
        self.assertFalse(self.state.repair_removed_scene_components(replacements))
        self.assertFalse(self.state.repair_removed_scene_components({"card": {"unknown": asset("plain_panel")}}))
        self.assertEqual(self.state.snapshot(), before)

    def test_image_source_survives_latent_component_repair(self):
        self.state._state.update({"background_source": "image", "background_image_url": "/selected.png",
                                  "presentation_background_mode": "follow"})
        self.state.repair_removed_scene_components({"background": {"deleted": asset("transparent")}})
        after = self.state.snapshot()
        self.assertEqual(after["background_source"], "image")
        self.assertEqual(after["background_image_url"], "/selected.png")
        self.assertEqual(after["background_capabilities"], {})
        self.assertEqual(after["presentation_background_mode"], "follow")

    def test_settings_repairs_scene_and_presentation_values(self):
        scene = Editor({"background_id": "deleted", "card_id": "frosted_glass", "font_size": 54})
        presentation = Editor({"background_id": "deleted", "card_id": "simple_frame", "background_mode": "fixed"})
        other = Editor({"background_id": "stars", "card_id": "simple_frame"})
        dialog = types.SimpleNamespace(template_manager=Library(), scene_style_editors={"bible": scene, "hymn": other},
                                       presentation_appearance_editor=presentation)
        ui_method("SettingsDialog", "_repair_removed_scene_package_choices")(dialog, [("background", "deleted")])
        self.assertEqual(scene.saved["background_id"], "two_color_gradient")
        self.assertEqual(scene.saved["card_id"], "frosted_glass")
        self.assertEqual(scene.saved["font_size"], 54)
        self.assertEqual(presentation.saved["background_id"], "gradient")
        self.assertEqual(presentation.saved["background_mode"], "fixed")
        self.assertEqual(other.calls, 0)

    def test_saved_defaults_repair_without_applying_pending_draft(self):
        calls = []
        owner = types.SimpleNamespace(template_manager=Library(), state=self.state,
            scene_styles={"bible": {"background_id": "deleted", "card_id": "frosted_glass", "font_size": 54}},
            presentation_appearance={"background_id": "stars", "card_id": "simple_frame"},
            _refresh_front_scene_image_controls_for_queue_selection=lambda: calls.append("controls"),
            _refresh_output_settings_pending_state=lambda: calls.append("pending"),
            _save_session=lambda: calls.append("saved"))
        ui_method("MainWindow", "_repair_removed_scene_packages")(owner, [("background", "deleted")])
        self.assertEqual(owner.scene_styles["bible"]["background_id"], "two_color_gradient")
        self.assertEqual(owner.scene_styles["bible"]["font_size"], 54)
        self.assertEqual(self.state.snapshot()["font_size"], 38)
        self.assertEqual(owner.presentation_appearance["background_id"], "stars")
        self.assertEqual(calls, ["controls", "pending", "saved"])

    def test_guest_removal_reveals_same_id_host_asset(self):
        library = Library()
        library.component_urls = lambda role, identity: asset(identity, "/host/script.js")
        editor = Editor({"background_id": "deleted", "card_id": "plain_panel"})
        dialog = types.SimpleNamespace(template_manager=library, scene_style_editors={"bible": editor})
        ui_method("SettingsDialog", "_repair_removed_scene_package_choices")(dialog, [("background", "deleted")])
        self.assertEqual(editor.saved["background_id"], "deleted")
        self.assertEqual(editor.calls, 1)

if __name__ == "__main__": unittest.main()
