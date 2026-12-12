"""Exercise title-page defaults and captured queue choices without starting CEF."""
from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from chi_rho_studio.scene_styles import normalize_scene_style, normalize_scene_styles

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text(encoding="utf-8"))


def method(name):
    node = next(node for node in ast.walk(TREE) if isinstance(node, ast.FunctionDef) and node.name == name)
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"QListWidgetItem": object, "Qt": SimpleNamespace(
        UserRole=1, CheckState=SimpleNamespace(Checked=2))}
    exec(compile(ast.fix_missing_locations(module), "main_window.py", "exec"), namespace)
    return namespace[name]


class Combo:
    def __init__(self, value):
        self.value = value

    def currentData(self):
        return self.value


class Section:
    def data(self, role):
        return {"label": "Verse 1", "text": "Sample lyrics", "section_type": "verse"}

    def checkState(self):
        return 2


class Harness:
    _resolved_hymn_title_page_mode = method("_resolved_hymn_title_page_mode")
    _selected_hymn_queue_item = method("_selected_hymn_queue_item")

    def __init__(self, default="none", override="__default__"):
        self.scene_styles = normalize_scene_styles({"hymn": {"hymn_title_page_mode": default}})
        self.hymn_title_page_combo = Combo(override)
        self.hymn_arrangement = SimpleNamespace(count=lambda: 1, item=lambda row: Section())
        self.i18n = SimpleNamespace(tr=lambda key, fallback, **kw: fallback.format(**kw))

    def _selected_hymn_key(self):
        return ("host", 1)

    def _hymn_record_for_key(self, key):
        return {"id": 1, "title": "Sample hymn", "number": "42", "hymnal": "Sample hymnal"}


class TitlePageDefaultContract(unittest.TestCase):
    def test_legacy_and_invalid_defaults_are_none(self):
        for value in (None, {}, {"hymn_title_page_mode": "__default__"}, {"hymn_title_page_mode": []}):
            self.assertEqual(normalize_scene_style("hymn", value)["hymn_title_page_mode"], "none")

    def test_default_survives_settings_round_trip(self):
        for mode in ("none", "title", "number", "title_and_number"):
            saved = json.loads(json.dumps(normalize_scene_styles({"hymn": {"hymn_title_page_mode": mode}})))
            self.assertEqual(normalize_scene_styles(saved)["hymn"]["hymn_title_page_mode"], mode)

    def test_use_default_captures_each_mode_and_title_page(self):
        for mode in ("none", "title", "number", "title_and_number"):
            item = Harness(mode)._selected_hymn_queue_item()
            self.assertEqual(item["hymn_title_page_mode"], mode)
            self.assertEqual(len(item["verses"]), 1 if mode == "none" else 2)
            self.assertEqual(bool(item["verses"][0].get("hymn_title_page")), mode != "none")

    def test_explicit_overrides_win_including_none(self):
        for mode in ("none", "title", "number", "title_and_number"):
            self.assertEqual(Harness("title_and_number", mode)._selected_hymn_queue_item()["hymn_title_page_mode"], mode)

    def test_existing_occurrence_is_independent_of_changed_default(self):
        app = Harness("title")
        captured = app._selected_hymn_queue_item()
        before = json.dumps(captured, sort_keys=True)
        app.scene_styles["hymn"]["hymn_title_page_mode"] = "number"
        self.assertEqual(app._selected_hymn_queue_item()["hymn_title_page_mode"], "number")
        self.assertEqual(json.dumps(captured, sort_keys=True), before)
        # Queue selection restores its resolved choice as a concrete override.
        app.hymn_title_page_combo.value = captured["hymn_title_page_mode"]
        self.assertEqual(app._selected_hymn_queue_item()["hymn_title_page_mode"], "title")
        app.hymn_title_page_combo.value = "__default__"
        self.assertEqual(app._selected_hymn_queue_item()["hymn_title_page_mode"], "number")


if __name__ == "__main__":
    unittest.main()
