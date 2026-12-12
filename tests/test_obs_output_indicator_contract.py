"""Exercise output status updates independently of the full application."""
from __future__ import annotations

import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui
from PySide6.QtWidgets import QApplication
from test_obs_status_tooltip_language_contract import production_functions, Widget
from chi_rho_studio.i18n import TranslationManager

ROOT = Path(__file__).resolve().parents[1]


class Indicator(Widget):
    def setPixmap(self, value):
        self.pixmap = value

    def setAccessibleName(self, value):
        self.accessible_name = value


class OutputIndicatorTests(unittest.TestCase):
    def test_states_in_both_languages_and_error_detail(self):
        functions = production_functions()
        method = functions["_set_obs_connection_state"]
        method.__globals__["_operator_icon"] = lambda kind, color: SimpleNamespace(
            pixmap=lambda width, height: (kind, color, width, height))
        for locale in ("en-US", "ru-RU"):
            host = SimpleNamespace(
                i18n=TranslationManager(ROOT / "locales", locale),
                obs_output_status_icon=Indicator(),
                obs_header_status_label=Widget(), obs_header_button=Widget(),
                _refresh_obs_mapping_warning=lambda: None)
            for state, kind, color in (
                ("connected", "connect", "#62d45f"),
                ("disconnected", "disconnect", "#e3b64b"),
                ("connecting", "disconnect", "#e3b64b"),
                ("disabled", "disconnect", "#747b82"),
                ("error", "disconnect", "#e15759"),
            ):
                with self.subTest(locale=locale, state=state):
                    detail = "Diagnostic at 127.0.0.1:4455" if state == "error" else ""
                    method(host, state, detail)
                    self.assertEqual(host.obs_output_status_icon.pixmap,
                                     (kind, color, 30, 30))
                    tooltip = host.obs_output_status_icon.tooltip
                    self.assertTrue(tooltip.startswith(host.i18n.tr(
                        "obs.output_" + state + "_tooltip")))
                    self.assertEqual(host.obs_output_status_icon.accessible_name,
                                     tooltip.split("\n")[0])
                    if detail:
                        self.assertIn(detail, tooltip)
                    self.assertTrue(host.obs_header_status_label.text)

    def test_link_icons_have_distinct_shapes(self):
        app = QApplication.instance() or QApplication([])
        source = ast.parse((ROOT / "chi_rho_studio/operator_controls.py").read_text())
        icon = next(n for n in source.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_operator_icon")
        namespace = {name: getattr(module, name)
                     for module in (QtCore, QtGui) for name in dir(module)
                     if name.startswith("Q")}
        namespace.update(ICON_SIZE=24, DEFAULT_OBS_SCENE_ICON_COLOR="#ffffff")
        exec(compile(ast.Module(body=[icon], type_ignores=[]), "<icons>", "exec"), namespace)
        make_icon = namespace["_operator_icon"]
        connected = make_icon("connect", "#ffffff").pixmap(30, 30).toImage()
        disconnected = make_icon("disconnect", "#ffffff").pixmap(30, 30).toImage()
        self.assertFalse(connected.isNull())
        self.assertFalse(disconnected.isNull())
        self.assertNotEqual(connected, disconnected)
        self.assertTrue(any(disconnected.pixelColor(x, y).alpha()
                            for x in range(disconnected.width())
                            for y in range(disconnected.height())))


if __name__ == "__main__":
    unittest.main()
