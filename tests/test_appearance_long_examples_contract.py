from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.hymn_database import HymnDatabase


class AppearanceLongExamples(unittest.TestCase):
    def test_esther_uses_selected_translation_and_does_not_substitute_another(self):
        with tempfile.TemporaryDirectory() as directory:
            bible = BibleDatabase(Path(directory) / 'bible.sqlite')
            with closing(bible.connect()) as db, db:
                db.execute("INSERT INTO translations (id, abbreviation, name, language, direction) VALUES (1, 'TEST', 'Test', 'Russian', 'rtl')")
                db.execute("INSERT INTO translations (id, abbreviation, name) VALUES (2, 'NT', 'New Testament')")
                for verse in (8, 9, 10):
                    db.execute("INSERT INTO verses (translation_id, book_code, book_name, book_order, chapter, verse, verse_label, text, source_position) VALUES (1, 'EST', 'Есфирь', 17, 8, ?, ?, ?, ?)", (verse, str(verse), f'Text {verse}', verse))
            sample = bible.preview_passage('TEST', esther=True)
            self.assertEqual(sample['reference'], 'Есфирь 8:9')
            self.assertEqual(sample['direction'], 'rtl')
            self.assertEqual([v['verse'] for v in sample['verses']], [9])
            self.assertIsNone(bible.preview_passage('NT', esther=True))
            self.assertIsNone(bible.preview_passage('MISSING', esther=True))
            self.assertEqual(len(bible.preview_passage('TEST')['verses']), 3)

    def test_long_hymn_compares_sections_and_respects_language_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            hymns = HymnDatabase(Path(directory) / 'hymns.sqlite')
            def add(title, language, sections):
                return hymns.save({'title': title, 'language': language, 'sections': [{'label': str(i), 'text': text} for i, text in enumerate(sections)]})
            add('First', 'English', ['short', 'medium'])
            chosen = add('Second', 'English', ['longest section here', 'brief'])
            add('Russian', 'Russian', ['a much longer section in another language'])
            sample = hymns.preview_hymn(['English'], section_score=len)
            self.assertEqual(sample['id'], chosen)
            self.assertEqual([s['text'] for s in sample['sections']], ['longest section here'])
            # The supplied score may rank wrapping differently from character count.
            sample = hymns.preview_hymn(['English'], section_score=lambda text: 100 if text == 'brief' else 0)
            self.assertEqual(sample['sections'][0]['text'], 'brief')
            self.assertEqual(hymns.preview_hymn(['Russian'], section_score=len)['title'], 'Russian')

    def test_empty_hymnal_has_no_synthetic_example(self):
        with tempfile.TemporaryDirectory() as directory:
            hymns = HymnDatabase(Path(directory) / 'hymns.sqlite')
            self.assertIsNone(hymns.preview_hymn(section_score=len))


if __name__ == '__main__':
    unittest.main()
