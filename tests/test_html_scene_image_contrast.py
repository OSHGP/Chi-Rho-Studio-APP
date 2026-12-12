from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage
from chi_rho_studio.image_contrast import analyze_image_bytes, MAX_IMAGE_BYTES
from chi_rho_studio.html_scene_contrast import contrast_image_values, normalize_image_contrast
from chi_rho_studio.html_scene_manifest import load_html_scene_manifest, HtmlSceneManifestError
from chi_rho_studio.html_scene_state import build_html_scene_state, normalize_html_scene_state, HtmlSceneStateError
from chi_rho_studio.html_scene_bake import assemble_html_scene_bake, normalize_html_scene_bake, HtmlSceneBakeError
from chi_rho_studio.html_scene_artifact import build_html_scene_baked_tree, build_html_scene_bake_signature, _artifact_tree_sha256

URL = '/user-assets/html-scene-assets/scene-a/image.png'


def png(color='white'):
    image = QImage(64, 32, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, 'PNG')
    return bytes(buffer.data())


def manifest(opt_in=True):
    image = {'id':'background', 'type':'image', 'label':'Background'}
    if opt_in is not None:
        image['contrast_map'] = opt_in
    return {'schema':'chi-rho-studio.scene', 'version':1, 'uses':[], 'controls':[
        {'id':'slides', 'type':'repeatable', 'label':'Slides', 'controls':[image]}]}


class AnalysisTests(unittest.TestCase):
    def test_actual_raster_light_dark_alpha_and_dimensions(self):
        for color, luma in [('white','ff'), ('black','00')]:
            result = analyze_image_bytes(png(color))
            self.assertEqual((result['width'],result['height']), (64,32))
            self.assertEqual(result['luma'],luma*1024)
            self.assertEqual(result['alpha'],'ff'*1024)
        self.assertEqual(analyze_image_bytes(png('transparent'))['alpha'], '00'*1024)

    def test_no_svg_invalid_or_oversized_input_decode(self):
        self.assertIsNone(analyze_image_bytes(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'))
        self.assertIsNone(analyze_image_bytes(b'not an image'))
        self.assertIsNone(analyze_image_bytes(b'x'*(MAX_IMAGE_BYTES+1)))

    def test_cache_returns_independent_maps_and_decoder_runs_off_caller(self):
        import chi_rho_studio.image_contrast as module
        data=png('#345678'); original=module._decode; threads=[]
        def decode(*args):
            threads.append(threading.get_ident())
            return original(*args)
        with patch.object(module, '_decode', decode):
            first=analyze_image_bytes(data); first['width']=999
            second=analyze_image_bytes(data)
        self.assertEqual(second['width'],64)
        self.assertEqual(len(threads),1)
        self.assertNotEqual(threads[0],threading.get_ident())
        self.assertNotEqual(second['checksum_sha256'],analyze_image_bytes(png('red'))['checksum_sha256'])


class ContractTests(unittest.TestCase):
    def test_manifest_opt_in_is_strict_and_existing_packages_stay_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'crs-scene.json'
            for flag in [True,False,None]:
                path.write_text(json.dumps(manifest(flag)))
                normalized=load_html_scene_manifest(Path(folder))
                refs=contrast_image_values(normalized,{'slides':[{'background':URL}]})
                self.assertEqual(refs,(URL,) if flag is True else ())
            for flag in ['true',1,{}]:
                path.write_text(json.dumps(manifest(flag)))
                with self.assertRaises(HtmlSceneManifestError):load_html_scene_manifest(Path(folder))

    def test_state_rejects_unselected_and_malformed_maps(self):
        grid=analyze_image_bytes(png())
        state=build_html_scene_state(controls={'slides':[{'background':URL}]},image_contrast={URL:grid})
        self.assertEqual(normalize_html_scene_state(state),state)
        for bad in [dict(grid,luma='ff'),dict(grid,version=True),dict(grid,columns=100000),dict(grid,width=67108864),dict(grid,checksum_sha256='private path')]:
            with self.assertRaises(HtmlSceneStateError):
                build_html_scene_state(controls={'image':URL},image_contrast={URL:bad})
        for url in ['/etc/passwd','https://example.com/image.png', URL.replace('scene-a/','scene-a/../')]:
            with self.assertRaises(ValueError):normalize_image_contrast({url:grid},{'image':url})
        with self.assertRaises(ValueError):normalize_image_contrast({URL:grid},{})
        self.assertNotIn('image_contrast',build_html_scene_state(controls={}))

    def test_group_repeatable_selection_and_bake_owner(self):
        m=manifest(); m['controls']=[{'type':'group','label':'Group','controls':m['controls']}]
        controls={'slides':[{'background':URL},{'background':URL}]}
        self.assertEqual(contrast_image_values(m,controls),(URL,))
        record={'id':'other','kind':'html','crs_scene_manifest':m,'crs_scene_values':controls,
                'package_checksum_sha256':'a'*64,'source':{'entry_point':'index.html'}}
        with self.assertRaises(HtmlSceneBakeError):assemble_html_scene_bake(record)

    def test_draft_bake_portability_content_change_and_legacy_signature(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source';source.mkdir()
            (source/'index.html').write_text('<html><body>Example</body></html>')
            assets=root/'assets';managed=assets/'html-scene-assets'/'scene-a';managed.mkdir(parents=True)
            file=managed/'image.png';file.write_bytes(png())
            for opt_in in [None,True]:
                (source/'crs-scene.json').write_text(json.dumps(manifest(opt_in)))
                record={'id':'scene-a','kind':'html','crs_scene_manifest':load_html_scene_manifest(source),
                    'crs_scene_values':{'slides':[{'background':URL}]},
                    'package_checksum_sha256':_artifact_tree_sha256(source),'source':{'entry_point':'index.html'}}
                snapshot=assemble_html_scene_bake(record)
                target=root/('baked-opt' if opt_in else 'baked-old')
                baked=build_html_scene_baked_tree(source,snapshot,user_assets_dir=assets,artifact_root=target)
                self.assertEqual(baked,build_html_scene_bake_signature(source,snapshot,user_assets_dir=assets))
                if not opt_in:
                    self.assertNotIn('image_contrast',baked);continue
                url=baked['controls']['slides'][0]['background']
                self.assertTrue(url.startswith('crs-bake-assets/scene-image-'))
                self.assertEqual(baked['image_contrast'][url],analyze_image_bytes(file.read_bytes()))
                self.assertNotIn('/user-assets/',json.dumps(baked['image_contrast']))
                text=(target/'index.html').read_text();self.assertIn('image_contrast',text)
                bad=copy.deepcopy(baked);bad['image_contrast'][url]['checksum_sha256']='a'*64
                with self.assertRaises(HtmlSceneBakeError):normalize_html_scene_bake(bad)
                file.write_bytes(png('black'))
                updated=build_html_scene_bake_signature(source,snapshot,user_assets_dir=assets)
                self.assertNotEqual(updated,baked)
                self.assertEqual((target/'index.html').read_text(),text)

if __name__=='__main__':unittest.main()
