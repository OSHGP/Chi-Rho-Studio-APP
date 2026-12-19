"""Exercise real image decoding, batch rollback, identity, and Guest metadata."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from PySide6.QtGui import QImage, QColor
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.image_collections import SCHEMA

class CollectionContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        image = QImage(32, 18, QImage.Format.Format_ARGB32); image.fill(QColor('blue'))
        image.save(str(self.root / '001.png'))
        self.manifest = {'schema': SCHEMA, 'format_version': 1, 'id': 'oshgp.autumn',
            'title': 'Autumn', 'version': '1.0.0', 'built_by': 'Chi Rho Studio Admin', 'items': []}
        for kind in ('Background', 'Card'):
            self.manifest['items'].append({'id': 'oshgp.' + kind.lower(), 'title': 'Harvest ' + kind,
                'type': kind, 'author': 'OSHGP', 'source': 'Chi Rho Studio DLC', 'image_file': '001.png',
                'description': 'Harvest', 'keywords': ['fall'], 'license': 'CC0', 'attribution': 'Artist'})
        self.manager = TemplateManager(self.root / 'installed', bundled_root=self.root / 'bundled')

    def archive(self, extra=None):
        path = self.root / 'collection.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(self.manifest))
            archive.write(self.root / '001.png', '001.png')
            if extra: archive.writestr(*extra)
        return path

    def test_install_skip_replace_and_guest(self):
        path = self.archive(); imported = self.manager.install_image_collection(path)
        self.assertEqual(len(imported), 2)
        self.assertEqual(imported[0]['name'], 'Harvest Background')
        self.assertFalse(imported[0]['enabled'])
        self.assertEqual((imported[0]['width'], imported[0]['height']), (32, 18))
        self.assertEqual(self.manager.install_image_collection(path), [])
        self.manager.update_component_metadata('background_image', 'oshgp.background', author='Local author', keywords=['local'])
        self.manager.update_scene_image('background_image', 'oshgp.background', enabled=True)
        self.manifest['items'][0]['title'] = 'Updated title'
        updated = self.manager.install_image_collection(self.archive(), replace_existing=True)
        self.assertEqual(updated[0]['author'], 'Local author'); self.assertEqual(updated[0]['keywords'], ['local'])
        self.assertTrue(updated[0]['enabled']); self.assertEqual(updated[0]['name'], 'Updated title')
        self.manager.update_scene_image('background_image', 'oshgp.background', name='Local title')
        self.manifest['items'][0]['title'] = 'Publisher title'
        updated = self.manager.install_image_collection(self.archive(), replace_existing=True)
        self.assertEqual(updated[0]['name'], 'Local title')
        raw = json.loads(self.manager.image_library_path.read_text())['items'][0]
        guest = self.manager._normalize_image_item_from_root(raw, self.manager.installed_root, 'guest')
        self.assertEqual(guest['content_source'], 'Chi Rho Studio DLC'); self.assertEqual(guest['license'], 'CC0')
        self.assertEqual(guest['source'], 'guest')

    def test_named_collection_extension_uses_same_validation_as_zip(self):
        legacy = self.archive()
        named = legacy.with_suffix('.chirho-bcc')
        named.write_bytes(legacy.read_bytes())
        self.assertEqual(len(self.manager.install_image_collection(named)), 2)
        self.assertEqual(self.manager.install_image_collection(legacy), [])
        unsafe = self.archive(('../escape.png', b'private'))
        named.write_bytes(unsafe.read_bytes())
        with self.assertRaises(ValueError):
            self.manager.install_image_collection(named)

    def test_invalid_batch_and_write_failure_leave_library_unchanged(self):
        for extra in [('../escape.png', b'private'), ('hidden.py', b'code')]:
            with self.assertRaises(ValueError): self.manager.install_image_collection(self.archive(extra))
            self.assertFalse(self.manager.image_library_path.exists())
        (self.root / '001.png').write_bytes(b'not an image')
        with self.assertRaises(ValueError): self.manager.install_image_collection(self.archive())
        self.setUp_image()
        with patch.object(self.manager, '_write_image_library', side_effect=OSError('disk full')):
            with self.assertRaises(OSError): self.manager.install_image_collection(self.archive())
        self.assertFalse(self.manager.image_library_path.exists())
        self.assertEqual(list(self.manager.image_assets_root.rglob('*.png')), [])

    def test_replacement_rollback_and_destination_escape(self):
        self.manager.install_image_collection(self.archive())
        before = self.manager.image_library_path.read_bytes()
        target = self.manager.installed_root / 'image_assets/background_image/oshgp.background.png'
        pixels = target.read_bytes()
        self.setUp_image()
        with patch.object(self.manager, '_write_image_library', side_effect=OSError('disk full')):
            with self.assertRaises(OSError): self.manager.install_image_collection(self.archive(), replace_existing=True)
        self.assertEqual(target.read_bytes(), pixels)
        self.assertEqual(self.manager.image_library_path.read_bytes(), before)
        target.unlink(); target.symlink_to(self.root / '001.png')
        with self.assertRaisesRegex(ValueError, 'destination'):
            self.manager.install_image_collection(self.archive(), replace_existing=True)

    def setUp_image(self):
        image = QImage(8, 8, QImage.Format.Format_ARGB32); image.fill(QColor('red'))
        image.save(str(self.root / '001.png'))

    def test_service_plan_round_trip_and_local_adoption(self):
        from chi_rho_studio.service_plans import save_service_plan, load_service_plan
        imported = self.manager.install_image_collection(self.archive())
        resources = {'images': [{'package_type': item['package_type'], 'id': item['id'],
                      'source_path': item['image_path'], 'record': item} for item in imported]}
        path = self.root / 'service.chirho'
        save_service_plan(path, name='Collection test', queue=[], app_version='test',
                          media_library=None, visual_resources=resources)
        portable = self.root / 'portable'
        loaded = load_service_plan(path, media_library=None, visual_assets_root=portable)
        self.assertEqual(loaded['visual_assets_root'], portable)
        destination = TemplateManager(self.root / 'other-library', bundled_root=self.root / 'bundled')
        adopted = destination.adopt_portable_visual_root(portable)
        self.assertEqual(adopted['imported'], 2); self.assertEqual(adopted['warnings'], [])
        record = destination.list_scene_images('background_image')[0]
        self.assertEqual(record['content_source'], 'Chi Rho Studio DLC')
        self.assertEqual(record['license'], 'CC0'); self.assertEqual(record['attribution'], 'Artist')
        self.assertEqual(record['name'], 'Harvest Background')

    def test_duplicate_ids_mismatch_and_symlinks(self):
        self.manifest['items'][1]['id'] = self.manifest['items'][0]['id']
        with self.assertRaises(ValueError): self.manager.inspect_image_collection(self.archive())
        self.manifest['items'].pop()
        self.manifest['items'][0]['image_file'] = '001.jpg'
        path = self.archive()
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(self.manifest))
            archive.write(self.root / '001.png', '001.jpg')
        with self.assertRaisesRegex(ValueError, 'extension'): self.manager.inspect_image_collection(path)

if __name__ == '__main__': unittest.main()
