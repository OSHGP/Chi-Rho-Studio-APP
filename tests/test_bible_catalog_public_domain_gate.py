import importlib.util
import sys
import types
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
package_name = 'crs_bible_catalog_gate_test'
package = types.ModuleType(package_name)
package.__path__ = [str(ROOT / 'chi_rho_studio')]
package.__version__ = '0.15.1jp'
sys.modules[package_name] = package
spec = importlib.util.spec_from_file_location(
    f'{package_name}.bible_catalog', ROOT / 'chi_rho_studio/bible_catalog.py'
)
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)


class BibleCatalogPublicDomainGateTests(unittest.TestCase):
    def entry(self, status, license='Public domain', **changes):
        return {
            'rights_status': status, 'license': license,
            'downloadable': True,
            'download_url': 'https://ebible.org/Scriptures/example_usfm.zip',
            **changes,
        }

    def test_only_approved_public_domain_entries_are_eligible(self):
        allowed = catalog.catalog_entry_auto_download_allowed
        self.assertTrue(allowed(self.entry('public_domain')))
        self.assertTrue(allowed(self.entry('public_domain_with_regional_note')))
        self.assertTrue(allowed(self.entry('reviewed_redistributable')))
        self.assertFalse(allowed(self.entry('unknown')))
        self.assertFalse(allowed(self.entry('reviewed_redistributable', 'CC BY 4.0')))
        self.assertFalse(allowed(self.entry('public_domain', 'Not public domain')))
        self.assertFalse(allowed(self.entry('public_domain', downloadable=False)))
        self.assertFalse(allowed(self.entry('public_domain', download_url='')))

    def test_unreviewed_license_claim_does_not_promote_status(self):
        normalize = catalog.normalized_catalog_rights_status
        self.assertEqual(normalize('unknown', 'Public domain'), 'unknown')
        self.assertEqual(
            normalize('reviewed_redistributable', 'Public domain in the United States'),
            'public_domain_with_regional_note',
        )
        self.assertEqual(normalize('public_domain', 'Not public domain'), 'unknown')

    def test_settings_and_install_action_use_the_same_gate(self):
        source = (ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8')
        self.assertIn(
            'self.catalog_install_button.setEnabled(catalog_entry_auto_download_allowed(entry))',
            source,
        )
        start = source.index('    def install_catalog_bible(')
        end = source.index('    def import_manual_bible(', start)
        install = source[start:end]
        self.assertIn('if not catalog_entry_auto_download_allowed(entry):', install)
        self.assertLess(
            install.index('if not catalog_entry_auto_download_allowed(entry):'),
            install.index('target_database = self._bible_install_database()'),
        )


if __name__ == '__main__':
    unittest.main()
