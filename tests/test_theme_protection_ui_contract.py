from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QWidget, QComboBox, QLineEdit, QPushButton, QLabel,
    QGroupBox, QVBoxLayout, QHBoxLayout, QFormLayout, QColorDialog,
    QInputDialog, QMessageBox, QFileDialog,
)
from chi_rho_studio.builtin_content_i18n import localized_theme_name
from chi_rho_studio.theme_data import DEFAULT_THEMES, merged_theme_library, normalize_theme
from chi_rho_studio.scene_styles import DEFAULT_THEME_ASSIGNMENTS

# Execute the production editor methods with real Qt widgets without starting
# CRS's output engines, workspace, or OBS connection.
source = Path(__file__).resolve().parents[1] / 'chi_rho_studio' / 'main_window.py'
tree = ast.parse(source.read_text(encoding='utf-8'))
settings = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                and any(isinstance(child, ast.FunctionDef) and child.name == '_theme_editor_page' for child in node.body))
methods = {'_theme_editor_page', '_theme_selected', '_theme_from_editor', '_update_theme',
           '_save_theme_as_new', '_delete_theme', '_import_theme', '_export_theme',
           '_theme_display_name', '_refresh_theme_combo',
           '_select_appearance_theme_combo', '_populate_appearance_theme_combo'}
classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name in {'ColorPickerField', 'ColorField'}]
namespace = dict(globals())
exec(compile(ast.Module(body=classes, type_ignores=[]), str(source), 'exec'), namespace)
for node in settings.body:
    if isinstance(node, ast.FunctionDef) and node.name in methods:
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)


class Harness(QWidget):
    def __init__(self):
        super().__init__()
        self.translator = SimpleNamespace(tr=lambda key, fallback, **kwargs: fallback.format(**kwargs))
        self._theme_profiles = merged_theme_library(None)
        self._theme_assignments = dict(DEFAULT_THEME_ASSIGNMENTS)
        self._active_theme = 'sanctuary'
        self.theme_combo = QComboBox()
        self._appearance_current_page = 'church_theme'
        self.feedback = []
        self.workspace = SimpleNamespace(paths=SimpleNamespace(themes=Path('.')))
        self.page = self._theme_editor_page()

    def _select_data(self, combo, value):
        combo.setCurrentIndex(combo.findData(value))

    def _select_appearance_theme_combo(self, value):
        self._select_data(self.theme_combo, value)

    def _refresh_scene_style_preview_themes(self):
        pass

    def _appearance_preview_changed(self):
        pass

    def _show_settings_action_feedback(self, message):
        self.feedback.append(message)

    def _dialog_initial_path(self, *args):
        return ''

    def _remember_dialog_selection(self, *args):
        pass


for name in methods:
    setattr(Harness, name, namespace[name])
app = QApplication.instance() or QApplication([])


class ThemeProtectionUiTests(unittest.TestCase):
    def setUp(self):
        self.host = Harness()

    def tearDown(self):
        self.host.close()
        self.host.page.close()

    def test_groups_exist_only_in_theme_editor_and_keep_real_selection(self):
        host = self.host
        def headings():
            return [host.theme_combo.itemText(i) for i in range(host.theme_combo.count())
                    if host.theme_combo.itemData(i) is None]
        self.assertEqual(headings(), ['-- CRS Themes --'])
        host._theme_profiles['a_custom'] = normalize_theme({'id': 'a_custom', 'name': 'A Custom'})
        host._theme_profiles['z_custom'] = normalize_theme({'id': 'z_custom', 'name': 'Z Custom'})
        host._refresh_theme_combo()
        self.assertEqual(headings(), ['-- CRS Themes --', '-- User Themes --'])
        for index in range(host.theme_combo.count()):
            if host.theme_combo.itemData(index) is None:
                item = host.theme_combo.model().item(index)
                self.assertFalse(item.isEnabled())
                self.assertFalse(item.isSelectable())
        ids = [host.theme_combo.itemData(i) for i in range(host.theme_combo.count())]
        user_heading = ids.index(None, 1)
        self.assertEqual(ids[user_heading + 1:], ['a_custom', 'z_custom'])
        for page in ['bible', 'hymn', 'announcement', 'presentation', 'idle', 'church_theme']:
            host._appearance_current_page = page
            host._select_appearance_theme_combo('a_custom')
            self.assertEqual(host.theme_combo.currentData(), 'a_custom')
            self.assertEqual(len(headings()), 2 if page == 'church_theme' else 0)
        host._select_appearance_theme_combo('missing')
        self.assertEqual(host.theme_combo.currentData(), 'sanctuary')
        host.theme_combo.blockSignals(True)
        host._select_appearance_theme_combo('z_custom')
        self.assertTrue(host.theme_combo.signalsBlocked())
        host.theme_combo.blockSignals(False)
        del host._theme_profiles['a_custom'], host._theme_profiles['z_custom']
        host._refresh_theme_combo()
        self.assertEqual(headings(), ['-- CRS Themes --'])

    def test_stock_is_read_only_even_when_handlers_are_called_directly(self):
        host = self.host
        original = copy.deepcopy(host._theme_profiles['sanctuary'])
        self.assertFalse(host.theme_editor_group.isEnabled())
        self.assertFalse(host.theme_name_entry.isEnabled())
        self.assertFalse(host.theme_accent_secondary.isEnabled())
        self.assertFalse(host.theme_update_button.isEnabled())
        self.assertFalse(host.theme_delete_button.isEnabled())
        host.theme_accent.set_value('#112233')
        host._update_theme(show_feedback=False)
        self.assertEqual(host._theme_profiles['sanctuary'], original)
        self.assertEqual(host._theme_from_editor('sanctuary', True), original)
        with patch.object(QMessageBox, 'information'):
            host._delete_theme()
        self.assertIn('sanctuary', host._theme_profiles)

    def test_copy_can_be_edited_saved_reloaded_and_deleted(self):
        host = self.host
        with patch.object(QInputDialog, 'getText', return_value=('Sanctuary', True)):
            host._save_theme_as_new()
        copied = host._active_theme
        self.assertEqual(copied, 'sanctuary_2')
        self.assertFalse(host._theme_profiles[copied]['built_in'])
        self.assertTrue(host.theme_editor_group.isEnabled())
        self.assertTrue(host.theme_update_button.isEnabled())
        self.assertTrue(host.theme_delete_button.isEnabled())
        host.theme_accent_secondary.set_value('#8FD5F5')
        host._update_theme()
        restored = merged_theme_library(json.loads(json.dumps(host._theme_profiles)))
        self.assertEqual(restored[copied]['accent_secondary'], '#8FD5F5')
        self.assertEqual(restored['sanctuary'], normalize_theme(DEFAULT_THEMES['sanctuary']))
        host._theme_assignments.update(bible=copied, hymn=copied, announcement=copied, presentation=copied)
        host._delete_theme()
        self.assertNotIn(copied, host._theme_profiles)
        self.assertNotIn(copied, host._theme_assignments.values())
        self.assertFalse(host.theme_editor_group.isEnabled())

    def test_import_cannot_overwrite_stock_and_export_preserves_secondary(self):
        host = self.host
        original = copy.deepcopy(host._theme_profiles['sanctuary'])
        with TemporaryDirectory() as temporary:
            imported = Path(temporary) / 'import.json'
            imported.write_text(json.dumps(dict(DEFAULT_THEMES['sanctuary'], accent_secondary='#8FD5F5')))
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(imported), '')):
                host._import_theme()
            self.assertEqual(host._theme_profiles['sanctuary'], original)
            self.assertEqual(host._active_theme, 'sanctuary_custom')
            self.assertTrue(host.theme_editor_group.isEnabled())
            exported = Path(temporary) / 'export.json'
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(exported), '')):
                host._export_theme()
            result = json.loads(exported.read_text())
            self.assertEqual(result['accent_secondary'], '#8FD5F5')
            self.assertFalse(result['built_in'])


if __name__ == '__main__':
    unittest.main()
