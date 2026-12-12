"""Real backend ZIP/storage checks; no GUI or playback claims."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from chi_rho_studio.html_scene_manifest import load_html_scene_manifest, HtmlSceneManifestError
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.package_origin import make_package_origin, package_source_key
from chi_rho_studio.package_storage import staged_package_directory
from chi_rho_studio.template_manager import TemplateManager


class CopyFoundationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manager = TemplateManager(self.root / 'installed', self.root / 'bundled')

    def component_zip(self, kind='background', version='1.0', **extra):
        manifest = dict(format_version=1, package_type=kind, id='example.decoration',
                        name='Source name', version=version, render_mode='html_css', stylesheet='style.css')
        manifest.update(extra)
        path = self.root / 'decoration.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(manifest))
            archive.writestr('style.css', 'body { color: red; }')
        return path

    def html_zip(self, **extra):
        manifest = dict(schema='chi-rho-studio.scene', version=1, uses=[], controls=[],
                        package_version='1.0', package_id='example.announcements')
        manifest.update(extra)
        path = self.root / 'announcements.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('index.html', '<!doctype html><title>Local scene</title>')
            archive.writestr('crs-scene.json', json.dumps(manifest))
        return path

    def test_component_copies_retain_source_identity_after_reload(self):
        for kind in ('background', 'card'):
            with self.subTest(kind=kind):
                archive = self.component_zip(kind)
                first = self.manager.install(archive)
                second = self.manager.install(archive, component_id_override='local.copy')
                self.assertNotEqual(first['id'], second['id'])
                self.assertEqual(first['package_origin'], second['package_origin'])
                self.assertEqual(second['package_origin']['source_id'], 'example.decoration')
                manager = TemplateManager(self.root / 'installed', self.root / 'bundled')
                self.assertEqual(manager._get(kind, 'local.copy')['package_origin'], first['package_origin'])

    def test_incoming_host_metadata_cannot_override_origin(self):
        spoof = make_package_origin('background', 'other.publisher', '99', 'Other')
        item = self.manager.install(self.component_zip(_crs_package_origin=spoof))
        self.assertEqual(item['package_origin']['source_id'], 'example.decoration')

    def test_component_replacement_keeps_other_copy_unchanged(self):
        archive = self.component_zip()
        original = self.manager.install(archive)
        self.manager.install(archive, component_id_override='local.copy')
        untouched = (self.root / 'installed/backgrounds/example.decoration/manifest.json').read_bytes()
        updated = self.manager.install(self.component_zip(version='2.0'), component_id_override='local.copy', replace=True)
        self.assertEqual(updated['package_origin']['version'], '2.0')
        self.assertEqual(updated['id'], 'local.copy')
        self.assertEqual((self.root / 'installed/backgrounds/example.decoration/manifest.json').read_bytes(), untouched)
        self.assertEqual(original['version'], '1.0')

    def test_failed_component_staging_preserves_previous_bytes(self):
        archive = self.component_zip()
        self.manager.install(archive)
        target = self.root / 'installed/backgrounds/example.decoration'
        old = {p.name: p.read_bytes() for p in target.iterdir()}
        with patch('chi_rho_studio.template_manager.shutil.copytree', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.manager.install(archive, replace=True)
        self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, old)
        self.assertEqual(list(target.parent.glob('.*.install-*')), [])

    def test_legacy_component_does_not_guess_an_origin(self):
        self.manager.install(self.component_zip(), component_id_override='old.copy')
        path = self.root / 'installed/backgrounds/old.copy/manifest.json'
        manifest = json.loads(path.read_text()); manifest.pop('_crs_package_origin')
        path.write_text(json.dumps(manifest))
        self.assertNotIn('package_origin', self.manager.get_background('old.copy'))

    def test_html_imports_have_independent_folders_values_and_saved_origin(self):
        library = MediaLibrary(self.root / 'media')
        archive = self.html_zip(controls=[{'id': 'message', 'type': 'text', 'label': 'Message', 'default': 'Default'}])
        first = library.import_html_package(archive, 'Pre Service')
        second = library.import_html_package(archive, 'Evening')
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['source']['root'], second['source']['root'])
        self.assertEqual(package_source_key(first['package_origin'], kind='html'), ('html', 'example.announcements'))
        library.update_html_scene_values(first['id'], {'message': 'Morning'})
        library = MediaLibrary(self.root / 'media')
        self.assertEqual(library.get(first['id'])['crs_scene_values']['message'], 'Morning')
        self.assertNotEqual(library.get(second['id']).get('crs_scene_values', {}).get('message'), 'Morning')
        self.assertEqual(library.get(second['id'])['package_origin']['source_id'], 'example.announcements')

    def test_old_html_without_declared_id_keeps_legacy_behavior(self):
        path = self.root / 'plain'; path.mkdir()
        entry = path / 'index.html'; entry.write_text('<title>Old HTML</title>')
        library = MediaLibrary(self.root / 'media')
        first = library.import_html(entry); second = library.import_html(entry)
        self.assertNotIn('package_origin', first)
        self.assertNotEqual(first['id'], second['id'])

    def test_failed_new_html_save_clears_memory_and_files(self):
        library = MediaLibrary(self.root / 'media')
        before = library._payload()
        with patch.object(library, 'save', side_effect=OSError('index write failed')):
            with self.assertRaises(OSError):
                library.import_html_package(self.html_zip())
        self.assertEqual(library._payload(), before)
        self.assertEqual(list(library.items_root.iterdir()), [])

    def test_source_id_validation_and_legacy_manifest(self):
        root = self.root / 'scene'; root.mkdir()
        path = root / 'crs-scene.json'
        raw = dict(schema='chi-rho-studio.scene', version=1, uses=[], controls=[])
        path.write_text(json.dumps(raw))
        self.assertNotIn('package_id', load_html_scene_manifest(root))
        for invalid in ('', '../escape', 'Uppercase.ID', 4, 'a'*129):
            with self.subTest(invalid=invalid):
                path.write_text(json.dumps(dict(raw, package_id=invalid)))
                with self.assertRaises(HtmlSceneManifestError):
                    load_html_scene_manifest(root)


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name); self.target = self.root / 'package'
        self.target.mkdir(); (self.target / 'old').write_text('previous bytes')

    def test_body_failure_and_cancel_leave_old_package(self):
        for error in (ValueError('validation'), KeyboardInterrupt()):
            with self.subTest(error=type(error).__name__):
                with self.assertRaises(type(error)):
                    with staged_package_directory(self.target, replace=True) as staging:
                        (staging / 'new').write_text('new bytes')
                        raise error
                self.assertEqual((self.target / 'old').read_text(), 'previous bytes')

    def test_commit_failure_restores_previous_directory(self):
        real_replace = Path.replace
        def fail_new(path, destination):
            if path.name == 'new':
                raise OSError('rename failed')
            return real_replace(path, destination)
        with patch.object(Path, 'replace', fail_new):
            with self.assertRaises(OSError):
                with staged_package_directory(self.target, replace=True):
                    pass
        self.assertEqual((self.target / 'old').read_text(), 'previous bytes')
        self.assertEqual(list(self.root.glob('.*.install-*')), [])

    def test_failed_rollback_retains_original_backup_for_recovery(self):
        real_replace = Path.replace
        def fail_new_and_restore(path, destination):
            if path.name in ('new', 'previous'):
                raise OSError('rename failed')
            return real_replace(path, destination)
        with patch.object(Path, 'replace', fail_new_and_restore):
            with self.assertRaisesRegex(OSError, 'previous package retained'):
                with staged_package_directory(self.target, replace=True):
                    pass
        backups = list(self.root.glob('.*.install-*/previous/old'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), 'previous bytes')

    def test_existing_symlink_target_is_rejected(self):
        link = self.root / 'link'; link.symlink_to(self.target, target_is_directory=True)
        with self.assertRaises(ValueError):
            with staged_package_directory(link, replace=True):
                pass
        self.assertEqual((self.target / 'old').read_text(), 'previous bytes')

    def test_no_replace_does_not_touch_existing_package(self):
        with self.assertRaises(FileExistsError):
            with staged_package_directory(self.target):
                pass
        self.assertEqual((self.target / 'old').read_text(), 'previous bytes')

    def test_success_replaces_complete_tree_and_cleans_backup(self):
        with staged_package_directory(self.target, replace=True) as staging:
            (staging / 'new').write_text('new bytes')
        self.assertFalse((self.target / 'old').exists())
        self.assertEqual((self.target / 'new').read_text(), 'new bytes')
        self.assertEqual(list(self.root.glob('.*.install-*')), [])


if __name__ == '__main__':
    unittest.main()
