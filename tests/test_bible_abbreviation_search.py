"""Language separators affect catalog search, not Bible resource identity."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chi_rho_studio.bible_catalog import catalog_entry_matches_search
from chi_rho_studio.database import BibleDatabase


class AbbreviationSearchTests(unittest.TestCase):
    def entry(self, abbreviation):
        return dict(id='hebwlc', name='Westminster Leningrad Codex',
                    edition='WLC', abbreviation=abbreviation,
                    language='Hebrew', language_code='heb',
                    download_url='https://example.invalid/private-download-token',
                    license='rights-only-token')

    def test_legacy_and_new_catalog_both_accept_old_and_new_search(self):
        for abbreviation in ['HEBWLC', 'HEB-WLC']:
            entry = self.entry(abbreviation)
            original = copy.deepcopy(entry)
            for query in ['HEBWLC', 'HEB-WLC', 'heb-wlc', 'WLC',
                          'Westminster HEB-WLC', 'HEBWLC Codex', 'HEB WLC']:
                with self.subTest(abbreviation=abbreviation, query=query):
                    self.assertTrue(catalog_entry_matches_search(entry, query))
            self.assertEqual(entry, original)

    def test_english_greek_russian_separators_and_multiple_hyphens(self):
        for old, new in [('ENGDBY', 'ENG-DBY'), ('GRCTR', 'GRC-TR'),
                         ('RUSSYN', 'RUS-SYN'), ('ENGUKLXX2012', 'ENG-UK-LXX2012')]:
            for stored, query in [(old, new), (new, old)]:
                with self.subTest(stored=stored, query=query):
                    self.assertTrue(catalog_entry_matches_search(
                        dict(id='resource', name='Bible', abbreviation=stored), query))

    def test_search_stays_limited_to_identity_and_edition(self):
        entry = self.entry('HEB-WLC')
        for query in ['missing HEB-WLC', 'HEB-TR', 'HEB_WLC',
                      'private-download-token', 'rights-only-token', 'Hebrew']:
            with self.subTest(query=query):
                self.assertFalse(catalog_entry_matches_search(entry, query))
        self.assertFalse(catalog_entry_matches_search(dict(name='Alpha Beta', abbreviation='AB'), 'Alpha-Beta'))

    def test_existing_unicode_and_blank_query_behavior(self):
        entry = dict(name='Français Straße', abbreviation='KJV', id='resource')
        for query in ['', '  ', 'francais', 'STRASSE', 'francais KJV']:
            with self.subTest(query=query):
                self.assertTrue(catalog_entry_matches_search(entry, query))
        self.assertFalse(catalog_entry_matches_search(entry, 'ASV'))


class BibleIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.path = Path(self.temporary.name) / 'bibles.sqlite'
        self.db = BibleDatabase(self.path)
        self.metadata = dict(abbreviation='HEBWLC', name='Westminster Leningrad Codex',
                             language='Hebrew', language_code='heb', source_id='hebwlc',
                             source_format='USFM', package_checksum='a' * 64,
                             direction='rtl')
        self.rows = [('GEN', 'Genesis', 1, 1, 1, '1', 'Test Scripture text', 1)]
        self.db.replace_translation(self.metadata, self.rows)

    def tearDown(self):
        self.temporary.cleanup()

    def test_catalog_label_change_still_recognizes_same_installed_resource(self):
        before = self.db.translation_by_abbreviation('HEBWLC')
        incoming = dict(self.metadata, abbreviation='HEB-WLC')
        conflict = self.db.find_install_conflict(incoming, incoming['package_checksum'])
        self.assertEqual(conflict['kind'], 'exact')
        self.assertEqual(conflict['translation']['id'], before['id'])
        self.assertEqual(self.db.installed_catalog_entry_ids([
            dict(id='hebwlc', abbreviation='HEB-WLC', name=self.metadata['name'],
                 language='Hebrew')]), {'hebwlc'})
        self.assertEqual(self.db.translation_by_abbreviation('HEBWLC'), before)

    def test_existing_details_rename_preserves_ids_verses_and_fingerprint(self):
        before = self.db.translation_summary(self.db.translation_id('HEBWLC'))
        self.db.update_translation_display_identity(before['id'], name=before['name'], abbreviation='HEB-WLC')
        after = BibleDatabase(self.path).translation_summary(before['id'])
        for field in ['id', 'source_id', 'content_fingerprint', 'package_checksum', 'verse_count', 'book_count']:
            with self.subTest(field=field):
                self.assertEqual(after[field], before[field])
        self.assertEqual(after['abbreviation'], 'HEB-WLC')

    def test_changed_package_checksum_still_requires_conflict_review(self):
        incoming = dict(self.metadata, abbreviation='HEB-WLC', package_checksum='b' * 64)
        conflict = self.db.find_install_conflict(incoming, incoming['package_checksum'])
        self.assertEqual(conflict['kind'], 'abbreviation_conflict')
        self.assertEqual(conflict['matched_by'], 'source_id_checksum')


if __name__ == '__main__':
    unittest.main()
