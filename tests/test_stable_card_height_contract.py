"""Library sizing changes with content/settings, never with preview selection."""
from contextlib import closing
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.card_sizing import library_card_sizing_sample, library_content_version
from chi_rho_studio.state import OutputState

app = QApplication.instance() or QApplication([])


class StableCardHeight(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.hymns = HymnDatabase(Path(self.temp.name) / 'hymns.sqlite')
        self.style = {'card_size': 'auto_height', 'card_position': 'center',
                      'card_width': 82, 'font_size': 50, 'line_spacing': 132}
        self.theme = {'font_family': 'Sans Serif'}

    def add(self, text):
        return self.hymns.save({'title': text[:20], 'language': 'English', 'sections': [{'label': 'Verse', 'text': text}]})

    def sample(self):
        return library_card_sizing_sample((self.hymns,), 'hymn', self.style, self.theme)

    def test_add_and_remove_refresh_the_reference(self):
        self.add('Short lyric')
        before = self.sample()
        # Unchanged playback/example selections reuse the library scan.
        with patch.object(self.hymns, 'connect', side_effect=AssertionError('Unexpected rescan')):
            self.assertEqual(before, self.sample())
        longer = self.add('\n'.join(['Longer lyric'] * 16))
        self.assertNotEqual(before, self.sample())
        self.hymns.delete(longer)
        self.assertEqual(before, self.sample())

    def test_width_changes_wrapping_and_cache_isolation(self):
        self.add('word ' * 60)
        self.add('\n'.join(['short'] * 12))
        wide = self.sample()
        self.assertEqual(wide['text'], '\n'.join(['short'] * 12))
        self.style['card_width'] = 20
        narrow = self.sample()
        self.assertEqual(narrow['text'], ('word ' * 60).strip())
        narrow['text'] = 'caller changed this'
        self.assertNotEqual(self.sample()['text'], narrow['text'])

    def test_non_auto_mode_does_not_scan_and_output_state_copies_reference(self):
        self.style['card_size'] = 'custom'
        self.assertEqual(self.sample(), {})
        self.style.update(card_size='auto_height', card_auto_height_sample={'text': 'stable', 'label': ''})
        state = OutputState()
        state.set_scene_style(self.style, {'id': 'gradient'}, {'id': 'plain_panel'})
        self.style['card_auto_height_sample']['text'] = 'changed'
        self.assertEqual(state.snapshot()['card_auto_height_sample']['text'], 'stable')
        state.set_scene_style({'card_size': 'custom'}, {}, {})
        self.assertEqual(state.snapshot()['card_auto_height_sample'], {})

    def test_new_testament_only_still_provides_a_sizing_reference(self):
        bible = BibleDatabase(Path(self.temp.name) / 'bible.sqlite')
        with closing(bible.connect()) as db, db:
            db.execute("INSERT INTO translations (id, abbreviation, name) VALUES (1, 'NT', 'New Testament')")
            for number, text in [(1, 'Short'), (2, 'word ' * 100)]:
                db.execute("INSERT INTO verses (translation_id, book_code, book_name, book_order, chapter, verse, verse_label, text, source_position) VALUES (1, 'MAT', 'Matthew', 40, 1, ?, ?, ?, ?)", (number, str(number), text, number))
        sample = library_card_sizing_sample((bible,), 'bible', self.style, self.theme)
        self.assertEqual(sample['label'], '2')
        self.assertEqual(sample['text'], ('word ' * 100).strip())
        self.assertIsNone(bible.preview_passage('NT', esther=True))

    def test_all_installed_languages_and_guest_content_are_considered(self):
        self.add('short English')
        guest = HymnDatabase(Path(self.temp.name) / 'guest.sqlite')
        guest.save({'title': 'Guest', 'language': 'Russian', 'sections': [{'label': 'Verse', 'text': '\n'.join(['Другой гимн'] * 20)}]})
        sample = library_card_sizing_sample((self.hymns, guest), 'hymn', self.style, self.theme)
        self.assertEqual(sample['text'], '\n'.join(['Другой гимн'] * 20))

# Compile the production Settings/output methods without opening CEF windows.
import ast
import copy
import json
import types
from chi_rho_studio.scene_styles import CONTENT_TYPES
production = ast.parse((Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py').read_text())
methods = []
for node in production.body:
    if isinstance(node, ast.ClassDef) and node.name in {'SettingsDialog', 'MainWindow'}:
        methods.extend(method for method in node.body if isinstance(method, ast.FunctionDef) and method.name in {'_appearance_preview_state', '_apply_scene_style', '_current_output_settings_signature'})
exec(compile(ast.Module(body=methods, type_ignores=[]), 'Stable Auto Height integration', 'exec'))


class StableHeightIntegration(unittest.TestCase):
    setUp = StableCardHeight.setUp
    add = StableCardHeight.add
    def test_preview_and_playback_keep_saved_height_without_automatic_scans(self):
        self.add('short hymn')
        self.add('\n'.join(['long section'] * 16))
        displayed = {'text': 'short hymn'}
        self.style['card_height'] = 57
        editor = types.SimpleNamespace(values=lambda: dict(self.style),
            build_preview_state=lambda _: {'card_height': 57},
            _configure_card_calculation=lambda dbs, theme, state: state.update(card_auto_height_sample={}, card_auto_height_manual=True))
        settings = types.SimpleNamespace(
            _appearance_current_page='church_theme', _draft_theme_for_preview=lambda: self.theme,
            scene_style_editors={'hymn': editor}, hymn_database=self.hymns,
            _appearance_hymn_preview_sample=lambda: {'verses': [{'text': displayed['text']}]},
            translator=types.SimpleNamespace(tr=lambda key, fallback: fallback),
            scroll_mode_combo=types.SimpleNamespace(currentData=lambda: 'verse_by_verse'),
            context_opacity_spin=types.SimpleNamespace(value=lambda: 35),
        )
        short = _appearance_preview_state(settings, 'hymn')
        displayed['text'] = '\n'.join(['long section'] * 16)
        longest = _appearance_preview_state(settings, 'hymn')
        self.assertNotEqual(short['verses'], longest['verses'])
        self.assertEqual(short['card_height'], longest['card_height'])
        self.assertTrue(short['card_auto_height_manual'])
        bible = BibleDatabase(Path(self.temp.name) / 'bibles.sqlite')
        output = types.SimpleNamespace(
            db=bible, hymn_db=self.hymns, state=OutputState(), scene_styles={'hymn': self.style},
            template_manager=types.SimpleNamespace(list_backgrounds=lambda: [], list_cards=lambda: []),
            theme_profiles={'sanctuary': self.theme, 'morning_light': self.theme},
            theme_assignments={'hymn': 'sanctuary'},
            _scene_style_with_queue_visual_overrides=lambda kind, style, item: dict(style),
            _resolved_scene_image_url=lambda *args: '', _scene_component_urls=lambda style: ({}, {}),
            _settings_snapshot=lambda: {}, _output_settings_signature_from=lambda settings: '{}',
        )
        # This unrelated component-default resolver is covered by existing tests.
        globals()['_scene_style_with_background_visual_defaults'] = lambda manager, kind, style: style
        with patch.object(self.hymns, 'connect', side_effect=AssertionError('Playback must not scan')):
            _apply_scene_style(output, 'hymn')
        self.assertEqual(output.state.snapshot()['card_height'], 57)
        self.assertTrue(output.state.snapshot()['card_auto_height_manual'])
        before = _current_output_settings_signature(output)
        self.add('\n'.join(['even longer'] * 24))
        after = _current_output_settings_signature(output)
        self.assertNotEqual(before, after)  # participates in deferred Output Refresh


if __name__ == '__main__':
    unittest.main()
