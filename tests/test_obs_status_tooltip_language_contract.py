"""Check translated status tooltips in both OBS control locations."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

from chi_rho_studio.i18n import TranslationManager

ROOT = Path(__file__).resolve().parents[1]


def production_functions():
    operator = ast.parse((ROOT / 'chi_rho_studio/operator_controls.py').read_text(encoding='utf-8'))
    window = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
    helper = next(n for n in operator.body if isinstance(n, ast.FunctionDef) and n.name == 'localized_obs_status_message')
    methods = [n for tree in (operator, window) for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef) and n.name in {'setConnectionState', 'setStreamState', '_set_obs_connection_state'}]
    namespace = {'_operator_icon': lambda *args: None}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[helper]+methods, type_ignores=[])), '<status>', 'exec'), namespace)
    return namespace


class Widget:
    def __init__(self):
        self.text = self.tooltip = ''
    def setText(self, value): self.text = value
    def setFullText(self, value): self.text = value
    def setToolTip(self, value): self.tooltip = value
    def setColor(self, value): pass
    def setStyleSheet(self, value): pass
    def setEnabled(self, value): pass
    def setIcon(self, value): pass


class ObsStatusTooltipLanguageTests(unittest.TestCase):
    def setUp(self):
        self.functions = production_functions()
        self.translator = TranslationManager(ROOT / 'locales', 'ru-RU')

    def test_standard_messages_and_diagnostics(self):
        translate = self.functions['localized_obs_status_message']
        for message, key in [('Disconnected', 'disconnected'), ('Connected', 'connected'),
                             ('Connecting...', 'connecting'), ('OBS integration disabled', 'integration_disabled'),
                             ('OBS not connected', 'not_connected')]:
            with self.subTest(message=message):
                self.assertEqual(translate(self.translator, message), self.translator.tr('obs.'+key))
        diagnostic = 'Connection refused at 127.0.0.1:4455'
        self.assertEqual(translate(self.translator, diagnostic), diagnostic)

    def test_header_disconnected_tooltips(self):
        state = SimpleNamespace(i18n=self.translator, obs_header_dot=Widget(),
            obs_header_status_label=Widget(), obs_header_button=Widget(),
            _refresh_obs_mapping_warning=lambda: None)
        self.functions['_set_obs_connection_state'](state, 'disconnected', 'Disconnected')
        self.assertEqual(state.obs_header_status_label.tooltip, 'Не подключено')
        self.assertEqual(state.obs_header_button.tooltip, 'Не подключено')

    def test_side_panel_disconnected_tooltips(self):
        panel = SimpleNamespace(translator=self.translator, connection_dot=Widget(),
            connection_status_label=Widget(), connection_button=Widget(), connection_icon_button=Widget(),
            _refresh_scene_buttons=lambda: None, _refresh_quick_output_buttons=lambda: None)
        self.functions['setConnectionState'](panel, 'disconnected', 'Disconnected')
        self.assertEqual(panel.connection_status_label.tooltip, 'Не подключено')
        self.assertEqual(panel.connection_icon_button.tooltip, 'Не подключено')

    def test_connection_refused_header_tooltip(self):
        state = SimpleNamespace(i18n=self.translator, obs_header_dot=Widget(),
            obs_header_status_label=Widget(), obs_header_button=Widget(),
            _refresh_obs_mapping_warning=lambda: None)
        self.functions['_set_obs_connection_state'](state, 'error', 'Connection refused')
        self.assertEqual(state.obs_header_status_label.tooltip, 'В подключении отказано')
        self.assertEqual(state.obs_header_button.tooltip, 'В подключении отказано')

    def test_connecting_and_authentication_messages(self):
        translate = self.functions['localized_obs_status_message']
        for message, key in [('Connecting to OBS…', 'connecting_to_obs'),
                             ('Authenticating with OBS…', 'authenticating'),
                             ('Qt WebSockets is not available in this build.', 'websockets_unavailable')]:
            with self.subTest(message=message):
                self.assertEqual(translate(self.translator, message), self.translator.tr('obs.'+key))

    def test_stream_not_connected_tooltip(self):
        panel = SimpleNamespace(translator=self.translator, stream_dot=Widget(),
            stream_status_label=Widget(), stream_icon=Widget())
        self.functions['setStreamState'](panel, False, 'OBS not connected')
        self.assertEqual(panel.stream_status_label.tooltip, 'OBS не подключён')
        self.assertEqual(panel.stream_icon.tooltip, 'OBS не подключён')


if __name__ == '__main__':
    unittest.main()
