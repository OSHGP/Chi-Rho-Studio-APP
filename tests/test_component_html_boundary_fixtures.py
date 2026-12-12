"""Exercise the exact manual import fixtures against the production installer."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.template_manager import TemplateManager

spec = importlib.util.spec_from_file_location("boundary_fixtures",
    ROOT / "manual-tests/html-css-boundary/make_packages.py")
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)


class BoundaryFixtureTests(unittest.TestCase):
    def test_baseline_installs_and_every_negative_leaves_library_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packages = fixtures.build(root / "archives")
            manager = TemplateManager(root / "installed", root / "bundled")
            manager.install(packages[0], expected_type="background")
            before = {p.relative_to(root / "installed").as_posix(): p.read_bytes()
                      for p in (root / "installed").rglob("*") if p.is_file()}
            for package in packages[1:]:
                with self.subTest(package=package.name):
                    with self.assertRaises(ValueError):
                        manager.install(package, expected_type="background")
                    after = {p.relative_to(root / "installed").as_posix(): p.read_bytes()
                             for p in (root / "installed").rglob("*") if p.is_file()}
                    self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
