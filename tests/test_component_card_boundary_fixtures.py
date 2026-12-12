"""The valid Card fixture installs; every deliberate resource escape is rejected."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('card_boundary_packages',
    ROOT / 'manual-tests/html-css-card-boundary/make_packages.py')
FIXTURES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURES)


class CardBoundaryFixtures(unittest.TestCase):
    def test_baseline_installs_and_six_invalid_packages_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = TemplateManager(root / 'components', root / 'bundled')
            packages = FIXTURES.build(root / 'packages')
            self.assertEqual(len(packages), 7)
            for index, package in enumerate(packages):
                with self.subTest(package=package.name):
                    if index == 0:
                        result = manager.install(package, 'card')
                        self.assertEqual(result['id'], 'oshgp.card-css.boundary-baseline')
                        self.assertIn('/component-html/', manager.component_urls('card', result['id'])['script_url'])
                    else:
                        with self.assertRaises(ValueError):
                            manager.install(package, 'card')
            installed = list((root / 'components/cards').glob('*/manifest.json'))
            self.assertEqual(len(installed), 1)


if __name__ == '__main__':
    unittest.main()
