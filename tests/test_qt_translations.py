"""Qt standard labels follow the application language, independently of OS."""
import ast
import gc
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QCoreApplication, QLocale
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox
from chi_rho_studio.qt_translations import install_qt_translations


class QtTranslationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.old_locale = QLocale()
        QLocale.setDefault(QLocale('en_US'))

    def tearDown(self):
        install_qt_translations(self.app, 'en-US')
        QLocale.setDefault(self.old_locale)

    def labels(self):
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Yes |
                              QDialogButtonBox.StandardButton.No |
                              QDialogButtonBox.StandardButton.Cancel)
        labels = [box.button(button).text().replace('&', '') for button in (
            QDialogButtonBox.StandardButton.Yes, QDialogButtonBox.StandardButton.No,
            QDialogButtonBox.StandardButton.Cancel)]
        box.deleteLater()
        return labels

    def test_supported_locales_and_region_fallback(self):
        for locale, labels in [
            ('ru-RU', ['Да', 'Нет', 'Отмена']),
            ('es-ES', ['Sí', 'No', 'Cancelar']),
            ('nl-NL', ['Ja', 'Nee', 'Annuleren']),
            ('he-IL', ['כן', 'לא', 'ביטול']),
        ]:
            with self.subTest(locale=locale):
                self.assertTrue(install_qt_translations(self.app, locale),
                                'Matching Qt qtbase catalog must be shipped.')
                self.assertEqual(self.labels(), labels)
                self.assertEqual(QLocale().name(), 'en_US')

    def test_actual_message_box_and_lifetime(self):
        self.assertTrue(install_qt_translations(self.app, 'ru-RU'))
        gc.collect()
        box = QMessageBox()
        box.setText('Проверка')
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        self.assertEqual(box.button(QMessageBox.StandardButton.Yes).text().replace('&', ''), 'Да')
        self.assertEqual(box.button(QMessageBox.StandardButton.No).text().replace('&', ''), 'Нет')
        self.assertEqual(box.defaultButton(), box.button(QMessageBox.StandardButton.No))
        self.assertEqual(box.text(), 'Проверка')
        box.deleteLater()

    def test_return_to_english_removes_previous_translation(self):
        install_qt_translations(self.app, 'ru-RU')
        install_qt_translations(self.app, 'en-US')
        self.assertEqual(self.labels(), ['Yes', 'No', 'Cancel'])

    def test_missing_catalog_does_not_leave_previous_language(self):
        install_qt_translations(self.app, 'ru-RU')
        with TemporaryDirectory() as directory:
            self.assertFalse(install_qt_translations(self.app, 'es-ES', translations_path=directory))
        self.assertEqual(self.labels(), ['Yes', 'No', 'Cancel'])
        self.assertIsNone(self.app._crs_qt_translator)

    def test_unknown_locale_and_no_application(self):
        self.assertFalse(install_qt_translations(None, 'ru-RU'))
        self.assertFalse(install_qt_translations(self.app, 'zz-ZZ'))
        self.assertEqual(self.labels(), ['Yes', 'No', 'Cancel'])

    def test_catalogs_loaded_at_startup_not_during_settings_autosave(self):
        root = Path(__file__).resolve().parents[1]
        tree = ast.parse((root / 'chi_rho_studio/main_window.py').read_text())
        main = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
        init = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == '__init__')
        calls = [n for n in ast.walk(init) if isinstance(n, ast.Call)]
        qt = next(n for n in calls if isinstance(n.func, ast.Name) and n.func.id == 'install_qt_translations')
        direction = next(n for n in calls if isinstance(n.func, ast.Name) and n.func.id == 'apply_interface_direction')
        self.assertLess(qt.lineno, direction.lineno)
        setter = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == '_set_settings')
        self.assertNotIn('install_qt_translations', ast.unparse(setter))


if __name__ == '__main__':
    unittest.main()
