"""Real image decoding, selected updates and transactional failure checks."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PySide6.QtGui import QImage, QColor
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.image_collection_updates import ImageCollectionUpdate, is_image_collection


class ImageUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TemplateManager(self.root/'installed', self.root/'bundled')

    def archive(self, version='1.0.0', collection='example.images', kinds=('background','card'), color='red', suffix='.png'):
        image=QImage(12,8,QImage.Format.Format_RGB32);image.fill(QColor(color))
        source=self.root/('source'+suffix);self.assertTrue(image.save(str(source)))
        items=[dict(id='example.image.'+str(i), title='Published '+str(i), type=kind,
                    image_file=f'images/{i}{suffix}', author='Publisher', source='DLC') for i,kind in enumerate(kinds)]
        manifest=dict(schema='chi-rho-studio.image-collection',format_version=1,
                      id=collection,title='Collection',version=version,items=items)
        archive=self.root/(version+collection+color+suffix+'.zip')
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr('manifest.json',json.dumps(manifest))
            for item in items:z.writestr(item['image_file'],source.read_bytes())
        return archive

    def session(self, archive):
        s=ImageCollectionUpdate(self.manager,archive);self.addCleanup(s.close);return s

    def snapshot(self):
        return {p.relative_to(self.manager.installed_root).as_posix():p.read_bytes()
                for p in self.manager.installed_root.rglob('*') if p.is_file()}

    def test_selected_background_and_card_preserve_local_state_and_restart(self):
        for chosen in (0,1):
            with self.subTest(chosen=chosen):
                self.manager.install_image_collection(self.archive())
                payload=self.manager._read_image_library()
                payload['items'][chosen].update(name='<b>Sunday</b>', enabled=True, order=8, description='Local note',keywords=['Local'])
                self.manager._write_image_library(payload)
                before=deepcopy(payload['items'])
                metadata_before=self.manager.library_metadata_path.read_bytes() if self.manager.library_metadata_path.exists() else None
                s=self.session(self.archive('2.0.0',color='blue'))
                c=s.candidates()[chosen];result=s.apply([c])
                self.assertEqual(result['updated_ids'],[c.item_id])
                now=self.manager._read_image_library()['items']
                self.assertEqual(now[1-chosen],before[1-chosen])
                for key in ('id','name','enabled','order','description','keywords','package_type'):
                    self.assertEqual(now[chosen][key],before[chosen][key])
                self.assertEqual(now[chosen]['collection_version'],'2.0.0')
                self.assertNotEqual(now[chosen]['image_file'],before[chosen]['image_file'])
                self.assertEqual(Path(s.updated_items[c.item_id]['image_path']).read_bytes(),(s.root/c.after['image_file']).read_bytes())
                self.assertEqual(metadata_before,self.manager.library_metadata_path.read_bytes() if self.manager.library_metadata_path.exists() else None)
                reloaded=TemplateManager(self.manager.installed_root,self.manager.bundled_root)
                item=reloaded.get_scene_image(now[chosen]['package_type'],c.item_id)
                self.assertEqual(item['name'],'<b>Sunday</b>');self.assertEqual(item['collection_version'],'2.0.0')

    def test_named_collection_update(self):
        self.manager.install_image_collection(self.archive())
        legacy = self.archive('2.0.0', color='blue')
        named = legacy.with_suffix('.CHIRHO-BCC')
        named.write_bytes(legacy.read_bytes())
        self.assertTrue(is_image_collection(named))
        session = self.session(named)
        candidates = session.candidates()
        self.assertEqual(len(candidates), 2)
        result = session.apply(candidates)
        self.assertEqual(set(result['updated_ids']), {candidate.item_id for candidate in candidates})
        self.assertTrue(all(item['collection_version'] == '2.0.0'
                            for item in self.manager._read_image_library()['items']))

    def test_cancel_and_no_matching_images_do_not_mutate(self):
        self.manager.install_image_collection(self.archive())
        before=self.snapshot();s=self.session(self.archive('2.0.0',collection='other.images'))
        self.assertEqual(s.candidates(),[]);s.close();self.assertEqual(self.snapshot(),before)

    def test_legacy_exact_id_requires_association_and_other_id_is_not_guessed(self):
        self.manager.install_image_collection(self.archive())
        data=self.manager._read_image_library();data['items'][0].pop('collection_id');data['items'][1]['id']='unrelated.id'
        self.manager._write_image_library(data)
        s=self.session(self.archive('2.0.0'));cs=s.candidates();self.assertEqual(len(cs),1)
        with self.assertRaises(ValueError):s.apply(cs)
        self.assertEqual(s.apply(cs,allow_association=True)['updated_ids'],[cs[0].item_id])

    def test_index_asset_metadata_and_review_mutations_refuse(self):
        for change in ('index','asset','metadata','candidate','incoming'):
            with self.subTest(change=change):
                self.manager.install_image_collection(self.archive(),replace_existing=True)
                s=self.session(self.archive('2.0.0'));cs=s.candidates()
                if change=='index':self.manager.image_library_path.write_text(self.manager.image_library_path.read_text()+' ')
                elif change=='asset':self.manager.installed_root.joinpath(cs[0].before['image_file']).write_bytes(b'changed')
                elif change=='metadata':self.manager.library_metadata_path.write_text('{"items":{}}')
                elif change=='candidate':cs[0].after['title']='tampered'
                else:(s.root/cs[0].after['image_file']).write_bytes(b'changed')
                before=self.snapshot()
                with self.assertRaises(ValueError):s.apply(cs)
                self.assertEqual(before,self.snapshot())

    def test_index_write_failure_after_replace_rolls_back_all_bytes(self):
        self.manager.install_image_collection(self.archive());s=self.session(self.archive('2.0.0',color='blue'));cs=s.candidates()
        before=self.snapshot();writer=self.manager._write_image_library
        def fail(payload):writer(payload);raise OSError('disk error after write')
        with patch.object(self.manager,'_write_image_library',side_effect=fail):result=s.apply(cs[:1])
        self.assertFalse(result['updated']);self.assertEqual(len(result['failed']),1)
        self.assertEqual(before,self.snapshot())

    def test_partial_failure_keeps_successful_image(self):
        self.manager.install_image_collection(self.archive());s=self.session(self.archive('2.0.0',color='blue'));cs=s.candidates()
        original=s._apply_one
        def fail_second(c):
            if c.item_id==cs[1].item_id:raise OSError('second failed')
            original(c)
        with patch.object(s,'_apply_one',side_effect=fail_second):result=s.apply(cs)
        self.assertEqual(result['updated_ids'],[cs[0].item_id]);self.assertEqual(len(result['failed']),1)
        self.assertEqual(self.manager._read_image_library()['items'][1]['collection_version'],'1.0.0')

    def test_guest_corrupt_index_and_asset_symlinks_are_rejected(self):
        self.manager.install_image_collection(self.archive());archive=self.archive('2.0.0')
        self.manager.guest_root=self.root/'guest'
        with self.assertRaises(ValueError):self.session(archive)
        self.manager.guest_root=None
        s=self.session(archive);cs=s.candidates();self.manager.guest_root=self.root/'guest'
        with self.assertRaises(ValueError):s.apply(cs)
        self.manager.guest_root=None
        target=self.manager.installed_root/cs[0].before['image_file'];target.unlink();target.symlink_to(self.root/'source.png')
        self.assertTrue(self.session(archive).candidates()[0].error)
        self.manager.image_library_path.write_text('{bad')
        with self.assertRaises(ValueError):self.session(archive).candidates()

    def test_changed_extension_is_safe_and_does_not_delete_old_url(self):
        self.manager.install_image_collection(self.archive());s=self.session(self.archive('2.0.0',color='blue',suffix='.jpg'));cs=s.candidates()
        old=self.manager.installed_root/cs[0].before['image_file'];data=old.read_bytes()
        self.assertEqual(len(s.apply(cs)['updated']),2)
        self.assertEqual(old.read_bytes(),data)
        self.assertTrue(s.updated_items[cs[0].item_id]['image_file'].endswith('.jpg'))

    def test_added_and_removed_members_do_not_install_or_remove_other_images(self):
        self.manager.install_image_collection(self.archive())
        archive=self.archive('2.0.0',kinds=('background','background','card'),color='blue')
        s=self.session(archive);cs=s.candidates()
        self.assertEqual([c.item_id for c in cs],['example.image.0'])
        s.apply(cs)
        items=self.manager._read_image_library()['items']
        self.assertEqual(len(items),2)
        self.assertEqual(items[1]['package_type'],'card_image')
        self.assertEqual(items[1]['collection_version'],'1.0.0')

    def test_incoming_invalid_image_and_undeclared_files_use_existing_validator(self):
        archive=self.archive()
        self.assertTrue(is_image_collection(archive))
        with zipfile.ZipFile(archive,'a') as z:z.writestr('extra.js','alert(1)')
        before=self.snapshot()
        with self.assertRaises(ValueError):self.session(archive)
        self.assertEqual(before,self.snapshot())


if __name__=='__main__':unittest.main()
