from __future__ import annotations

from copy import deepcopy
import json
import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from chi_rho_studio.html_package_updates import HtmlPackageUpdate
from chi_rho_studio.html_scene_publish import bake_html_scene_media, html_scene_bake_status
from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError


TEXT = {'id': 'message', 'type': 'text', 'label': 'Message', 'default': 'Default'}


class PackageUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.library = MediaLibrary(self.root / 'media')
        self.counter = 0

    def archive(self, *, identity='example.announcements', version='2.0', controls=None, html='New'):
        self.counter += 1
        archive = self.root / f'package-{self.counter}.zip'
        manifest = dict(schema='chi-rho-studio.scene', version=1, package_version=version,
                        uses=[], controls=controls if controls is not None else [TEXT])
        if identity:
            manifest['package_id'] = identity
        with zipfile.ZipFile(archive, 'w') as output:
            output.writestr('index.html', '<!doctype html><html><body>' + html + '</body></html>')
            output.writestr('crs-scene.json', json.dumps(manifest))
        return archive

    def add(self, title='Pre Service', **kwargs):
        return self.library.import_html_package(self.archive(version='1.0', html='Old', **kwargs), title)

    def review(self, archive):
        session = HtmlPackageUpdate(self.library, archive)
        self.addCleanup(session.close)
        return session, session.candidates()

    def bytes(self, folder):
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}

    def test_select_one_copy_preserves_custom_values_title_and_other_copy(self):
        first = self.add(); second = self.add('Evening')
        self.library.update_html_scene_values(first['id'], {'message': 'Morning announcements'})
        self.library.update_html_scene_values(second['id'], {'message': 'Evening announcements'})
        before_second = self.library.get(second['id'])
        before_files = self.bytes(self.library.items_root / second['id'])
        session, candidates = self.review(self.archive())
        selected = next(c for c in candidates if c.item_id == first['id'])
        result = session.apply([selected])
        self.assertEqual(result['updated_ids'], [first['id']])
        self.assertFalse(result['failed'])
        restored = MediaLibrary(self.library.root)
        after = restored.get(first['id'])
        self.assertEqual(after['title'], 'Pre Service')
        self.assertEqual(after['crs_scene_values']['message'], 'Morning announcements')
        self.assertEqual(after['html_package_version'], '2.0')
        self.assertEqual(restored.get(second['id']), before_second)
        self.assertEqual(self.bytes(self.library.items_root / second['id']), before_files)

    def test_legacy_requires_explicit_association_and_different_origins_are_excluded(self):
        legacy = self.add(identity=None)
        self.add('Other', identity='other.package')
        session, candidates = self.review(self.archive())
        self.assertEqual([c.item_id for c in candidates], [legacy['id']])
        self.assertTrue(candidates[0].association_required)
        with self.assertRaisesRegex(MediaLibraryError, 'Explicitly confirm'):
            session.apply(candidates)
        result = session.apply(candidates, allow_association=True)
        self.assertEqual(result['updated_ids'], [legacy['id']])
        self.assertEqual(self.library.get(legacy['id'])['package_origin']['source_id'], session.source_id)

    def test_cancel_review_has_no_library_or_file_changes(self):
        self.add(identity=None)
        before = self.bytes(self.library.root)
        session, _ = self.review(self.archive())
        session.close()
        self.assertEqual(self.bytes(self.library.root), before)

    def test_incompatible_saved_value_requires_consent_and_uses_new_default(self):
        choice = dict(id='choice', type='choice', label='Choice', options=['a', 'b'], default='a')
        item = self.add(controls=[TEXT, choice])
        self.library.update_html_scene_values(item['id'], {'message': 'Preserve', 'choice': 'b'})
        incoming = dict(choice, options=['a'], default='a')
        session, candidates = self.review(self.archive(controls=[TEXT, incoming]))
        self.assertTrue(candidates[0].warnings)
        with self.assertRaisesRegex(MediaLibraryError, 'setting resets'):
            session.apply(candidates)
        session.apply(candidates, allow_resets=True)
        values = self.library.get(item['id'])['crs_scene_values']
        self.assertEqual(values['message'], 'Preserve')
        self.assertEqual(values['choice'], 'a')

    def test_repeatable_keeps_compatible_row_fields_and_reports_removed_fields(self):
        rows = dict(id='slides', type='repeatable', label='Slides', min_items=0, max_items=10,
                    controls=[TEXT, dict(TEXT, id='old')], default=[])
        item = self.add(controls=[rows])
        self.library.update_html_scene_values(item['id'], {'slides': [{'message': 'Keep', 'old': 'Remove'}]})
        session, candidates = self.review(self.archive(controls=[dict(rows, controls=[TEXT])]))
        self.assertIn('slides[1].old', '\n'.join(candidates[0].warnings))
        session.apply(candidates, allow_resets=True)
        self.assertEqual(self.library.get(item['id'])['crs_scene_values']['slides'][0]['message'], 'Keep')
        self.assertNotIn('old', self.library.get(item['id'])['crs_scene_values']['slides'][0])

    def test_changed_review_snapshot_refuses_before_any_update(self):
        first = self.add(); second = self.add('Evening')
        session, candidates = self.review(self.archive())
        before = self.bytes(self.library.items_root / first['id'])
        self.library.rename(second['id'], 'Changed after review')
        with self.assertRaisesRegex(MediaLibraryError, 'changed after review'):
            session.apply(candidates)
        self.assertEqual(self.bytes(self.library.items_root / first['id']), before)

    def test_external_source_edit_and_modified_candidate_refuse(self):
        item = self.add()
        session, candidates = self.review(self.archive())
        changed = deepcopy(candidates[0]); changed.after['title'] = 'Not reviewed'
        with self.assertRaisesRegex(MediaLibraryError, 'reviewed installed-copy snapshot'):
            session.apply([changed])
        self.library.source_path(item).write_text('External edit')
        with self.assertRaisesRegex(MediaLibraryError, 'changed after review'):
            session.apply(candidates)

    def test_failed_index_write_rolls_back_files_memory_and_index(self):
        self.add()
        session, candidates = self.review(self.archive())
        before_files = self.bytes(self.library.root)
        before_index = self.library._payload()
        with patch.object(self.library, 'save', side_effect=OSError('index disk full')):
            result = session.apply(candidates)
        self.assertTrue(result['failed'])
        self.assertFalse(result['updated'])
        self.assertEqual(self.bytes(self.library.root), before_files)
        self.assertEqual(self.library._payload(), before_index)

    def test_partial_failure_keeps_successful_copy_and_reports_failed_copy(self):
        first = self.add(); second = self.add('Evening')
        session, candidates = self.review(self.archive())
        real_save = self.library.save
        calls = 0
        def save():
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('second write failed')
            real_save()
        with patch.object(self.library, 'save', side_effect=save):
            result = session.apply(candidates)
        self.assertEqual(len(result['updated']), 1)
        self.assertEqual(len(result['failed']), 1)
        versions = [self.library.get(i['id'])['html_package_version'] for i in (first, second)]
        self.assertCountEqual(versions, ['1.0', '2.0'])
        self.assertEqual(MediaLibrary(self.library.root)._payload(), self.library._payload())

    def test_existing_baked_output_is_unchanged_and_source_becomes_stale(self):
        source = self.add()
        baked = bake_html_scene_media(self.library, source['id'], user_assets_dir=self.library.root)
        baked_id = baked['id']
        before_record = self.library.get(baked_id)
        baked_folder = self.library.items_root / baked_id
        before_files = self.bytes(baked_folder)
        self.assertEqual(html_scene_bake_status(self.library, baked_id, user_assets_dir=self.library.root), 'current')
        session, candidates = self.review(self.archive())
        self.assertEqual(len(candidates), 1)
        session.apply(candidates)
        self.assertEqual(self.library.get(baked_id), before_record)
        self.assertEqual(self.bytes(baked_folder), before_files)
        self.assertEqual(self.library.get(source['id'])['crs_scene_baked_media_id'], baked_id)
        self.assertEqual(html_scene_bake_status(self.library, baked_id, user_assets_dir=self.library.root), 'stale')

    def test_selected_image_and_audio_remain_owned_by_the_same_copy(self):
        controls = [dict(id='image', type='image', label='Image'),
                    dict(id='music', type='audio', label='Music')]
        item = self.add(controls=controls)
        image = self.root / 'image.png'
        image.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aN1sAAAAASUVORK5CYII='))
        audio = self.root / 'music.wav'
        import wave
        with wave.open(str(audio), 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(8000)
            output.writeframes(b'\x00\x00' * 80)
        image_value = self.library.install_html_scene_image_asset(item['id'], image)
        audio_value = self.library.install_html_scene_audio_asset(item['id'], audio)
        values = {'image': image_value, 'music': audio_value}
        self.library.update_html_scene_values(item['id'], values)
        asset_files = self.bytes(self.library.root / 'html-scene-assets')
        session, candidates = self.review(self.archive(controls=controls))
        self.assertFalse(candidates[0].warnings)
        session.apply(candidates)
        self.assertEqual(self.library.get(item['id'])['crs_scene_values'], values)
        self.assertEqual(self.bytes(self.library.root / 'html-scene-assets'), asset_files)

    def test_incoming_without_id_or_unsafe_resource_is_rejected(self):
        with self.assertRaisesRegex(MediaLibraryError, 'stable package_id'):
            self.review(self.archive(identity=None))
        archive = self.archive()
        with zipfile.ZipFile(archive, 'a') as output:
            output.writestr('escape.html', '<script src="https://example.invalid/a.js"></script>')
        with self.assertRaises(MediaLibraryError):
            self.review(archive)


if __name__ == '__main__':
    unittest.main()
