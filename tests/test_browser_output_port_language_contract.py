"""Exercise failed Settings port changes without starting a renderer/server."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

from chi_rho_studio.i18n import TranslationManager

ROOT = Path(__file__).resolve().parents[1]


class BindError(RuntimeError):
    def __init__(self, port, last_port, conflict=True):
        self.port, self.last_port, self.is_conflict = port, last_port, conflict
        super().__init__('Could not bind Output Server: Address already in use')


def production_methods():
    source = ROOT / 'chi_rho_studio/main_window.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in {
        '_browser_output_port_error_message', '_apply_browser_output_port'}]
    warnings = []
    namespace = {'OutputServerBindError': BindError,
                 'QMessageBox': SimpleNamespace(warning=lambda *args: warnings.append(args))}
    module = ast.Module(body=[ast.ClassDef(name='Dialog', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(source), 'exec'), namespace)
    return namespace['Dialog'], warnings


class BrowserOutputPortLanguageTests(unittest.TestCase):
    def setUp(self):
        dialog_type, self.warnings = production_methods()
        self.dialog = dialog_type()
        self.dialog.translator = TranslationManager(ROOT / 'locales', 'ru-RU')

    def test_single_port_conflict_is_russian_and_keeps_current_output(self):
        changes = []
        def prepare(port, automatic):
            raise BindError(port, port)
        server = SimpleNamespace(prepare_port_change=prepare, port=8765)
        self.dialog.parent_window = SimpleNamespace(server=server)
        self.dialog.browser_output_port_spin = SimpleNamespace(value=lambda: 8766)
        self.dialog.browser_output_auto_port_check = SimpleNamespace(isChecked=lambda: False)
        self.dialog._refresh_browser_output_port_controls = lambda: changes.append('refresh')
        self.dialog._apply_browser_output_port()
        self.assertEqual(server.port, 8765)
        self.assertEqual(changes, ['refresh'])
        message = self.warnings[0][2]
        self.assertIn('Порт 8766 занят', message)
        self.assertIn('Текущий вывод продолжает работать', message)
        self.assertNotIn('Could not bind', message)
        self.assertNotIn('Address already in use', message)

    def test_automatic_range_conflict_is_localized(self):
        message = self.dialog._browser_output_port_error_message(BindError(8766, 8775))
        self.assertIn('8766', message)
        self.assertIn('8775', message)
        self.assertIn('Свободный порт', message)
        self.assertNotIn('Could not', message)

    def test_access_and_validation_failures_are_localized(self):
        message = self.dialog._browser_output_port_error_message(BindError(8766, 8766, False))
        self.assertIn('права доступа', message)
        message = self.dialog._browser_output_port_error_message(ValueError('English validation'))
        self.assertIn('65535', message)
        self.assertIn('целым числом', message)
        self.assertNotIn('English', message)

    def test_english_messages_remain_readable(self):
        self.dialog.translator.set_locale('en-US')
        message = self.dialog._browser_output_port_error_message(BindError(8766, 8766))
        self.assertIn('Port 8766 is in use', message)
        self.assertNotIn('{port}', message)


if __name__ == '__main__':
    unittest.main()
