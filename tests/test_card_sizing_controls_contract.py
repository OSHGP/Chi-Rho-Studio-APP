"""Exercise the production Appearance editor through the existing Qt harness."""
import tempfile
import json
import unittest
from pathlib import Path
from test_scene_image_fitting_contract import SceneStyleEditor, TemplateManager, Translation, app


class CardSizingControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        bundled = folder / 'bundled'
        for role, names in [('backgrounds', ('transparent', 'gradient')), ('cards', ('none', 'plain_panel', 'simple_frame'))]:
            for name in names:
                target = bundled / role / name
                target.mkdir(parents=True)
                (target / 'manifest.json').write_text(json.dumps({'id': name, 'package_type': 'background' if role == 'backgrounds' else 'card', 'native_renderer': True}))
        self.manager = TemplateManager(folder / 'installed', bundled)

    def editor(self, kind='hymn', **values):
        editor = SceneStyleEditor(kind, values, self.manager, Translation(), embedded_preview=False)
        self.addCleanup(editor.deleteLater)
        return editor

    def select(self, combo, value):
        combo.setCurrentIndex(combo.findData(value))

    def test_preset_to_custom_keeps_the_other_dimension(self):
        editor = self.editor(card_position='center', card_size='small')
        self.assertEqual((editor.card_width_spin.value(), editor.card_height_spin.value()), (48, 36))
        self.assertTrue(editor.card_height_spin.isEnabled())
        editor.card_width_spin.setValue(60)
        self.assertEqual(editor.card_size_combo.currentData(), 'custom')
        self.assertEqual(editor.card_height_spin.value(), 36)
        self.select(editor.card_size_combo, 'large')
        self.assertEqual((editor.card_width_spin.value(), editor.card_height_spin.value()), (82, 78))
        editor.card_height_spin.setValue(85)
        self.assertEqual(editor.card_size_combo.currentData(), 'custom')
        self.assertEqual(editor.card_width_spin.value(), 82)

    def test_by_position_and_fill_edge_restore_free_dimension(self):
        editor = self.editor('bible', card_position='top', card_size='automatic', card_fill_edge=False)
        self.assertEqual((editor.card_width_spin.value(), editor.card_height_spin.value()), (82, 35))
        editor.card_fill_edge_check.setChecked(True)
        self.assertEqual(editor.card_width_spin.value(), 100)
        self.assertFalse(editor.card_width_spin.isEnabled())
        editor.card_height_spin.setValue(50)
        self.assertEqual(editor.card_size_combo.currentData(), 'custom')
        editor.card_fill_edge_check.setChecked(False)
        self.assertEqual(editor.card_width_spin.value(), 82)
        self.assertEqual(editor.card_height_spin.value(), 50)
        editor.card_height_spin.setValue(1)
        self.assertEqual(editor.card_height_spin.value(), 35)
        self.select(editor.card_size_combo, 'automatic')
        self.select(editor.card_position_combo, 'left')
        self.assertEqual((editor.card_width_spin.value(), editor.card_height_spin.value()), (42, 78))
        editor.card_fill_edge_check.setChecked(True)
        self.assertFalse(editor.card_height_spin.isEnabled())
        self.assertEqual(editor.card_height_spin.value(), 100)
        self.assertTrue(editor.card_width_spin.isEnabled())

    def test_auto_height_and_restore_preserve_mode(self):
        editor = self.editor(card_position='center', card_size='large')
        self.select(editor.card_size_combo, 'auto_height')
        editor.card_width_spin.setValue(70)
        self.assertEqual(editor.values()['card_size'], 'auto_height')
        self.assertFalse(editor.card_height_spin.isEnabled())
        editor.set_values({'card_size': 'auto_height', 'card_width': 66, 'card_height': 60})
        self.assertEqual(editor.values()['card_size'], 'auto_height')
        self.assertEqual(editor.card_width_spin.value(), 66)
        editor.set_values({'card_size': 'medium', 'card_position': 'center'})
        self.assertEqual(editor.card_size_combo.currentData(), 'medium')
        self.assertEqual((editor.card_width_spin.value(), editor.card_height_spin.value()), (65, 55))

    def test_side_fill_switches_auto_height_to_custom(self):
        for kind in ('bible', 'hymn'):
            for position in ('left', 'right'):
                editor = self.editor(kind, card_position=position, card_size='auto_height', card_width=45)
                editor.card_fill_edge_check.setChecked(True)
                self.assertEqual(editor.card_size_combo.currentData(), 'custom')
                self.assertEqual(editor.card_height_spin.value(), 100)
                self.assertFalse(editor.card_height_spin.isEnabled())
                self.assertTrue(editor.card_width_spin.isEnabled())
                editor.card_fill_edge_check.setChecked(False)
                self.assertEqual(editor.card_size_combo.currentData(), 'custom')
                self.assertTrue(editor.card_height_spin.isEnabled())
        editor = self.editor('bible', card_position='top', card_size='auto_height')
        editor.card_fill_edge_check.setChecked(True)
        self.assertEqual(editor.card_size_combo.currentData(), 'auto_height')

    def test_media_presets_can_be_modified_without_exposing_height(self):
        editor = self.editor('announcement', card_size='small', video_mode='framed')
        self.assertEqual(editor.card_width_spin.value(), 48)
        self.assertTrue(editor.card_width_spin.isEnabled())
        editor.card_width_spin.setValue(70)
        self.assertEqual(editor.values()['card_size'], 'custom')
        self.assertFalse(editor.card_height_spin.isEnabled())
        self.assertEqual(editor.card_size_combo.findData('auto_height'), -1)

# The sample helpers are also compiled from production source, without starting
# the full Settings dialog or its CEF browser processes.
import ast
import copy
import types
from PySide6.QtGui import QFont, QTextDocument
from PySide6.QtWidgets import QComboBox
from chi_rho_studio.hymn_database import HymnDatabase
source = ast.parse((Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py').read_text())
settings = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == 'SettingsDialog')
helpers = [node for node in settings.body if isinstance(node, ast.FunctionDef) and node.name in {'_appearance_bible_preview_sample', '_appearance_hymn_preview_sample'}]
exec(compile(ast.Module(body=helpers, type_ignores=[]), 'Production Appearance samples', 'exec'))


class WrappedHymnPreview(unittest.TestCase):
    setUp = CardSizingControls.setUp
    editor = CardSizingControls.editor
    select = CardSizingControls.select
    def test_real_preview_tracks_mode_and_width(self):
        hymns = HymnDatabase(Path(self.temp.name) / 'hymns.sqlite')
        hymns.save({'title': 'Wrapped', 'language': 'English', 'sections': [{'label': 'Verse', 'text': 'word ' * 60}]})
        hymns.save({'title': 'Many lines', 'language': 'English', 'sections': [{'label': 'Verse', 'text': '\n'.join(['short'] * 12)}]})
        editor = self.editor(card_position='center', card_size='custom', card_width=82, font_size=50)
        combo = QComboBox()
        combo.addItem('Sample', 'sample')
        combo.addItem('Long', 'long')
        context = types.SimpleNamespace(
            appearance_preview=types.SimpleNamespace(sample_length_combo=combo),
            scene_style_editors={'hymn': editor}, hymn_database=hymns,
            translator=Translation(), _appearance_hymn_preview_loaded=False,
            _appearance_hymn_preview_cache=None,
            _appearance_preview_language_preferences=lambda: ['English'],
            _scene_assigned_theme_for_preview=lambda _: {'font_family': 'Sans Serif'},
        )
        self.select(combo, 'long')
        wide = _appearance_hymn_preview_sample(context)
        self.assertEqual(wide['hymn_title'], 'Many lines')
        editor.card_width_spin.setValue(20)
        narrow = _appearance_hymn_preview_sample(context)
        self.assertEqual(narrow['hymn_title'], 'Wrapped')
        self.assertEqual(len(narrow['verses']), 1)
        self.select(combo, 'sample')
        self.assertEqual(_appearance_hymn_preview_sample(context)['hymn_title'], 'Many lines')
        # Cache results are copies; a caller cannot overwrite subsequent previews.
        narrow['verses'][0]['text'] = 'changed'
        self.select(combo, 'long')
        self.assertNotEqual(_appearance_hymn_preview_sample(context)['verses'][0]['text'], 'changed')


if __name__ == '__main__':
    unittest.main()
