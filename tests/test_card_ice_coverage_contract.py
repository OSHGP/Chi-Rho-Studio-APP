from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.state import OutputState
import test_glass_card_controls_contract as glass

ROOT = Path(__file__).resolve().parents[1]


def install_ice(manager, root):
    archive = root/'ice.chirho-card'
    with zipfile.ZipFile(archive,'w') as package:
        package.writestr('manifest.json',json.dumps({
            'format_version':1,'package_type':'card','id':'test.ice',
            'name':'Ice','stylesheet':'style.css',
            'capabilities':{'blur':True,'frost':True,'ice_coverage':True},
            'visual_defaults':{'blur':23,'frost':31,'ice_coverage':50},
        }))
        package.writestr('style.css','#stage[data-card-id="test.ice"] .ice {opacity: var(--crs-card-ice-coverage);}')
    return manager.install(archive)


class CardIceCoverageContract(unittest.TestCase):
    def test_installer_and_workspace_metadata_preserve_three_independent_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manager=TemplateManager(root/'installed')
            card=install_ice(manager,root)
            self.assertEqual(card['theme_compatibility'],'full')
            self.assertEqual(card['visual_defaults'],{'blur':23,'frost':31,'ice_coverage':50})
            for coverage in (0,50,100):
                manager.update_component_visual_defaults('card','test.ice',dict(blur=23,frost=31,ice_coverage=coverage))
                restored=TemplateManager(root/'installed').get_card('test.ice')
                self.assertEqual(restored['visual_defaults'],dict(blur=23,frost=31,ice_coverage=coverage))
            for raw,expected in ((-1,0),(101,100),('bad',50)):
                result=manager._normalize_card_visual_defaults(card,dict(blur=0,frost=100,ice_coverage=raw))
                self.assertEqual(result,dict(blur=0,frost=100,ice_coverage=expected))
            self.assertNotIn('ice_coverage',manager.get_card('frosted_glass')['visual_defaults'])

    def test_scene_and_fixed_presentation_preserve_zero_through_output_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manager=TemplateManager(root/'installed')
            card=install_ice(manager,root)
            manager.update_component_visual_defaults('card','test.ice',dict(blur=23,frost=31,ice_coverage=0))
            values={'card_id':'test.ice','card_ice_coverage':99}
            scene=glass.NAMESPACE['_scene_style_with_background_visual_defaults'](manager,'bible',values)
            fixed=glass.NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager,dict(values,card_mode='fixed'))
            follow=glass.NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager,dict(values,card_mode='follow'))
            self.assertEqual(follow['card_ice_coverage'],99)
            state=OutputState()
            state.set_scene_style(scene,{},card)
            state.set_presentation_appearance(fixed,{},card)
            snapshot=state.snapshot()
            self.assertEqual([snapshot[k] for k in ('card_blur','card_frost','card_ice_coverage')],[23,31,0])
            self.assertEqual(snapshot['presentation_card_ice_coverage'],0)

    def test_details_preview_uses_unsaved_ice_without_saving_metadata(self):
        provider=next(n for n in ast.walk(glass.MAIN) if isinstance(n,ast.FunctionDef) and n.name=='details_preview_state' and any(a.arg=='visual_defaults' for a in n.args.args))
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manager=TemplateManager(root/'installed');card=install_ice(manager,root)
            harness=SimpleNamespace(scene_style_editors={'bible':SimpleNamespace(build_preview_state=lambda theme:{})},_scene_assigned_theme_for_preview=lambda kind:{},template_manager=manager)
            namespace=dict(self=harness,json=json)
            exec(compile(ast.Module(body=[provider],type_ignores=[]),'Production Details preview','exec'),namespace)
            preview=namespace['details_preview_state'](card,dict(blur=0,frost=100,ice_coverage=0))
            self.assertEqual((preview['card_blur'],preview['card_frost'],preview['card_ice_coverage']),(0,100,0))
            self.assertEqual(manager.get_card('test.ice')['visual_defaults']['ice_coverage'],50)

    @unittest.skipUnless(shutil.which('node'),'Node required for renderer contract')
    def test_renderer_normalizes_coverage_without_changing_other_controls(self):
        source=(ROOT/'templates/standard_renderer/index.html').read_text()
        statements='\n'.join(line.strip() for line in source.splitlines() if 'stage.style.setProperty("--crs-card-' in line)
        script='''const assert=require('node:assert/strict');
function apply(state) {const values={};const stage={style:{setProperty:(key,value)=>values[key]=value}};
STATEMENTS
return values;}
for(const [raw,expected] of [[0,'0'],[50,'0.5'],[100,'1'],[-5,'0'],[150,'1']]) {
 const values=apply({card_blur:25,card_frost:75,card_ice_coverage:raw});
 assert.equal(values['--crs-card-ice-coverage'],expected);
 assert.equal(values['--crs-card-blur'],'9px');assert.equal(values['--crs-card-frost'],'0.75');
}
assert.equal(apply({})['--crs-card-ice-coverage'],'0.5');
'''.replace('STATEMENTS',statements)
        result=subprocess.run(['node','-e',script],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)


class CardIceDetailsUiContract(glass.GlassCardDetailsUiContract):
    def test_three_sliders_are_independent_and_serialize_zero(self):
        harness,holder=self.build({'blur':True,'frost':True,'ice_coverage':True})
        self.assertEqual(set(harness.visual_default_widgets),{'blur','frost','ice_coverage'})
        harness.visual_default_widgets['blur'].setValue(23)
        harness.visual_default_widgets['frost'].setValue(31)
        for value in (0,50,100):
            harness.visual_default_widgets['ice_coverage'].setValue(value)
            self.assertEqual(harness.values()['visual_defaults'],dict(blur=23,frost=31,ice_coverage=value))
        holder.close()

    def test_ice_only_card_shows_only_its_own_control(self):
        harness,holder=self.build({'ice_coverage':True})
        self.assertEqual(set(harness.visual_default_widgets),{'ice_coverage'})
        self.assertEqual(harness.visual_default_widgets['ice_coverage'].value(),50)
        holder.close()


if __name__=='__main__':
    unittest.main()
