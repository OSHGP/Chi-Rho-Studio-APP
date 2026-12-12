"""Installed Background controls, persistence and production Qt Details widgets."""
import ast
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QFormLayout,
    QGroupBox, QComboBox, QLabel, QCheckBox, QSlider, QSpinBox)
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.queue_visual_settings import capture_queue_visual_settings, apply_queue_visual_settings
from chi_rho_studio.scene_styles import normalize_scene_style, normalize_presentation_appearance
from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
CAPS = dict(animation=True, static_mode=True, reduced_motion=True, intensity=True,
    motion_modes=["scroll"], directions=["up_to_down"], angle=True, angle_max=35,
    slant=True, speed=True)


class Translator:
    def tr(self, key, default, **values):
        return default.format(**values)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.package = self.path / "package"
        self.package.mkdir()
        self.manifest = dict(format_version=1, package_type="background", id="tests.rain",
            name="Test Rain", version="1.0.0", worker_script="worker.js",
            capabilities=CAPS, visual_defaults=dict(motion_slant="left", motion_angle=15))
        (self.package / "worker.js").write_text('onmessage = () => {};')
        (self.package / "manifest.json").write_text(json.dumps(self.manifest))
        self.manager = TemplateManager(self.path / "library")
        self.install()

    def install(self, replace=False):
        archive = self.path / "test.chirho-background"
        with zipfile.ZipFile(archive, "w") as package:
            for source in self.package.iterdir():
                package.write(source, source.name)
        return self.manager.install(archive, "background", replace=replace)

    def test_install_reload_and_portable_override_preserve_slant(self):
        self.manager.update_component_visual_defaults("background", "tests.rain",
            dict(motion_slant="right", motion_angle=99, motion_speed=17))
        manager = TemplateManager(self.path / "library")
        component = manager.get_background("tests.rain")
        self.assertTrue(component["capabilities"]["slant"])
        self.assertEqual(component["capabilities"]["angle_max"], 35)
        defaults = component["visual_defaults"]
        self.assertEqual((defaults["motion_slant"], defaults["motion_angle"]), ("right", 35))
        item = {"scene_background_id": "tests.rain"}
        capture_queue_visual_settings(manager, item)
        portable = json.loads(json.dumps(item))
        manager.update_component_visual_defaults("background", "tests.rain", {"motion_slant": "left"})
        style = apply_queue_visual_settings(manager, portable, normalize_scene_style("bible", {"background_id": "tests.rain"}))
        self.assertEqual(style["background_motion_slant"], "right")
        self.assertEqual(style["background_motion_angle"], 35)
        self.assertEqual(manager.get_background("tests.rain")["visual_defaults"]["motion_slant"], "left")

    def test_invalid_slant_and_zero_angle_are_normalized(self):
        component = self.manager.get_background("tests.rain")
        values = self.manager._normalize_background_visual_defaults(component,
            {"motion_slant": "url(untrusted)", "motion_angle": 0})
        self.assertEqual((values["motion_slant"], values["motion_angle"]), ("left", 0))
        for invalid, expected in [("bad", 45), (None, 45), (-10, 0), (500, 45), (35, 35)]:
            manifest = copy.deepcopy(self.manifest)
            manifest["capabilities"]["angle_max"] = invalid
            (self.package / "manifest.json").write_text(json.dumps(manifest))
            self.install(replace=True)
            self.assertEqual(self.manager.get_background("tests.rain")["capabilities"]["angle_max"], expected)

    def test_live_and_fixed_presentation_keep_independent_slants(self):
        state = OutputState()
        state.set_scene_style(normalize_scene_style("bible", {"background_motion_slant": "right"}),
            {"id": "tests.rain"}, {"id": "simple_frame"})
        state.set_presentation_appearance(normalize_presentation_appearance(
            {"background_mode": "fixed", "background_motion_slant": "left"}),
            {"id": "tests.rain"}, {"id": "simple_frame"})
        snapshot = state.snapshot()
        self.assertEqual(snapshot["background_motion_slant"], "right")
        self.assertEqual(snapshot["presentation_background_motion_slant"], "left")


class DetailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        original = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "ScenePackageDetailsDialog")
        names = {"_build_visual_defaults", "_refresh_visual_default_directions",
            "_refresh_visual_default_controls", "_connect_visual_default_preview_controls",
            "_add_visual_default_row", "_select_visual_default_data", "values"}
        node = ast.ClassDef(name="Controls", bases=[ast.Name(id="QWidget", ctx=ast.Load())],
            keywords=[], body=[n for n in original.body if isinstance(n, ast.FunctionDef) and n.name in names], decorator_list=[])
        namespace = dict(globals(), ColorPickerField=type("UnusedColorPicker", (), {}))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), "<production Details>", "exec"), namespace)
        cls.Controls = namespace["Controls"]

    def make_panel(self, directions):
        panel = self.Controls()
        self.addCleanup(panel.close)
        panel.translator = Translator()
        panel.component = dict(package_type="background", capabilities=dict(CAPS, directions=directions),
            visual_defaults=dict(motion_direction="up_to_down", motion_angle=15, motion_slant="left"))
        panel.visual_default_widgets = {}
        panel.visual_default_labels = {}
        panel.metadata_editable = False
        for key in ("title_entry", "author_entry", "description_entry", "keywords_entry", "enabled_check"):
            setattr(panel, key, None)
        panel.updates = []
        panel._schedule_live_preview_update = lambda *args: panel.updates.append(True)
        panel._build_visual_defaults(QVBoxLayout(panel))
        return panel

    def test_singleton_hidden_angle_limited_and_draft_updates(self):
        panel = self.make_panel(["up_to_down"])
        widgets = panel.visual_default_widgets
        for key in ("motion_mode", "motion_direction"):
            self.assertTrue(widgets[key].isHidden())
            self.assertTrue(panel.visual_default_labels[key].isHidden())
        widgets["motion_slant"].setCurrentIndex(1)
        widgets["motion_angle"].setValue(99)
        values = panel.values()["visual_defaults"]
        self.assertEqual((values["motion_slant"], values["motion_angle"], values["motion_direction"]),
            ("right", 35, "up_to_down"))
        self.assertGreaterEqual(len(panel.updates), 2)
        self.assertEqual(panel.component["visual_defaults"]["motion_slant"], "left")
        widgets["animate"].setChecked(False)
        self.assertFalse(widgets["motion_slant"].isEnabled())
        self.assertFalse(widgets["motion_angle"].isEnabled())
        self.assertTrue(widgets["intensity"].isEnabled())

    def test_multiple_directions_remain_available(self):
        panel = self.make_panel(["up_to_down", "down_to_up"])
        self.assertFalse(panel.visual_default_widgets["motion_direction"].isHidden())
        self.assertEqual(panel.visual_default_widgets["motion_direction"].count(), 2)


if __name__ == "__main__":
    unittest.main()
