import ast
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QMainWindow
from chi_rho_studio.window_state_probe import install_window_state_probe, report_window_state
from chi_rho_studio.main_window_size import MainWindowSize
from chi_rho_studio.main_window_screen import configure_main_window_minimum, main_window_screen_area

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
MAIN = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')


def method(name):
    node = next(n for n in MAIN.body if isinstance(n, ast.FunctionDef) and n.name == name)
    scope = dict(report_window_state=report_window_state, install_window_state_probe=install_window_state_probe,
                 MainWindowSize=MainWindowSize,
                 configure_main_window_minimum=configure_main_window_minimum,
                 main_window_screen_area=main_window_screen_area)
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<production window method>', 'exec'), scope)
    return scope[name]


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def window(self):
        window = QMainWindow()
        window._saved_main_window_width = 1400
        window._saved_main_window_height = 800
        window._saved_main_window_maximized = True
        window._startup_screen_available_geometry = lambda: QRect(0, 0, 1920, 1040)
        self.addCleanup(window.close)
        return window

    def records(self, output):
        return [json.loads(line.split('] ', 1)[1]) for line in output.getvalue().splitlines()
                if line.startswith('[CRS window state] ')]

    def test_disabled_installs_no_filter_and_emits_nothing(self):
        window = self.window()
        with patch.dict(os.environ, {'CRS_PROFILE_WINDOW_STATE': '0'}), \
                patch('sys.stderr', new_callable=io.StringIO) as output:
            install_window_state_probe(window)
            report_window_state(window, 'ignored')
        self.assertFalse(hasattr(window, '_crs_window_state_probe'))
        self.assertEqual(output.getvalue(), '')

    def test_enabled_records_real_restore_events_and_normal_size_without_changing_snapshot(self):
        window = self.window()
        with patch.dict(os.environ, {'CRS_PROFILE_WINDOW_STATE': '1'}), \
                patch('sys.stderr', new_callable=io.StringIO) as output:
            method('show_restored')(window)
            self.app.processEvents()
            snapshot = method('_main_window_state_snapshot')(window)
            self.assertTrue(window.isMaximized())
            self.assertEqual(snapshot, (1400, 800, True))
            probe = window._crs_window_state_probe
            install_window_state_probe(window)
            self.assertIs(window._crs_window_state_probe, probe)
            records = self.records(output)
            self.assertEqual(records[0]['stage'], 'restore_begin')
            self.assertTrue(any(r['stage'].startswith('event:') for r in records))
            self.assertEqual(records[-1]['snapshot'], [1400, 800, True])
            self.assertEqual(records[-1]['normal_size'], [1400, 800])
            for record in records:
                self.assertLessEqual(set(record), {'stage', 'visible', 'maximized', 'minimized',
                                                  'fullscreen', 'size', 'normal_size', 'saved', 'snapshot'})

    def test_closed_diagnostic_stream_does_not_break_window_operation(self):
        window = self.window()
        stream = io.StringIO()
        stream.close()
        with patch.dict(os.environ, {'CRS_PROFILE_WINDOW_STATE': '1'}), patch('sys.stderr', stream):
            report_window_state(window, 'closed_stream')


if __name__ == '__main__':
    unittest.main()
