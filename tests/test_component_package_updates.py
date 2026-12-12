"""Real ZIP/storage/update checks using isolated temporary workspaces."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from chi_rho_studio.component_package_updates import ComponentPackageUpdate, tree_checksum
from chi_rho_studio.template_manager import TemplateManager, ID_RE


class ComponentUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TemplateManager(self.root/'installed', self.root/'bundled')

    def archive(self, kind='background', version='1', source='example.rain', worker=False, **changes):
        manifest = dict(format_version=1, package_type=kind, id=source, name='Published source',
                        author='Publisher', version=version, render_mode='html_css', stylesheet='style.css',
                        capabilities=dict(animation=True, static_mode=True, intensity=True,
                            speed=True, motion_modes=['scroll'], directions=['up_to_down'], angle_max=35),
                        visual_defaults=dict(intensity=25, motion_speed=40))
        if worker:
            manifest.pop('render_mode'); manifest.pop('stylesheet'); manifest['worker_script']='worker.js'
        manifest.update(changes)
        path = self.root/(kind+'-'+version+'.zip')
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('manifest.json',json.dumps(manifest))
            z.writestr('worker.js' if worker else 'style.css',
                'self.onmessage = () => {};' if worker else '.decoration { color: var(--crs-primary); }')
            z.writestr('asset.png',b'owned package asset '+version.encode())
        return path

    def session(self, archive):
        value=ComponentPackageUpdate(self.manager, archive)
        self.addCleanup(value.close)
        return value

    def target(self, item, kind='background'):
        return self.manager._type_root(kind)/item['id']

    def test_named_copies_have_generated_ids_stable_origin_and_separate_settings(self):
        archive=self.archive(source='x'*64)
        first=self.manager.install(archive,install_copy=True,display_name='North')
        second=self.manager.install(archive,install_copy=True,display_name='South')
        self.assertNotEqual(first['id'],second['id'])
        self.assertTrue(ID_RE.fullmatch(first['id']))
        self.assertLessEqual(len(first['id']),64)
        self.assertEqual(first['package_origin'],second['package_origin'])
        self.assertEqual(first['package_origin']['name'],'Published source')
        self.manager.update_component_visual_defaults('background',first['id'],dict(intensity=12))
        reloaded=TemplateManager(self.root/'installed',self.root/'bundled')
        self.assertEqual(reloaded.get_background(first['id'])['name'],'North')
        self.assertEqual(reloaded.get_background(first['id'])['visual_defaults']['intensity'],12)
        self.assertEqual(reloaded.get_background(second['id'])['visual_defaults']['intensity'],25)
        self.assertNotEqual(self.manager.component_urls('background',first['id'])['script_url'],
                            self.manager.component_urls('background',second['id'])['script_url'])

    def test_update_only_selected_copy_preserves_title_metadata_defaults_and_other_bytes(self):
        for kind in ('background','card'):
            archive=self.archive(kind)
            first=self.manager.install(archive,install_copy=True,display_name='Morning '+kind)
            second=self.manager.install(archive,install_copy=True,display_name='Evening '+kind)
            self.manager.update_component_metadata(kind,first['id'],author='Local credit',description='My description',enabled=False,keywords=['Sunday'])
            self.manager.update_component_visual_defaults(kind,first['id'],dict(intensity=13,motion_speed=79,blur=22,frost=33))
            before=self.manager._get(kind,first['id']); other=tree_checksum(self.target(second,kind))
            session=self.session(self.archive(kind,'2',visual_defaults=dict(intensity=90,motion_speed=95)))
            candidates=session.candidates(); chosen=next(c for c in candidates if c.item_id==first['id'])
            result=session.apply([chosen],allow_resets=True)
            self.assertEqual(result['updated_ids'],[first['id']])
            now=self.manager._get(kind,first['id'])
            for key in ('name','author','description','keywords','enabled','visual_defaults'):
                self.assertEqual(now[key],before[key],key)
            self.assertEqual(now['version'],'2')
            self.assertEqual(now['package_origin']['source_id'],'example.rain')
            self.assertEqual(tree_checksum(self.target(second,kind)),other)
            reloaded=TemplateManager(self.root/'installed',self.root/'bundled')
            self.assertEqual(reloaded._get(kind,first['id'])['version'],'2')
            self.assertEqual(reloaded._get(kind,second['id'])['version'],'1')

    def test_capability_changes_require_reviewed_reset_consent(self):
        item=self.manager.install(self.archive())
        self.manager.update_component_visual_defaults('background',item['id'],dict(motion_angle=30))
        session=self.session(self.archive(version='2',capabilities=dict(animation=False,angle_max=5)))
        candidate=session.candidates()[0]
        self.assertTrue(candidate.warnings)
        old=tree_checksum(self.target(item))
        with self.assertRaises(ValueError):session.apply([candidate])
        self.assertEqual(tree_checksum(self.target(item)),old)
        self.assertEqual(session.apply([candidate],allow_resets=True)['updated_ids'],[item['id']])
        self.assertEqual(self.manager.get_background(item['id'])['visual_defaults']['motion_angle'],5)

    def test_legacy_association_is_explicit_and_other_origins_excluded(self):
        item=self.manager.install(self.archive())
        self.manager.install(self.archive(source='other.rain'),install_copy=True,display_name='Other source')
        path=self.target(item)/'manifest.json';data=json.loads(path.read_text());data.pop('_crs_package_origin');path.write_text(json.dumps(data))
        session=self.session(self.archive(version='2'));candidates=session.candidates()
        self.assertEqual(len(candidates),1);self.assertTrue(candidates[0].association_required)
        with self.assertRaises(ValueError):session.apply(candidates)
        session.apply(candidates,allow_association=True)
        self.assertEqual(self.manager.get_background(item['id'])['package_origin']['source_id'],'example.rain')

    def test_reviewed_source_and_metadata_changes_refuse_before_any_update(self):
        item=self.manager.install(self.archive())
        for change in ('source','metadata','incoming','candidate'):
            with self.subTest(change=change):
                session=self.session(self.archive(version='2'));candidate=session.candidates()[0]
                if change=='source':(self.target(item)/'asset.png').write_bytes(b'edited')
                elif change=='metadata':self.manager.update_component_metadata('background',item['id'],name='New local name')
                elif change=='incoming':(session.root/'asset.png').write_bytes(b'edited incoming')
                else:candidate.after['visual_defaults']['intensity']=99
                before=tree_checksum(self.target(item))
                with self.assertRaises(ValueError):session.apply([candidate],allow_resets=True)
                self.assertEqual(tree_checksum(self.target(item)),before)

    def test_metadata_failure_after_write_restores_previous_files_and_metadata(self):
        item=self.manager.install(self.archive(),display_name='Keep me')
        before=tree_checksum(self.target(item));metadata=self.manager.library_metadata_path.read_bytes()
        session=self.session(self.archive(version='2'));candidate=session.candidates()[0]
        write=self.manager._write_library_metadata
        def fail(payload):write(payload);raise OSError('injected failure after write')
        with patch.object(self.manager,'_write_library_metadata',side_effect=fail):
            result=session.apply([candidate])
        self.assertEqual(result['updated_ids'],[]);self.assertEqual(len(result['failed']),1)
        self.assertEqual(tree_checksum(self.target(item)),before)
        self.assertEqual(self.manager.library_metadata_path.read_bytes(),metadata)

    def test_partial_failure_keeps_success_and_preserves_failed_copy(self):
        first=self.manager.install(self.archive(),install_copy=True,display_name='One')
        second=self.manager.install(self.archive(),install_copy=True,display_name='Two')
        second_before=tree_checksum(self.target(second));session=self.session(self.archive(version='2'))
        candidates={c.item_id:c for c in session.candidates()};write=self.manager._write_library_metadata;calls=0
        def fail_second(payload):
            nonlocal calls
            calls+=1
            if calls==2:raise OSError('second failed')
            write(payload)
        with patch.object(self.manager,'_write_library_metadata',side_effect=fail_second):
            result=session.apply([candidates[first['id']],candidates[second['id']]])
        self.assertEqual(result['updated_ids'],[first['id']]);self.assertEqual(len(result['failed']),1)
        self.assertEqual(tree_checksum(self.target(second)),second_before)

    def test_failed_named_copy_rolls_back_new_folder_and_metadata(self):
        archive=self.archive();before=list(self.manager.backgrounds_root.iterdir())
        with patch.object(self.manager,'_write_library_metadata',side_effect=OSError('not writable')):
            with self.assertRaises(OSError):self.manager.install(archive,install_copy=True,display_name='New copy')
        self.assertEqual(list(self.manager.backgrounds_root.iterdir()),before)
        self.assertFalse(self.manager.library_metadata_path.exists())
        with self.assertRaises(ValueError):self.manager.install(archive,install_copy=True,display_name=' ')

    def test_guest_mode_cannot_install_copies_or_review_or_apply_host_updates(self):
        item=self.manager.install(self.archive());session=self.session(self.archive(version='2'));candidate=session.candidates()[0]
        self.manager.set_guest_root(self.root/'guest')
        with self.assertRaises(ValueError):ComponentPackageUpdate(self.manager,self.archive(version='2'))
        with self.assertRaises(ValueError):session.apply([candidate])
        with self.assertRaises(ValueError):self.manager.install(self.archive(),install_copy=True,display_name='Blocked')
        self.assertEqual(self.manager._read_manifest(self.target(item)/'manifest.json','background',built_in=False)['version'],'1')

    def test_worker_update_requires_new_script_consent(self):
        self.manager.install(self.archive(worker=True))
        session=self.session(self.archive(version='2',worker=True));candidate=session.candidates()[0]
        with self.assertRaises(ValueError):session.apply([candidate])
        self.assertEqual(session.apply([candidate],allow_script=True)['updated_ids'],[candidate.item_id])

    def test_bundled_and_symlink_targets_are_not_writable_candidates(self):
        item=self.manager.install(self.archive())
        outside=self.root/'outside';outside.mkdir();(outside/'manifest.json').write_text('{}')
        (self.manager.backgrounds_root/'unsafe.link').symlink_to(outside,target_is_directory=True)
        bundled=self.manager.bundled_backgrounds_root/'stock';bundled.mkdir(parents=True)
        (bundled/'manifest.json').write_text(json.dumps(dict(format_version=1,package_type='background',id='stock',native_renderer=True)))
        session=self.session(self.archive(version='2'));candidates=session.candidates()
        self.assertFalse(any(c.item_id=='stock' for c in candidates))
        blocked=next(c for c in candidates if c.item_id=='unsafe.link');self.assertTrue(blocked.error)
        with self.assertRaises(ValueError):session.apply([blocked])

    def test_invalid_incoming_resources_and_native_renderer_are_rejected(self):
        for changes in (dict(native_renderer=True),dict(script='bad.js'),dict(stylesheet='missing.css')):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):ComponentPackageUpdate(self.manager,self.archive(version='2',**changes))

    def test_unreadable_metadata_is_preserved_and_blocks_update_or_named_install(self):
        self.manager.install(self.archive())
        self.manager.library_metadata_path.write_bytes(b'not valid JSON')
        session=self.session(self.archive(version='2'))
        with self.assertRaises(ValueError):session.candidates()
        before=list(self.manager.backgrounds_root.iterdir())
        with self.assertRaises(ValueError):self.manager.install(self.archive(),install_copy=True,display_name='No overwrite')
        self.assertEqual(self.manager.library_metadata_path.read_bytes(),b'not valid JSON')
        self.assertEqual(list(self.manager.backgrounds_root.iterdir()),before)

    def test_removing_one_named_copy_keeps_the_other_assets_and_settings(self):
        archive=self.archive()
        first=self.manager.install(archive,install_copy=True,display_name='First')
        second=self.manager.install(archive,install_copy=True,display_name='Second')
        before=tree_checksum(self.target(second));settings=deepcopy(self.manager.get_background(second['id']))
        self.manager.remove('background',first['id'])
        self.assertFalse(self.target(first).exists())
        self.assertEqual(tree_checksum(self.target(second)),before)
        self.assertEqual(self.manager.get_background(second['id']),settings)


if __name__=='__main__':unittest.main()
