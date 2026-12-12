import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import ast
import json
import __future__
import sys
import unittest
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtCore import *

source = ast.parse((Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py').read_text())
production = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == 'AppearancePreviewPanel')
def _configure_long_settings_combo(*args): pass
exec(compile(ast.Module(body=[production], type_ignores=[]), 'Production Appearance panel', 'exec', flags=__future__.annotations.compiler_flag))
app = QApplication.instance() or QApplication([])

class Translator:
    def tr(self, key, fallback): return fallback

class Server:
    url = ''
    def __init__(self): self.feedback = {}; self.states = []
    def set_settings_preview_state(self, token, state): self.states.append(state)
    def settings_preview_card_size_feedback(self, token): return self.feedback
    def close_settings_preview_channel(self, token): self.feedback = {}

class SettingsSizeWarning(unittest.TestCase):
    def test_renderer_warning_is_wrapped_qt_text_outside_preview(self):
        server = Server()
        panel = AppearancePreviewPanel(server, object(), Translator())
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.shutdown)
        panel._preview_token = 'isolated'
        panel.example_combo.addItem('Hymn', 'hymn')
        message = 'The longest installed content needs more than 100% height at the chosen text size. Increase Width or reduce Text size.'
        state = {'card_size': 'auto_height', 'settings_preview_size_warning': message}
        panel._state_provider = lambda _: state
        panel._push_preview_state()
        revision = server.states[-1]['revision']
        server.feedback = {'revision': revision, 'overflow': True}
        panel._refresh_size_warning()
        self.assertFalse(panel.size_warning_label.isHidden())
        self.assertTrue(panel.size_warning_label.wordWrap())
        self.assertEqual(panel.size_warning_label.text(), message)
        self.assertFalse(panel.preview_frame.isAncestorOf(panel.size_warning_label))
        panel._push_preview_state()
        panel._refresh_size_warning()
        self.assertFalse(panel.size_warning_label.isHidden())  # same geometry does not flicker while waiting
        state['card_width'] = 40
        panel._push_preview_state()
        # Old browser responses cannot restore warnings for changed geometry.
        panel._refresh_size_warning()
        self.assertTrue(panel.size_warning_label.isHidden())
        server.feedback = {'revision': server.states[-1]['revision'], 'overflow': False}
        panel._refresh_size_warning()
        self.assertTrue(panel.size_warning_label.isHidden())
        state['card_size'] = 'large'
        panel._push_preview_state()
        self.assertFalse(panel._size_warning_timer.isActive())
        panel.shutdown()
        self.assertTrue(panel.size_warning_label.isHidden())

    def test_calculating_notice_survives_browser_feedback_until_scan_finishes(self):
        server = Server()
        panel = AppearancePreviewPanel(server, object(), Translator())
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.shutdown)
        panel._preview_token = 'isolated'
        state = {'card_size': 'auto_height', 'settings_preview_size_warning': 'overflow',
                 'settings_preview_size_calculating': 'Calculating card height…'}
        panel._state_provider = lambda _: state
        panel._push_preview_state()
        server.feedback = {'revision': server.states[-1]['revision'], 'overflow': False}
        panel._refresh_size_warning()
        self.assertEqual(panel.size_warning_label.text(), 'Calculating card height…')
        self.assertFalse(panel.size_warning_label.isHidden())
        state['settings_preview_size_calculating'] = ''
        panel._push_preview_state()
        server.feedback = {'revision': server.states[-1]['revision'], 'overflow': False}
        panel._refresh_size_warning()
        self.assertTrue(panel.size_warning_label.isHidden())

    def test_calculated_height_delivered_once_only_for_current_preview_revision(self):
        server = Server()
        panel = AppearancePreviewPanel(server, object(), Translator())
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.shutdown)
        panel._preview_token = 'isolated'
        delivered = []
        panel._height_result_callback = lambda *args: delivered.append(args)
        state = {'content_type': 'bible', 'card_size': 'auto_height',
                 'settings_preview_size_warning': 'overflow',
                 'settings_preview_size_calculating': 'Calculating…',
                 'card_auto_height_request_key': 'latest inputs'}
        panel._state_provider = lambda _: state
        panel._push_preview_state()
        revision = server.states[-1]['revision']
        server.feedback = {'revision': revision - 1, 'overflow': False, 'height': 40}
        panel._refresh_size_warning()
        self.assertEqual(delivered, [])
        server.feedback = {'revision': revision, 'overflow': False, 'height': 56}
        panel._refresh_size_warning(); panel._refresh_size_warning()
        self.assertEqual(delivered, [('bible', 'latest inputs', 56, False)])

    def test_width_feedback_ignores_other_axis_and_delivers_current_width_once(self):
        server = Server()
        panel = AppearancePreviewPanel(server, object(), Translator())
        self.addCleanup(panel.deleteLater); self.addCleanup(panel.shutdown)
        panel._preview_token = 'isolated'
        delivered = []
        panel._height_result_callback = lambda *args: delivered.append(args)
        state = {'content_type': 'hymn', 'card_size': 'auto_width',
                 'settings_preview_size_warning': 'width overflow',
                 'settings_preview_size_calculating': 'Calculating width',
                 'card_auto_height_request_key': 'width inputs'}
        panel._state_provider = lambda _: state
        panel._push_preview_state()
        revision = server.states[-1]['revision']
        server.feedback = {'revision': revision, 'overflow': False, 'height': 56}
        panel._refresh_size_warning(); self.assertEqual(delivered, [])
        server.feedback = {'revision': revision - 1, 'overflow': False, 'width': 64}
        panel._refresh_size_warning(); self.assertEqual(delivered, [])
        server.feedback = {'revision': revision, 'overflow': False, 'width': 64}
        panel._refresh_size_warning(); panel._refresh_size_warning()
        self.assertEqual(delivered, [('hymn', 'width inputs', 64, False)])

    def test_compact_visual_preview_does_not_add_a_settings_notice(self):
        panel = AppearancePreviewPanel(Server(), object(), Translator(), compact=True)
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.shutdown)
        panel._preview_token = 'isolated'
        panel._state_provider = lambda _: {'card_size': 'auto_height', 'settings_preview_size_warning': 'warning'}
        panel._push_preview_state()
        self.assertFalse(panel._size_warning_timer.isActive())
        self.assertTrue(panel.size_warning_label.isHidden())

if __name__ == '__main__':
    unittest.main()
