"""Real shortcut widgets retain Qt labels, bindings and portable storage."""
import ast
import os
from pathlib import Path
from types import MethodType, SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6 import QtWidgets
from PySide6.QtWidgets import QApplication
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.qt_translations import install_qt_translations
from chi_rho_studio.shortcut_help import KEY_HELP, MODIFIER_HELP, shortcut_key_help

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])
TREE = ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())


class ShortcutHelpTests(unittest.TestCase):
    def setUp(self):
        self.ru = TranslationManager(ROOT/'locales', 'ru-RU')
        self.assertTrue(install_qt_translations(APP, 'ru-RU'))
        self.addCleanup(install_qt_translations, APP, 'en-US')

    def test_all_help_keys_exist_in_both_catalogs(self):
        for locale in ('en-US', 'ru-RU'):
            translator = TranslationManager(ROOT/'locales', locale)
            catalog = translator._load(locale)['settings']['shortcuts']['key_help']
            for key, default in KEY_HELP.values():
                self.assertIn(key, catalog)
            for _flag, key, default in MODIFIER_HELP:
                self.assertIn(key, catalog)
            self.assertIn('function', catalog)

    def test_native_names_remain_qt_owned_and_storage_is_portable(self):
        for portable in ('PgUp', 'PgDown', 'Home', 'Ctrl+PgUp', 'Ctrl+F', 'Shift+Home'):
            with self.subTest(shortcut=portable):
                sequence = QKeySequence.fromString(portable, QKeySequence.SequenceFormat.PortableText)
                before = sequence.toString(QKeySequence.SequenceFormat.NativeText)
                help_text = shortcut_key_help(self.ru, sequence)
                self.assertRegex(help_text, '[А-Яа-я]')
                self.assertEqual(sequence.toString(QKeySequence.SequenceFormat.NativeText), before)
                self.assertEqual(sequence.toString(QKeySequence.SequenceFormat.PortableText), portable)
        self.assertEqual(shortcut_key_help(self.ru, QKeySequence()), '')

    def page(self):
        nodes = [node for node in TREE.body if isinstance(node, (ast.FunctionDef, ast.Assign)) and (
            isinstance(node, ast.FunctionDef) and node.name in {
                '_portable_shortcut_text', '_shortcut_collision_key', 'normalize_keyboard_shortcuts',
            } or
            isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {
                'KEYBOARD_SHORTCUT_DEFINITIONS', 'DEFAULT_KEYBOARD_SHORTCUTS',
            } for t in node.targets))]
        names = {'_keyboard_shortcuts_page', '_keyboard_shortcut_values', '_reset_selected_keyboard_shortcuts'}
        settings = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name=='SettingsDialog')
        nodes += [node for node in settings.body if isinstance(node, ast.FunctionDef) and node.name in names]
        namespace = {name:getattr(QtWidgets, name) for name in (
            'QWidget','QVBoxLayout','QLabel','QTableWidget','QAbstractItemView',
            'QHeaderView','QTableWidgetItem','QKeySequenceEdit','QHBoxLayout','QPushButton',
        )}
        namespace.update(Qt=Qt,QKeySequence=QKeySequence,shortcut_key_help=shortcut_key_help)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<production shortcut Settings page>','exec'), namespace)
        owner = SimpleNamespace(translator=self.ru,_keyboard_shortcuts={},
            keyboard_shortcut_editors={},keyboard_shortcut_rows={})
        owner._reset_selected_keyboard_shortcuts = MethodType(namespace['_reset_selected_keyboard_shortcuts'], owner)
        for name in ('_refresh_keyboard_shortcut_validation','_refresh_button_shortcut_badges','_refresh_keyboard_shortcut_reset_state'):
            setattr(owner, name, lambda *args: None)
        page = namespace['_keyboard_shortcuts_page'](owner)
        self.addCleanup(page.close)
        return owner, namespace, page

    def test_production_page_tooltips_follow_edit_clear_and_reset_without_changing_defaults(self):
        owner, namespace, page = self.page()
        editor = owner.keyboard_shortcut_editors['output_previous_page']
        row = next(row for row,key in owner.keyboard_shortcut_rows.items() if key=='output_previous_page')
        default = owner.keyboard_shortcuts_table.item(row, 2)
        self.assertIn('вверх', editor.toolTip())
        self.assertIn('вверх', default.toolTip())
        self.assertEqual(default.text(), QKeySequence('PgUp').toString(QKeySequence.SequenceFormat.NativeText))
        editor.setKeySequence(QKeySequence('Ctrl+Home'))
        self.assertIn('к началу', editor.toolTip())
        self.assertIn('Ctrl', editor.toolTip())
        self.assertNotIn('вверх', editor.toolTip())
        self.assertIn('вверх', default.toolTip())
        values = namespace['_keyboard_shortcut_values'](owner)
        self.assertEqual(values['output_previous_page'], 'Ctrl+Home')
        editor.clear()
        self.assertEqual(editor.toolTip(), '')
        owner.keyboard_shortcuts_table.selectRow(row)
        namespace['_reset_selected_keyboard_shortcuts'](owner)
        self.assertIn('вверх', editor.toolTip())
        self.assertEqual(editor.keySequence().toString(QKeySequence.SequenceFormat.PortableText), 'PgUp')


if __name__=='__main__':
    unittest.main()
