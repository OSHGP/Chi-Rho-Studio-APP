"""Localized vocabulary changes parsing, not source labels or lyric content."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from chi_rho_studio.hymn_database import (
    HymnDatabase, export_hymn_text, parse_hymn_text, section_type_from_label,
)
from chi_rho_studio.i18n import TranslationManager

ROOT = Path(__file__).resolve().parents[1]
RUSSIAN = '''Название: Пример гимна
Автор: Автор текста
Композитор: Композитор
Мелодия: Мелодия
Язык: Russian
Права: public-domain
Источник: Chi Rho Studio
Указание авторства: OSHGP
Теги: пример
Сборник: Пример сборника
Номер страницы: 42

# Куплет1
Первая строка.

# Припев
Текст припева.

#> Припев

# Рефрен
Текст рефрена.

# Моя часть
Свободный текст.
'''


class LocalizedHymnImportContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TranslationManager(ROOT / 'locales', 'en-US')
        self.aliases = self.manager.hymn_import_aliases()

    def test_russian_metadata_types_original_labels_and_repeats(self):
        hymn = parse_hymn_text(RUSSIAN, import_aliases=self.aliases)
        self.assertEqual(hymn['title'], 'Пример гимна')
        self.assertEqual(hymn['author'], 'Автор текста')
        self.assertEqual(hymn['composer'], 'Композитор')
        self.assertEqual(hymn['rights_status'], 'public-domain')
        self.assertEqual(hymn['attribution'], 'OSHGP')
        self.assertEqual(hymn['number'], '42')
        self.assertEqual([s['section_type'] for s in hymn['sections']], ['verse','chorus','chorus','refrain','custom'])
        self.assertEqual([s['label'] for s in hymn['sections']], ['Куплет1','Припев','Припев','Рефрен','Моя часть'])
        self.assertEqual(hymn['sections'][1]['text'], hymn['sections'][2]['text'])

    def test_english_and_mixed_metadata_still_work(self):
        text = 'Title: English title\nАвтор: Русский автор\n\n# Verse 1\nLyrics\n\n# Chorus\nMore lyrics\n'
        hymn = parse_hymn_text(text, import_aliases=self.aliases)
        self.assertEqual(hymn['title'], 'English title')
        self.assertEqual(hymn['author'], 'Русский автор')
        self.assertEqual([s['section_type'] for s in hymn['sections']], ['verse','chorus'])
        self.assertEqual(parse_hymn_text('Title: Legacy\n# Verse1\nLyrics')['sections'][0]['section_type'], 'verse')

    def test_save_export_reimport_preserves_wording_and_identity(self):
        source = self.root / 'russian.txt'; source.write_text(RUSSIAN, encoding='utf-8')
        db = HymnDatabase(self.root / 'hymns.sqlite')
        hymn_id, created = db.import_file_deduplicated(source, import_aliases=self.aliases)
        self.assertTrue(created)
        saved = db.get(hymn_id)
        exported = export_hymn_text(saved)
        self.assertIn('Title: Пример гимна', exported)
        self.assertIn('# Куплет1', exported)
        self.assertEqual(parse_hymn_text(exported, import_aliases=self.aliases)['sections'],
                         [{k: s[k] for k in ('label','section_type','text')} for s in saved['sections']])
        source.write_text(exported, encoding='utf-8')
        same_id, created = db.import_file_deduplicated(source, import_aliases=self.aliases)
        self.assertEqual(same_id, hymn_id)
        self.assertFalse(created)

    def test_hymnal_zip_uses_localized_manifest_and_member_headers(self):
        package = self.root / 'russian.zip'
        with zipfile.ZipFile(package, 'w') as archive:
            archive.writestr('hymnal.md', 'Название: Сборник\nЯзык: Russian\nПрава: public-domain\n')
            archive.writestr('hymns/001.txt', RUSSIAN)
        db = HymnDatabase(self.root / 'zip.sqlite')
        imported, reused, errors, warnings = db.import_hymnal_zip(package, include_warnings=True, import_aliases=self.aliases)
        self.assertEqual(errors, [])
        self.assertEqual(len(imported), 1)
        hymn = db.get(imported[0])
        self.assertEqual(hymn['hymnal'], 'Сборник')
        self.assertEqual(hymn['number'], '42')
        self.assertEqual(hymn['sections'][0]['section_type'], 'verse')

    def test_aliases_are_independent_of_ui_and_old_pack_has_fallback(self):
        self.manager.set_locale('ru-RU')
        self.assertEqual(self.manager.hymn_import_aliases(), self.aliases)
        locale_dir = self.root / 'locales'; locale_dir.mkdir()
        for code in ('en-US', 'ru-RU'):
            payload = json.loads((ROOT / 'locales' / (code + '.json')).read_text())
            payload.pop('hymn_import', None)
            (locale_dir / (code + '.json')).write_text(json.dumps(payload), encoding='utf-8')
        manager = TranslationManager(locale_dir, 'en-US')
        self.assertEqual(parse_hymn_text(RUSSIAN, import_aliases=manager.hymn_import_aliases())['title'], 'Пример гимна')

    def test_unknown_ambiguous_and_english_redefinition_aliases(self):
        aliases = {'metadata': {'title': ['Одно'], 'author': ['Одно','Title']},
                   'sections': {'verse': ['Часть'], 'chorus': ['Часть']}}
        hymn = parse_hymn_text('Title: Safe\nОдно: Unknown\n# Часть\nLyrics', import_aliases=aliases)
        self.assertEqual(hymn['title'], 'Safe')
        self.assertEqual(hymn['author'], '')
        self.assertEqual(hymn['sections'][0]['section_type'], 'custom')
        self.assertEqual(section_type_from_label('Куплетный текст', import_aliases=self.aliases), 'custom')
        for name, expected in [('Вступление','intro'),('Бридж','bridge'),('Кода','ending')]:
            self.assertEqual(section_type_from_label(name, import_aliases=self.aliases), expected)


if __name__ == '__main__':
    unittest.main()
