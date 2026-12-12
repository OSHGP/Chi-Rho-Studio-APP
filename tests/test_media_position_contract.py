from __future__ import annotations

import ast
import types
from pathlib import Path
import unittest

from chi_rho_studio.scene_styles import normalize_scene_style

ROOT = Path(__file__).resolve().parents[1]


class Rect:
    def __init__(self, x=0, y=0, width=0, height=0):
        self.values = x, y, width, height
    def x(self): return self.values[0]
    def y(self): return self.values[1]
    def width(self): return self.values[2]
    def height(self): return self.values[3]
    def isEmpty(self): return self.width() <= 0 or self.height() <= 0


tree = ast.parse((ROOT / 'chi_rho_studio/cef_custom_html.py').read_text())
names = {'_fit_rect', '_scene_frame_rect', '_scene_stage_rect', 'media_target_geometry'}
scope = {'QRectF': Rect}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef)
    and n.name in names], type_ignores=[]), 'media geometry', 'exec'), scope)
geometry = scope['media_target_geometry']

class MediaPositionTests(unittest.TestCase):
    def test_editor_exports_and_restores_selected_media_position(self):
        tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
        editor = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SceneStyleEditor')
        values_method = next(n for n in editor.body if isinstance(n, ast.FunctionDef) and n.name == 'values')
        dictionaries = [n for n in ast.walk(values_method) if isinstance(n, ast.Dict)]
        position_expression = next(value for dictionary in dictionaries
            for key, value in zip(dictionary.keys, dictionary.values)
            if isinstance(key, ast.Constant) and key.value == 'card_position')
        export = compile(ast.Expression(position_expression), 'editor position export', 'eval')
        restore = next(n for n in ast.walk(editor) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == '_select_data'
            and len(n.args) == 2 and isinstance(n.args[0], ast.Attribute)
            and n.args[0].attr == 'card_position_combo'
            and any(isinstance(child, ast.Name) and child.id == 'values' for child in ast.walk(n.args[1])))
        restore_position = compile(ast.Expression(restore.args[1]), 'editor position restore', 'eval')
        for content_type in ('announcement', 'bible', 'hymn'):
            for position in ('top', 'bottom', 'left', 'right', 'center'):
                editor_stub = types.SimpleNamespace(content_type=content_type,
                    card_position_combo=types.SimpleNamespace(currentData=lambda: position))
                saved = {'card_position': eval(export, {'self': editor_stub})}
                self.assertEqual(saved['card_position'], position)
                self.assertEqual(eval(restore_position, {'self': editor_stub, 'values': saved}), position)

    def test_positions_match_stage_edges_and_preserve_ratio(self):
        for role in ('preview', 'output', 'presentation'):
            for viewport in ((1280, 720), (1000, 1000)):
                for position in ('top', 'bottom', 'left', 'right', 'center'):
                    with self.subTest(role=role, viewport=viewport, position=position):
                        state = {'content_type': 'announcement', 'video_mode': 'framed',
                                 'presentation_card_size': 'large', 'card_size': 'custom',
                                 'card_width': 20, 'card_position': position}
                        rect = geometry(state, role, *viewport)
                        stage = scope['_scene_stage_rect'](state, role, *viewport)
                        self.assertAlmostEqual(rect['width'] / rect['height'], 16 / 9)
                        expected_x = {'left': stage.x(), 'right': stage.x() + stage.width() - rect['width']}.get(
                            position if role != 'presentation' else 'center', stage.x() + (stage.width() - rect['width']) / 2)
                        expected_y = {'top': stage.y(), 'bottom': stage.y() + stage.height() - rect['height']}.get(
                            position if role != 'presentation' else 'center', stage.y() + (stage.height() - rect['height']) / 2)
                        self.assertAlmostEqual(rect['x'], expected_x)
                        self.assertAlmostEqual(rect['y'], expected_y)

    def test_presentation_large_media_size_is_independent_of_scene_size(self):
        for size, width in (('small', 48), ('medium', 65), ('large', 82), ('custom', 20)):
            state = {'content_type': 'announcement', 'video_mode': 'framed',
                     'presentation_card_size': 'large', 'card_size': size,
                     'card_width': 20, 'card_position': 'bottom'}
            for viewport in ((1280, 720), (1000, 1000)):
                stage = scope['_scene_stage_rect'](state, 'presentation', *viewport)
                rect = geometry(state, 'presentation', *viewport)
                self.assertAlmostEqual(rect['width'], stage.width() * .82)
                self.assertAlmostEqual(rect['height'], rect['width'] * 9 / 16)
                self.assertAlmostEqual(rect['x'], stage.x() + (stage.width() - rect['width']) / 2)
                self.assertAlmostEqual(rect['y'], stage.y() + (stage.height() - rect['height']) / 2)
                self.assertAlmostEqual(geometry(state, 'preview', *viewport)['width'], stage.width() * width / 100)

    def test_fullscreen_ignores_position_and_presentation_override_is_independent(self):
        for position in ('top', 'bottom', 'left', 'right', 'center'):
            state = {'content_type': 'announcement', 'video_mode': 'framed',
                     'presentation_card_size': 'fullscreen', 'card_size': 'small', 'card_position': position}
            full = geometry(state, 'presentation', 1280, 720)
            self.assertEqual((full['x'], full['y'], full['width'], full['height']), (0, 0, 1280, 720))
            self.assertEqual(geometry(state, 'preview', 1280, 720)['width'], 1280 * .48)
            state['video_mode'] = 'fullscreen'
            self.assertEqual(geometry(state, 'preview', 1280, 720), full)

    def test_position_survives_normalization_and_reopening(self):
        for position in ('top', 'bottom', 'left', 'right', 'center'):
            first = normalize_scene_style('announcement', {'card_position': position, 'card_size': 'custom',
                'card_width': 20, 'card_height': 20, 'card_fill_edge': True, 'media_aspect_ratio': '4:3'})
            second = normalize_scene_style('announcement', first)
            self.assertEqual(second['card_position'], position)
            self.assertEqual(second['card_height'], 20)
            self.assertEqual(second['media_aspect_ratio'], '16:9')
            self.assertFalse(second['card_fill_edge'])
        self.assertEqual(normalize_scene_style('announcement', {'card_position': 'bad'})['card_position'], 'center')
        self.assertEqual(normalize_scene_style('bible', {'card_position': 'top', 'card_height': 20})['card_height'], 35)


if __name__ == '__main__': unittest.main()
