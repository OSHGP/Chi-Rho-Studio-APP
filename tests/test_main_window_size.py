"""Replay the observed Resize-before-maximize order with a real Qt window."""
import ast
import json
import os
from pathlib import Path
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QMainWindow
from chi_rho_studio.main_window_size import MainWindowSize
from chi_rho_studio.main_window_screen import configure_main_window_minimum, main_window_screen_area

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
MAIN = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')


def production_method(name):
    node = next(n for n in MAIN.body if isinstance(n, ast.FunctionDef) and n.name == name)
    namespace = dict(MainWindowSize=MainWindowSize,
                     configure_main_window_minimum=configure_main_window_minimum,
                     main_window_screen_area=main_window_screen_area, report_window_state=lambda *a, **kw: None,
                     install_window_state_probe=lambda *a: None)
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<production window method>', 'exec'), namespace)
    return namespace[name]


class WindowSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def window(self, size=(1400, 800), maximized=False):
        window = QMainWindow()
        window.setMinimumSize(1240, 760)
        window._saved_main_window_width, window._saved_main_window_height = size
        window._saved_main_window_maximized = maximized
        window._startup_screen_available_geometry = lambda: QRect(0, 0, 1920, 1040)
        self.addCleanup(window.close)
        production_method('show_restored')(window)
        self.app.processEvents()
        return window

    def snapshot(self, window):
        return production_method('_main_window_state_snapshot')(window)

    def test_resize_before_maximized_state_does_not_replace_normal_size(self):
        window = self.window()
        window.resize(1252, 760)
        self.app.processEvents()
        self.assertEqual(self.snapshot(window), (1252, 760, False))
        # Observed Wayland order: maximized dimensions arrive while the Qt flag
        # is still normal, followed by WindowStateChange before the next turn.
        window.resize(1920, 1008)
        self.assertFalse(window.isMaximized())
        window.showMaximized()
        self.app.processEvents()
        self.assertEqual(self.snapshot(window), (1252, 760, True))
        window.showNormal()
        self.app.processEvents()
        self.assertEqual((window.width(), window.height()), (1252, 760))
        self.assertEqual(self.snapshot(window), (1252, 760, False))

    def test_saved_snapshot_reopens_maximized_then_restores_smaller_size(self):
        first = self.window(size=(1510, 820))
        first.showMaximized()
        self.app.processEvents()
        saved = json.loads(json.dumps(self.snapshot(first)))
        first.close()
        second = self.window(size=saved[:2], maximized=saved[2])
        self.assertTrue(second.isMaximized())
        self.assertEqual(self.snapshot(second), (1510, 820, True))
        second.showNormal()
        self.app.processEvents()
        self.assertEqual((second.width(), second.height()), (1510, 820))

    def test_ordinary_resizing_updates_next_restore_and_normal_restart(self):
        window = self.window()
        window.resize(1550, 860)
        self.app.processEvents()
        self.assertEqual(self.snapshot(window), (1550, 860, False))
        window.showMaximized()
        self.app.processEvents()
        window.showNormal()
        self.app.processEvents()
        self.assertEqual((window.width(), window.height()), (1550, 860))
        window.resize(1320, 790)
        self.app.processEvents()
        self.assertEqual(self.snapshot(window), (1320, 790, False))
        reopened = self.window(size=(1320, 790))
        self.assertFalse(reopened.isMaximized())
        self.assertEqual((reopened.width(), reopened.height()), (1320, 790))

    def test_minimizing_and_hiding_preserve_last_size_and_maximized_intent(self):
        window = self.window(size=(1450, 810))
        window.showMaximized()
        self.app.processEvents()
        window.showMinimized()
        self.app.processEvents()
        self.assertEqual(self.snapshot(window), (1450, 810, True))
        window.hide()
        self.assertEqual(self.snapshot(window), (1450, 810, True))

    def test_hidden_startup_snapshot_retains_loaded_values(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        window._saved_main_window_width = 1490
        window._saved_main_window_height = 810
        window._saved_main_window_maximized = True
        window.resize(1490, 810)
        self.assertEqual(self.snapshot(window), (1490, 810, True))
        window._main_window_size = MainWindowSize(window, 1490, 810, True)
        self.assertEqual(self.snapshot(window), (1490, 810, True))

    def test_startup_fits_saved_size_to_current_screen(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        window.setMinimumSize(1240, 760)
        window._saved_main_window_width = 1800
        window._saved_main_window_height = 1000
        window._saved_main_window_maximized = True
        window._startup_screen_available_geometry = lambda: QRect(1920, 0, 1366, 900)
        production_method('show_restored')(window)
        self.app.processEvents()
        self.assertEqual(self.snapshot(window), (1350, 860, True))
        window.showNormal()
        self.app.processEvents()
        self.assertEqual((window.width(), window.height()), (1350, 860))


if __name__ == '__main__':
    unittest.main()
