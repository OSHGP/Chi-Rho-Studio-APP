import ast
import copy
from pathlib import Path
import threading
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / 'chi_rho_studio/state.py').read_text())
output = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'OutputState')
method = next(n for n in output.body if isinstance(n, ast.FunctionDef) and n.name == 'set_scene_style')
scope = {'copy': copy, 'normalize_scene_image_fit': lambda value, **kwargs: value or 'cover'}
for node in tree.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id.startswith('VALID_') for t in node.targets):
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'state constants', 'exec'), scope)
exec(compile(ast.Module(body=[method], type_ignores=[]), 'live style update', 'exec'), scope)


class LiveMediaPositionTests(unittest.TestCase):
    def test_live_media_position_survives_style_application(self):
        for mode in ('framed', 'fullscreen'):
            for position in ('top', 'bottom', 'left', 'right', 'center'):
                state = types.SimpleNamespace(_lock=threading.RLock(),
                    _state={'revision': 1, 'content_revision': 1, 'video_muted': True, 'video_loop': True})
                style = {'video_mode': mode, 'video_fit': 'contain', 'card_position': position,
                         'card_size': 'custom', 'card_width': 20, 'card_height': 20, 'card_fill_edge': True}
                scope['set_scene_style'](state, style, {}, {})
                self.assertEqual(state._state['card_position'], position)
                self.assertEqual(state._state['text_layout'], 'center' if position == 'center' else 'text_' + position)
                self.assertEqual(state._state['card_width'], 20)
                self.assertEqual(state._state['card_height'], 20)
                self.assertFalse(state._state['card_fill_edge'])
                self.assertEqual(state._state['media_aspect_ratio'], '16:9')
                self.assertTrue(state._state['video_muted'])
                self.assertTrue(state._state['video_loop'])

    def test_text_style_keeps_its_edge_policy_and_invalid_position_falls_back(self):
        for position in ('top', 'bad'):
            state = types.SimpleNamespace(_lock=threading.RLock(), _state={'revision': 1, 'content_revision': 1})
            scope['set_scene_style'](state, {'card_position': position, 'card_height': 20, 'card_fill_edge': True}, {}, {})
            self.assertEqual(state._state['card_position'], 'top' if position == 'top' else 'center')
            self.assertEqual(state._state['card_height'], 35 if position == 'top' else 20)
            self.assertEqual(state._state['card_fill_edge'], position == 'top')


if __name__ == '__main__': unittest.main()
