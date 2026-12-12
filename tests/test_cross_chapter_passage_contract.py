"""Cross-chapter selection, live navigation, and portable snapshots."""
from contextlib import closing
import copy
import tempfile
import unittest
from pathlib import Path

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.reference_parser import parse_reference_progress, split_reference
from chi_rho_studio.state import OutputState
from chi_rho_studio.bible_reference_import import resolve_bible_reference_entries
from chi_rho_studio.service_plans import save_service_plan, load_service_plan


class CrossChapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = BibleDatabase(self.root / 'bibles.sqlite')
        self.ids = {}
        for abbreviation, name in [('TEST', 'Hebrews'), ('SECOND', 'Hebräer')]:
            rows = [('HEB', name, 58, chapter, verse, str(verse),
                     f'{abbreviation} {chapter}:{verse}', 0)
                    for chapter, count in [(7, 28), (8, 13), (9, 28)]
                    for verse in range(1, count + 1)]
            self.ids[abbreviation] = self.db.replace_translation(
                {'abbreviation': abbreviation, 'name': abbreviation,
                 'language': 'English', 'rights_status': 'public_domain'}, rows)

    def tearDown(self):
        self.temp.cleanup()

    def passage(self, text='7:26-8:8'):
        selected = self.db.resolve_passage_range(self.ids['TEST'], 'HEB', text)
        return self.db.passage(self.ids['TEST'], 'HEB', selected.chapter,
                               selected.verse_start, selected.verse_end, selected.chapter_end)

    def test_parser_and_validation(self):
        self.assertEqual(split_reference('Heb7.26-8.8', ['Hebrews']).passage_text, '7:26-8:8')
        progress = parse_reference_progress('Hebrews 7:26-8:', ['Hebrews'])
        self.assertEqual((progress.chapter, progress.verse_start, progress.chapter_end), (7, 26, 8))
        self.assertIsNone(progress.verse_end)
        for text in ['8:8-7:26', '7:26-8:99', '7:99-8:8', '7:26-10:8', '7:26-John 8:8']:
            with self.assertRaises(ValueError, msg=text):
                self.passage(text)
        self.assertEqual(len(self.passage('7:26-9:8')['verses']), 24)
        self.assertEqual(len(self.passage('7:26-')['verses']), 3)
        self.assertEqual(len(self.passage('7:26-99')['verses']), 3)
        self.assertEqual(len(self.passage('7:26-7:28')['verses']), 3)
        with closing(self.db.connect()) as connection, connection:
            connection.execute('DELETE FROM verses WHERE translation_id=? AND chapter=8', (self.ids['TEST'],))
        with self.assertRaises(ValueError):
            self.passage('7:26-9:8')

    def test_planned_range_navigation_and_home(self):
        item = self.passage()
        self.assertEqual(item['reference'], 'Hebrews 7:26-8:8')
        self.assertEqual(len(item['verses']), 11)
        saved = copy.deepcopy(item)
        live = self.db.expand_passage_for_navigation(item)
        self.assertEqual(item, saved)
        self.assertEqual(len(live['verses']), 41)
        self.assertEqual(live['navigation_home_index'], 25)
        state = OutputState()
        state.set_scroll_mode('verse_by_verse')
        state.show(live)
        for _ in range(3):
            self.assertTrue(state.step_verse(1))
        snap = state.snapshot()
        verse = snap['verses'][snap['active_verse_index']]
        self.assertEqual((verse['chapter'], verse['verse']), (8, 1))
        self.assertTrue(state.return_to_navigation_home())
        self.assertEqual(state.snapshot()['active_verse_index'], 25)
        self.assertTrue(state.step_verse(-1))
        self.assertEqual(state.snapshot()['active_verse_index'], 24)
        resumed = dict(live, initial_active_verse_index=28)
        state.show(resumed)
        self.assertEqual(state.snapshot()['active_verse_index'], 28)
        self.assertTrue(state.return_to_navigation_home())
        self.assertEqual(state.snapshot()['active_verse_index'], 25)

    def test_parallel_and_localized_reference(self):
        item = self.passage()
        secondary = self.db.parallel_passage(self.db.expand_passage_for_navigation(item), 'SECOND')
        self.assertEqual(secondary['reference'], 'Hebräer 7:26-8:8')
        by_key = {(v['chapter'], v['verse']): v['text'] for v in secondary['verses']}
        self.assertEqual(by_key[(7, 1)], 'SECOND 7:1')
        self.assertEqual(by_key[(8, 1)], 'SECOND 8:1')
        with closing(self.db.connect()) as connection, connection:
            connection.execute('DELETE FROM verses WHERE translation_id=? AND chapter=8 AND verse=1',
                               (self.ids['SECOND'],))
        secondary = self.db.parallel_passage(self.db.expand_passage_for_navigation(item), 'SECOND')
        self.assertNotIn((8, 1), {(v['chapter'], v['verse']) for v in secondary['verses']})
        item['translation'] = 'SECOND'
        self.assertTrue(self.db.localize_passage_item(item))
        self.assertEqual(item['reference'], 'Hebräer 7:26-8:8')

    def test_reference_import_keeps_one_occurrence(self):
        result = resolve_bible_reference_entries(
            self.db, [{'reference': 'Hebrews 7:26-8:8', 'translation': 'TEST', 'line': 1}],
            default_translation='TEST')
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['chapter_end'], 8)

    def test_plan_round_trip_opening_and_guest_bible(self):
        item = self.passage()
        item.update(opening_passage=True, opening_passage_resume_last_verse=True,
                    display_mode='parallel', parallel_source='SECOND', parallel_layout='stacked')
        plan = self.root / 'cross.chirho'
        save_service_plan(plan, name='Cross chapter', queue=[item], app_version='test',
                          media_library=None, bible_database=self.db, owner_workspace_id='fixture')
        loaded = load_service_plan(plan, media_library=None, collect_bible_assets=True)
        queued = loaded['queue'][0]
        self.assertEqual(len(loaded['queue']), 1)
        self.assertEqual(queued['chapter_end'], 8)
        self.assertEqual(queued['verses'], item['verses'])
        self.assertTrue(queued['opening_passage'])
        self.assertEqual(queued['parallel_source'], 'SECOND')
        guest = BibleDatabase(self.root / 'guest.sqlite')
        restored = load_service_plan(plan, media_library=None, bible_database=guest)
        self.assertEqual(restored['imported_bibles'], 2)
        self.assertEqual(restored['queue'][0]['_bible_source'], 'guest')
        self.assertEqual(len(guest.expand_passage_for_navigation(restored['queue'][0])['verses']), 41)
        missing = BibleDatabase(self.root / 'empty.sqlite')
        self.assertEqual(missing.expand_passage_for_navigation(queued)['verses'], item['verses'])


if __name__ == '__main__':
    unittest.main()
