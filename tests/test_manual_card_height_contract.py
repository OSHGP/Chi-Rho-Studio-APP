"""Manual calculations retain numeric height and reject stale results."""
from contextlib import closing
import unittest
from pathlib import Path
from unittest.mock import patch
import test_scene_image_fitting_contract as harness
from test_card_sizing_controls_contract import CardSizingControls
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.card_sizing import library_card_sizing_sample, card_sizing_basis, card_sizing_basis_matches
harness.library_card_sizing_sample = library_card_sizing_sample
harness.card_sizing_basis = card_sizing_basis
harness.card_sizing_basis_matches = card_sizing_basis_matches

class ManualCardHeight(unittest.TestCase):
    setUp = CardSizingControls.setUp
    editor = CardSizingControls.editor
    select = CardSizingControls.select
    def context(self):
        db = HymnDatabase(Path(self.temp.name) / 'hymns.sqlite')
        db.save({'title': 'Long', 'language': 'English', 'sections': [{'label': 'Verse', 'text': '\n'.join(['Long lyric'] * 12)}]})
        keeper = db.connect(); keeper.execute('SELECT count(*) FROM hymn_sections').fetchone()
        self.addCleanup(keeper.close)
        editor = self.editor(card_size='auto_height', card_height=78, card_width=82)
        theme = {'font_family': 'Sans Serif'}
        def configure():
            state = editor.build_preview_state(theme)
            editor._configure_card_calculation((db,), theme, state)
            return state
        editor._auto_height_context_provider = configure
        return editor, db, theme, configure
    def test_no_scan_until_click_and_fixed_height_after_calculation(self):
        editor, db, theme, configure = self.context()
        with patch.object(harness, 'library_card_sizing_sample', side_effect=AssertionError('Implicit scan')):
            before = configure()
        self.assertEqual(before['card_height'], 78)
        self.assertFalse(before['card_auto_height_calculate'])
        self.assertIn('recalculation', before['settings_preview_size_calculating'])
        editor.auto_height_label.click()
        requested = configure()
        self.assertTrue(requested['card_auto_height_calculate'])
        self.assertFalse(editor.auto_height_label.isEnabled())
        self.assertEqual(requested['card_auto_height_sample']['text'], '\n'.join(['Long lyric'] * 12))
        editor._accept_card_height(requested['card_auto_height_request_key'], 56, False)
        done = configure()
        self.assertEqual(done['card_height'], 56)
        self.assertFalse(done['card_auto_height_calculate'])
        self.assertEqual(done['settings_preview_size_calculating'], '')
        self.assertEqual(editor.auto_height_label.text(), 'Re-Calculate')
        with patch.object(harness, 'library_card_sizing_sample', side_effect=AssertionError('Example triggered scan')):
            self.assertEqual(configure()['card_height'], 56)
    def test_width_font_spacing_and_library_changes_keep_height_and_mark_stale(self):
        editor, db, theme, configure = self.context()
        editor.auto_height_label.click(); state = configure()
        editor._accept_card_height(state['card_auto_height_request_key'], 60, False)
        for field, value in [(editor.font_size_spin, 60), (editor.line_spacing_spin, 150), (editor.card_width_spin, 50)]:
            field.setValue(value)
            state = configure()
            self.assertEqual(state['card_height'], 60)
            self.assertIn('recalculation', state['settings_preview_size_calculating'])
            self.assertFalse(state['card_auto_height_calculate'])
        editor.auto_height_label.click(); state = configure()
        editor._accept_card_height(state['card_auto_height_request_key'], 80, True)
        db.save({'title': 'New', 'language': 'English', 'sections': [{'label': 'Verse', 'text': 'new ' * 500}]})
        state = configure()
        self.assertEqual(state['card_height'], 80)
        self.assertIn('recalculation', state['settings_preview_size_calculating'])
    def test_click_uses_latest_inputs_and_late_result_cannot_overwrite_new_controls(self):
        editor, db, theme, configure = self.context()
        configure()
        editor.card_width_spin.setValue(40)
        editor.auto_height_label.click()
        requested = configure()
        self.assertEqual(editor._auto_height_style['card_width'], 40)
        key = requested['card_auto_height_request_key']
        editor.font_size_spin.setValue(70)
        editor._accept_card_height(key, 90, False)
        self.assertEqual(editor.card_height_spin.value(), 78)
        self.assertFalse(configure()['card_auto_height_calculate'])
    def test_saved_result_survives_reopening_and_restoring_defaults_clears_it(self):
        editor, db, theme, configure = self.context()
        editor.auto_height_label.click(); state = configure()
        editor._accept_card_height(state['card_auto_height_request_key'], 55, False)
        saved = editor.values()
        other = self.editor(**saved)
        state = other.build_preview_state(theme)
        other._configure_card_calculation((db,), theme, state)
        self.assertEqual(state['card_height'], 55)
        self.assertEqual(state['settings_preview_size_calculating'], '')
        other.set_values({'card_size': 'auto_height', 'card_height': 78})
        state = other.build_preview_state(theme); other._configure_card_calculation((db,), theme, state)
        self.assertIn('recalculation', state['settings_preview_size_calculating'])
    def test_bible_button_is_async_and_edits_cancel_the_pending_request(self):
        import time
        from chi_rho_studio.database import BibleDatabase
        import chi_rho_studio.card_sizing as sizing
        db = BibleDatabase(Path(self.temp.name) / 'bibles.sqlite')
        with closing(db.connect()) as connection, connection:
            connection.execute("INSERT INTO translations (id, abbreviation, name) VALUES (1, 'TEST', 'Test')")
            connection.execute("INSERT INTO verses (translation_id, book_code, book_name, book_order, chapter, verse, verse_label, text, source_position) VALUES (1, 'MAT', 'Matthew', 40, 1, 1, '1', ?, 1)", ('word ' * 100,))
        keeper = db.connect(); keeper.execute('SELECT count(*) FROM verses').fetchone()
        self.addCleanup(keeper.close)
        editor = self.editor('bible', card_size='auto_height', card_height=78)
        theme = {'font_family': 'Sans Serif'}
        def configure():
            state = editor.build_preview_state(theme)
            editor._configure_card_calculation((db,), theme, state)
            return state
        editor._auto_height_context_provider = configure
        configure()
        with patch.object(sizing, 'QTextDocument', side_effect=AssertionError('Button blocked on scan')):
            editor.auto_height_label.click()
        state = configure()
        self.assertFalse(state['card_auto_height_calculate'])
        self.assertTrue(state['card_auto_height_sample']['pending'])
        self.assertEqual(state['card_height'], 78)
        editor.card_width_spin.setValue(40)
        configure()
        self.assertFalse(sizing._BIBLE_SIZER.jobs)
        editor.auto_height_label.click()
        deadline = time.monotonic() + 3
        while sizing._BIBLE_SIZER.jobs and time.monotonic() < deadline:
            harness.app.processEvents()
        self.assertFalse(sizing._BIBLE_SIZER.jobs)
        state = configure()
        self.assertTrue(state['card_auto_height_calculate'])
        self.assertNotIn('pending', state['card_auto_height_sample'])
        editor._accept_card_height(state['card_auto_height_request_key'], 70, False)
        self.assertEqual(configure()['card_height'], 70)

    def test_previous_layout_basis_is_stale_but_preserves_saved_height(self):
        editor, db, theme, configure = self.context()
        editor.auto_height_label.click(); state = configure()
        editor._accept_card_height(state['card_auto_height_request_key'], 55, False)
        saved = editor.values()
        import json
        basis = json.loads(saved['card_auto_height_basis'])
        self.assertEqual(basis.pop(0), 'content-layout-v3')
        saved['card_auto_height_basis'] = json.dumps(basis, sort_keys=True, ensure_ascii=False)
        editor.set_values(saved)
        state = configure()
        self.assertEqual(state['card_height'], 55)
        self.assertFalse(state['card_auto_height_calculate'])
        self.assertIn('recalculation', state['settings_preview_size_calculating'])

    def test_reopening_bible_after_session_write_and_checkpoint_keeps_calculation(self):
        from chi_rho_studio.database import BibleDatabase
        from chi_rho_studio.card_sizing import _library_stamp
        db = BibleDatabase(Path(self.temp.name) / 'bibles.sqlite')
        with closing(db.connect()) as connection, connection:
            connection.execute("INSERT INTO translations (id, abbreviation, name) VALUES (1, 'TEST', 'Test')")
            connection.execute("INSERT INTO verses (translation_id, book_code, book_name, book_order, chapter, verse, verse_label, text, source_position) VALUES (1, 'MAT', 'Matthew', 40, 1, 1, '1', 'Test verse', 1)")
        db.translation_fingerprint(1, refresh=True)
        editor = self.editor('bible', card_size='auto_height', card_height=78)
        theme = {'font_family': 'Sans Serif'}
        state = editor.build_preview_state(theme)
        editor._configure_card_calculation((db,), theme, state)
        # Simulate the renderer's current calculation result without starting a scan.
        editor._auto_height_requested_key = editor._auto_height_context_key
        editor._accept_card_height(editor._auto_height_context_key, 55, False)
        saved = editor.values()
        before = _library_stamp((db,))
        with closing(db.connect()) as connection, connection:
            connection.execute('CREATE TABLE local_session_preferences (value TEXT)')
            connection.execute("INSERT INTO local_session_preferences VALUES ('Settings closed')")
        with closing(db.connect()) as connection:
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
        self.assertNotEqual(before, _library_stamp((db,)))
        reopened_db = BibleDatabase(db.path)
        reopened = self.editor('bible', **saved)
        state = reopened.build_preview_state(theme)
        reopened._configure_card_calculation((reopened_db,), theme, state)
        self.assertEqual(state['card_height'], 55)
        self.assertEqual(state['settings_preview_size_calculating'], '')
        self.assertFalse(state['card_auto_height_calculate'])
        # Reinstall/edit content still invalidates the saved calculation.
        with closing(reopened_db.connect()) as connection, connection:
            connection.execute("UPDATE verses SET text = 'A changed verse' WHERE translation_id = 1")
        reopened_db.translation_fingerprint(1, refresh=True)
        state = reopened.build_preview_state(theme)
        reopened._configure_card_calculation((reopened_db,), theme, state)
        self.assertEqual(state['card_height'], 55)
        self.assertIn('recalculation', state['settings_preview_size_calculating'])

    def test_parallel_guidance_is_wrapped_and_bible_only(self):
        bible = self.editor('bible')
        self.assertTrue(bible.parallel_card_size_note.wordWrap())
        self.assertEqual(bible.parallel_card_size_note.text(), 'Auto Height and Auto Width are for single verses. Large is recommended for parallel verses.')
        self.assertFalse(hasattr(self.editor('hymn'), 'parallel_card_size_note'))

    def test_preset_changes_cannot_make_an_old_result_appear_current(self):
        editor, db, theme, configure = self.context()
        editor.auto_height_label.click(); state = configure()
        editor._accept_card_height(state['card_auto_height_request_key'], 55, False)
        self.select(editor.card_size_combo, 'large')
        self.select(editor.card_size_combo, 'auto_height')
        state = configure()
        self.assertIn('recalculation', state['settings_preview_size_calculating'])

    def test_leaving_auto_mode_cancels_pending_calculation(self):
        editor, db, theme, configure = self.context()
        editor.auto_height_label.click()
        self.select(editor.card_size_combo, 'custom')
        state = configure()
        self.assertFalse(state['card_auto_height_calculate'])
        self.assertEqual(state['card_auto_height_request_key'], '')
        self.assertEqual(state['settings_preview_size_calculating'], '')

if __name__ == '__main__': unittest.main()
