"""Pinned shared license inventory in the source and frozen distribution."""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('shared_license_payload', ROOT / 'packaging/shared_license_payload.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SharedLicensePayloadTests(unittest.TestCase):
    def test_actual_repository_inventory_and_original_hashes(self):
        entries = module.shared_license_data(ROOT)
        names = [(folder / original.name).as_posix() for original, folder in entries[1:]]
        self.assertIn('project_licenses/FFmpeg/COPYING.LGPLv2.1', names)
        self.assertIn('project_licenses/CEF/LICENSE-CEF.txt', names)
        self.assertIn('project_licenses/PROJECT_ACKNOWLEDGMENTS.md', names)
        self.assertIn((ROOT / 'examples/MATERIALS-PERMISSIONS.md',
                       Path('project_licenses/examples')), entries)
        self.assertEqual(len(names), len(set(names)))
        for name in (
            'CPython/LICENSE-3.12.10.txt',
            'PyInstaller/COPYING-6.22.3.txt',
            'QRCode/LICENSE-8.2.txt',
            'InnoSetup/LICENSE-7.1.1.txt',
        ):
            self.assertIn('project_licenses/' + name, names)
        self.assertEqual(len(names), 25)

    def test_exact_frozen_copy_and_rejected_alterations(self):
        entries = module.shared_license_data(ROOT)
        with tempfile.TemporaryDirectory() as directory:
            internal = Path(directory) / '_internal'
            for original, folder in entries:
                destination = internal / folder / original.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, destination)
            module.verify_shared_license_payload(ROOT, internal)
            for name in ('CEF/LICENSE-CEF.txt', 'examples/MATERIALS-PERMISSIONS.md'):
                with self.subTest(name=name):
                    target = internal / 'project_licenses' / name
                    previous = target.read_bytes()
                    target.write_bytes(b'changed')
                    with self.assertRaisesRegex(ValueError, 'Shared license payload changed'):
                        module.verify_shared_license_payload(ROOT, internal)
                    target.write_bytes(previous)
            extra = internal / 'project_licenses/unknown.txt'
            extra.write_text('extra', encoding='utf-8')
            with self.assertRaises(ValueError):
                module.verify_shared_license_payload(ROOT, internal)

    def test_missing_and_linked_source_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = root / 'packaging/release_licenses'
            shared.mkdir(parents=True)
            original = shared / 'LICENSE.txt'
            original.write_text('terms', encoding='utf-8')
            index = shared / 'SHARED_DOCUMENTS.json'
            index.write_text(json.dumps({'schema': 1, 'documents': [
                {'path': 'LICENSE.txt', 'sha256': '0' * 64}]}), encoding='utf-8')
            with self.assertRaises(ValueError):
                module.shared_license_data(root)
            original.unlink()
            original.symlink_to(ROOT / 'LICENSE')
            with self.assertRaises(ValueError):
                module.shared_license_data(root)


if __name__ == '__main__':
    unittest.main()
