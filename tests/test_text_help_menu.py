"""English/Russian Text menu hints and focused info help with real Qt widgets."""
import os
from pathlib import Path
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGroupBox, QMainWindow, QWidget

from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow, _InfoToolButton
from chi_rho_studio.qt_translations import install_qt_translations
from chi_rho_studio.text_format_editor import TextFormatEditor
from chi_rho_studio.text_tab import TextTabMixin

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])


class TextHelpHost(QWidget, TextTabMixin):
    def _front_scene_image_group(self, kind):
        return QGroupBox()


class TextHelpMenuTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(install_qt_translations, APP, 'en-US')

    def test_menu_hints_are_localized_and_do_not_install_marker_shortcuts(self):
        for locale in ('en-US','ru-RU'):
            self.assertTrue(install_qt_translations(APP,locale))
            translator = TranslationManager(ROOT/'locales',locale)
            editor = TextFormatEditor(translate=translator.tr)
            self.addCleanup(editor.close)
            editor.setPlainText('Some text')
            editor.selectAll()
            menu = editor.createStandardContextMenu()
            self.addCleanup(menu.close)
            actions = {action.data():action for action in menu.actions() if isinstance(action.data(),str)}
            expected = {'heading1':'#','heading2':'##','heading3':'###','bullets':'- / *',
                        'numbers':'1.','indent':'Tab','outdent':'Tab','bold':'Ctrl+B',
                        'italic':'Ctrl+I','rule':'---'}
            for key, marker in expected.items():
                text = actions[key].text()
                self.assertIn('\t',text)
                self.assertIn(marker,text)
                self.assertTrue(actions[key].shortcut().isEmpty())
                self.assertTrue(actions[key].isEnabled())
            self.assertIn('then' if locale=='en-US' else 'затем', actions['heading1'].text())
            self.assertIn('Space' if locale=='en-US' else 'Пробел', actions['heading1'].text())
            for key in ('normal','clear'):
                self.assertNotIn('\t',actions[key].text())

    def test_menu_actions_selection_rules_and_typing_routes_remain_active(self):
        editor = TextFormatEditor()
        self.addCleanup(editor.close)
        editor.setPlainText('Text')
        menu = editor.createStandardContextMenu()
        actions = {a.data():a for a in menu.actions() if isinstance(a.data(),str)}
        self.assertFalse(actions['bold'].isEnabled())
        self.assertTrue(actions['rule'].isEnabled())
        menu.close()
        editor.selectAll()
        menu = editor.createStandardContextMenu()
        actions = {a.data():a for a in menu.actions() if isinstance(a.data(),str)}
        actions['heading1'].trigger()
        self.assertEqual(editor.toPlainText(), '# Text')
        menu.close()
        editor.clear()
        QTest.keyClicks(editor, '## Heading')
        self.assertEqual(editor.toPlainText(), '## Heading')
        editor.clear()
        QTest.keyClicks(editor, '---')
        QTest.keyClick(editor, Qt.Key.Key_Return)
        self.assertTrue(editor.toPlainText().startswith('---'))

    def test_text_and_reveal_have_distinct_info_buttons_without_editor_hover(self):
        for locale in ('en-US','ru-RU'):
            self.assertTrue(install_qt_translations(APP,locale))
            owner = MainWindow.__new__(MainWindow)
            QMainWindow.__init__(owner)
            # This fixture omits application startup/shutdown and CEF workers.
            owner.closeEvent = lambda event: event.accept()
            owner._front_scene_image_group = lambda kind: QGroupBox()
            owner.i18n = TranslationManager(ROOT/'locales',locale)
            self.addCleanup(owner.close)
            page = owner._text_tab()
            self.addCleanup(page.close)
            self.assertEqual(owner.text_body_edit.toolTip(), '')
            buttons = page.findChildren(_InfoToolButton)
            formatting = [b for b in buttons if b.accessibleDescription()==owner.i18n.tr('text.help','')]
            reveal = [b for b in buttons if b.accessibleDescription()==owner.i18n.tr('text.reveal_help','')]
            self.assertEqual(len(formatting),1)
            self.assertEqual(len(reveal),1)
            self.assertNotEqual(formatting[0].accessibleDescription(),reveal[0].accessibleDescription())
            self.assertIn('***',formatting[0].accessibleDescription())
            if locale=='ru-RU':
                self.assertIn('Выделите текст',formatting[0].accessibleDescription())
                self.assertIn('По команде',reveal[0].accessibleDescription())
            owner.text_reveal_combo.setCurrentIndex(owner.text_reveal_combo.findData('automatic'))
            self.assertTrue(owner.text_interval_spin.isEnabled())


if __name__=='__main__':
    unittest.main()
