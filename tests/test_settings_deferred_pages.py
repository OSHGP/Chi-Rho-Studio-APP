"""Exercise actual Settings methods without starting CRS or its renderers."""
import ast
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "chi_rho_studio/main_window.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
CLASS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "SettingsDialog")


def method(name, **globals_):
    node = copy.deepcopy(next(n for n in CLASS.body if isinstance(n, ast.FunctionDef) and n.name == name))
    node.decorator_list = []
    for child in ast.walk(node):
        if isinstance(child, ast.arg): child.annotation = None
        if isinstance(child, ast.FunctionDef): child.returns = None
    module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
    namespace = {"copy": copy, "Path": Path, **globals_}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace[name]


class Widget:
    def __init__(self, data="value"): self.data = data
    def currentData(self): return self.data
    def text(self): return self.data
    def toPlainText(self): return self.data
    def isChecked(self): return False
    def value(self): return 35
    def transition_name(self): return "Cut"
    def duration(self): return 300
    def color(self): return "#123456"


class DraftTests(unittest.TestCase):
    def draft(self):
        values_node = next(n for n in CLASS.body if isinstance(n, ast.FunctionDef) and n.name == "values")
        attrs = {n.attr for n in ast.walk(values_node) if isinstance(n, ast.Attribute)
                 and isinstance(n.value, ast.Name) and n.value.id == "self"}
        deferred = {name for name in attrs if name.startswith(("quick_output_", "idle_", "function_button_"))}
        deferred |= {"appearance_preview", "presentation_appearance_editor", "hymn_title_page_default_combo",
                     "scroll_mode_combo", "context_opacity_spin"}
        d = SimpleNamespace(**{name: Widget() for name in attrs - deferred})
        d._settings_open_values = {
            "scroll_mode": "verse", "context_opacity": 22,
            "quick_output_slots": [{"label": "Saved", "button_type": "obs_scene"}],
            "function_button_group_sizes": [1], "function_button_group_names": ["Music", "", "", ""],
            "obs_scene_slots": [{"scene": "Saved OBS"}],
            "idle_title": "Welcome", "idle_subtitle": "Saved subtitle", "idle_use_church_logo": True,
            "idle_layout": "centered_logo", "idle_image_fit": "contain",
            "idle_show_title": True, "idle_show_subtitle": False,
        }
        d._scene_styles = {"bible": {"font_size": 50}, "hymn": {"hymn_title_page_mode": "first"},
                           "announcement": {"card_position": "left"}}
        d.scene_style_editors = {}
        d._presentation_appearance = {"card_size": "fullscreen"}
        d._theme_assignments = {"bible": "saved_theme"}
        d._theme_profiles = {"saved_theme": {"name": "Saved theme"}}
        d._active_theme = "saved_theme"
        d._file_dialog_folders = {}
        d._church_identity_links = []
        d._logo_value = "/user-assets/idle.png"
        d._keyboard_shortcut_values = lambda: {"settings": "Ctrl+,"}
        d._selected_catalog_language_codes = lambda: ["eng"]
        d._obs_combo_value = lambda widget: widget.currentData()
        d.translator = SimpleNamespace(available_locales=lambda: ["en-US"])
        d.workspace = SimpleNamespace(paths=SimpleNamespace(root=Path("/workspace")))
        return d

    def values(self, d):
        return method("values", MAX_QUICK_OUTPUT_SLOTS=12, MAX_OBS_SCENE_SLOTS=8,
                      DEFAULT_OBS_TRANSITION="Cut", DEFAULT_OBS_TRANSITION_DURATION=300,
                      DEFAULT_REMOTE_CATALOG_URL="catalog", DEFAULT_LANGUAGE_CATALOG_URL="languages",
                      DEFAULT_OBS_SCENE_ICON="scene", DEFAULT_OBS_SCENE_ICON_COLOR="#fff",
                      normalize_church_identity=lambda v: v,
                      normalize_quick_output_icon=lambda v: v,
                      normalize_obs_scene_icon=lambda v: v,
                      normalize_obs_scene_icon_color=lambda v: v,
                      preferred_catalog_language_codes=lambda v: ["eng"])(d)

    def test_unopened_pages_preserve_complete_saved_draft(self):
        d = self.draft()
        saved = copy.deepcopy(d._settings_open_values)
        result = self.values(d)
        for key, value in saved.items(): self.assertEqual(result[key], value, key)
        self.assertEqual(result["scene_styles"], d._scene_styles)
        self.assertEqual(result["presentation_appearance"], d._presentation_appearance)
        self.assertEqual(result["theme_profiles"], d._theme_profiles)
        result["scene_styles"]["bible"]["font_size"] = 1
        result["quick_output_slots"][0]["label"] = "Changed"
        self.assertEqual(d._scene_styles["bible"]["font_size"], 50)
        self.assertEqual(d._settings_open_values, saved)

    def test_loaded_appearance_reads_edits_and_preserves_other_scene(self):
        d = self.draft()
        d.appearance_preview = object()
        d.scroll_mode_combo = Widget("continuous")
        d.context_opacity_spin = Widget()
        d.hymn_title_page_default_combo = Widget("last")
        d.scene_style_editors = {"bible": SimpleNamespace(values=lambda: {"font_size": 42})}
        d.presentation_appearance_editor = SimpleNamespace(values=lambda: {"card_size": "large"})
        result = self.values(d)
        self.assertEqual(result["scroll_mode"], "continuous")
        self.assertEqual(result["scene_styles"]["bible"], {"font_size": 42})
        self.assertEqual(result["scene_styles"]["hymn"]["hymn_title_page_mode"], "last")
        self.assertEqual(result["scene_styles"]["announcement"], d._scene_styles["announcement"])
        self.assertEqual(result["presentation_appearance"], {"card_size": "large"})

    def test_loaded_function_buttons_save_edits_not_original_snapshot(self):
        d = self.draft()
        node = next(n for n in CLASS.body if isinstance(n, ast.FunctionDef) and n.name == "values")
        for name in {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)
                     and isinstance(n.value, ast.Name) and n.value.id == "self"}:
            if name.startswith("quick_output_") and name != "quick_output_slot_count":
                setattr(d, name, [Widget("edited") for _ in range(12)])
        d.quick_output_group_combos = [Widget(0) for _ in range(12)]
        d.quick_output_type_combos = [Widget("obs_scene") for _ in range(12)]
        d.function_button_group_sizes = [2]
        d.function_button_group_name_entries = [Widget("Edited group")]
        result = self.values(d)
        self.assertEqual(len(result["quick_output_slots"]), 12)
        self.assertEqual(result["quick_output_slots"][0]["label"], "edited")
        self.assertEqual(result["obs_scene_slots"][0]["scene"], "edited")
        self.assertEqual(result["function_button_group_names"], ["Edited group"])
        self.assertEqual(d._settings_open_values["quick_output_slots"][0]["label"], "Saved")

    def test_custom_theme_without_editor_does_not_read_missing_widgets(self):
        d = self.draft()
        method("_update_theme")(d, show_feedback=False)
        self.assertEqual(d._theme_profiles, {"saved_theme": {"name": "Saved theme"}})


class DeferredPageTests(unittest.TestCase):
    def fixture(self):
        added = []
        page = SimpleNamespace(layout=lambda: SimpleNamespace(addWidget=added.append))
        calls = []
        page._settings_page_factory = lambda: calls.append("build") or SimpleNamespace()
        d = SimpleNamespace(isVisible=lambda: True, _settings_autosave_ready=True,
                            settings_stack=SimpleNamespace(currentIndex=lambda: 2, widget=lambda index: page),
                            _settings_scroll_areas={}, _settings_displayed_item=object(),
                            _appearance_tree_item_to_page={}, _initial_navigation_state={},
                            _appearance_stack_index=3)
        d._restore_loaded_settings_scroll_positions = lambda i: method("_restore_loaded_settings_scroll_positions")(d, i)
        return d, page, calls, added

    def load(self, d): method("_load_current_settings_page", QScrollArea=Widget,
                             QTimer=SimpleNamespace(singleShot=lambda delay, callback: callback()))(d)

    def test_page_builds_once_and_keeps_stack_identity(self):
        d, page, calls, added = self.fixture()
        self.load(d); self.load(d)
        self.assertEqual(calls, ["build"])
        self.assertEqual(len(added), 1)
        self.assertFalse(hasattr(page, "_settings_page_factory"))
        self.assertTrue(d._settings_autosave_ready)

    def test_hidden_dialog_does_not_build_page(self):
        d, page, calls, added = self.fixture()
        d.isVisible = lambda: False
        self.load(d)
        self.assertEqual(calls, [])
        self.assertTrue(hasattr(page, "_settings_page_factory"))

    def test_failure_restores_autosave_guard_and_retains_factory(self):
        d, page, calls, added = self.fixture()
        def fail(): raise RuntimeError("construction failed")
        page._settings_page_factory = fail
        with self.assertRaises(RuntimeError): self.load(d)
        self.assertTrue(d._settings_autosave_ready)
        self.assertTrue(hasattr(page, "_settings_page_factory"))


if __name__ == "__main__": unittest.main()
