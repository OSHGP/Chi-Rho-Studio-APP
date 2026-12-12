"""Exercise localized reference validation and unchanged import semantics."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from chi_rho_studio.bible_reference_import import (
    BibleReferenceImportError, localized_reference_delimiter,
    parse_bible_reference_file, resolve_bible_reference_entries,
)
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.reference_parser import ReferenceParseError, split_reference

ROOT = Path(__file__).resolve().parents[1]


class BibleReferenceImportLanguageTests(unittest.TestCase):
    def setUp(self):
        self.translator = TranslationManager(ROOT / 'locales', 'ru-RU')
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.database = BibleDatabase(Path(scratch) / "bibles.sqlite")
        self.database.replace_translation({"abbreviation": "KJV"}, [
            (code, name, index, chapter, verse, str(verse), "Fixture", 0)
            for index, (code, name) in enumerate(
                (("GEN", "Genesis"), ("1JN", "1 John"), ("1PE", "1 Peter")), start=1,
            )
            for chapter in (1, 2) for verse in range(1, 11)
        ])

    def import_entries(self, entries):
        return resolve_bible_reference_entries(self.database, entries,
            default_translation='KJV', translate=self.translator.tr)

    def test_ambiguous_book_has_russian_line_and_detail(self):
        with self.assertRaises(BibleReferenceImportError) as caught:
            self.import_entries([{'line': 1, 'reference': '1'}])
        text = str(caught.exception)
        self.assertIn('Строка 1:', text)
        self.assertIn('нескольким книгам Библии', text)
        self.assertNotIn('Keep typing', text)

    def test_unknown_book_and_invalid_ranges_are_russian(self):
        for reference, expected in [('Zzz 1:1', 'не найдена'),
                                    ('Genesis 1:20', 'Стих 20'),
                                    ('Genesis 1:4-2', 'Конечный стих'),
                                    ('Genesis 1:4-2:3', '')]:
            if not expected:
                self.assertEqual(len(self.import_entries([{'line': 2, 'reference': reference}])['items']), 1)
                continue
            with self.subTest(reference=reference), self.assertRaises(BibleReferenceImportError) as caught:
                self.import_entries([{'line': 2, 'reference': reference}])
            self.assertIn(expected, str(caught.exception))
            self.assertIn('Строка 2:', str(caught.exception))

    def test_validation_collects_errors_before_returning_items(self):
        with self.assertRaises(BibleReferenceImportError) as caught:
            self.import_entries([{'line': 1, 'reference': 'Genesis 1:1'},
                                 {'line': 2, 'reference': '1'},
                                 {'line': 3, 'reference': 'Genesis 1:20'}])
        self.assertIn('Строка 2:', str(caught.exception))
        self.assertIn('Строка 3:', str(caught.exception))

    def test_delimiter_summary_is_localized_without_changing_file_format(self):
        for delimiter, label, russian in [(',', 'comma', 'запятая'),
            ('\t', 'tab', 'табуляция'), ('|', 'pipe', 'вертикальная черта'),
            (';', 'semicolon', 'точка с запятой')]:
            with self.subTest(delimiter=delimiter), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'references.csv'
                path.write_text(f'Reference{delimiter}Translation\nGenesis 1:1{delimiter}KJV\n', encoding='utf-8')
                result = parse_bible_reference_file(path)
                self.assertEqual(result['delimiter'], label)
                self.assertEqual(localized_reference_delimiter(label, self.translator.tr), russian)
                self.assertEqual(localized_reference_delimiter(label), label)
        self.assertEqual(localized_reference_delimiter('one reference per line', self.translator.tr), 'одна ссылка на строку')

    def test_wrong_file_layout_error_is_localized(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'wrong.csv'
            path.write_text('Genesis 1:1,KJV,,languageNameInEnglish\n', encoding='utf-8')
            with self.assertRaises(BibleReferenceImportError) as caught:
                parse_bible_reference_file(path)
            error = caught.exception
            self.assertIn('Unsupported parallel layout', str(error))
            text = error.translated(self.translator.tr)
            self.assertIn('Неподдерживаемая параллельная компоновка', text)
            self.assertIn('languageNameInEnglish', text)
            self.assertIn('stacked', text)
            self.assertIn('side_by_side', text)
            self.assertNotIn('Unsupported', text)

    def test_missing_file_and_invalid_type_are_localized(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / 'missing{file}.csv'
            with self.assertRaises(BibleReferenceImportError) as caught:
                parse_bible_reference_file(missing)
            text = caught.exception.translated(self.translator.tr)
            self.assertIn('Файл ссылок не найден', text)
            self.assertIn(str(missing), text)
            path = Path(folder) / 'wrong.json'
            path.write_text('{}', encoding='utf-8')
            with self.assertRaises(BibleReferenceImportError) as caught:
                parse_bible_reference_file(path)
            self.assertIn('Выберите файл ссылок', caught.exception.translated(self.translator.tr))

    def test_missing_reference_and_bad_encoding_are_localized(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'references.csv'
            path.write_text('Reference,Translation\n,KJV\n', encoding='utf-8')
            with self.assertRaises(BibleReferenceImportError) as caught:
                parse_bible_reference_file(path)
            self.assertIn('Строка 2 не содержит ссылки', caught.exception.translated(self.translator.tr))
            path.write_bytes(bytes([255, 254, 0]))
            with self.assertRaises(BibleReferenceImportError) as caught:
                parse_bible_reference_file(path)
            self.assertIn('UTF-16 содержит некорректный текст', caught.exception.translated(self.translator.tr))

    def test_english_valueerror_contract_is_preserved(self):
        with self.assertRaises(ValueError) as caught:
            split_reference('1', ['1 John', '1 Peter'])
        self.assertIsInstance(caught.exception, ReferenceParseError)
        self.assertEqual(str(caught.exception), '"1" matches more than one Bible book. Keep typing.')

    def test_successful_reference_resolution_is_unchanged(self):
        result = self.import_entries([{'line': 1, 'reference': 'Genesis 1:1-3', 'translation': 'KJV'}])
        self.assertEqual(result['items'][0]['translation'], 'KJV')
        self.assertEqual(result['items'][0]['reference'], 'Genesis 1:1-3')
        self.assertEqual(result['default_used'], 0)


if __name__ == '__main__':
    unittest.main()
