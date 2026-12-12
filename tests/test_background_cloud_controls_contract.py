from __future__ import annotations
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.state import OutputState
import test_background_flare_intensity_contract as shared


def install(manager,root):
    archive=root/'clouds.chirho-background'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('manifest.json',json.dumps({'format_version':1,'package_type':'background','id':'test.clouds','stylesheet':'style.css','capabilities':{'animation':True,'speed':True,'rotation':True,'opening_size':True},'visual_defaults':{'rotation':0,'opening_size':65,'motion_speed':15}}))
        z.writestr('style.css','#stage[data-background-id="test.clouds"] {background:var(--crs-background);}')
    return manager.install(archive)


class CloudControlsContract(unittest.TestCase):
    def test_install_bounds_and_independent_saved_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manager=TemplateManager(root/'installed');cloud=install(manager,root)
            self.assertEqual(cloud['visual_defaults']['rotation'],0)
            self.assertEqual(cloud['visual_defaults']['opening_size'],65)
            for rotation,opening in ((0,0),(100,100),(0,50)):
                manager.update_component_visual_defaults('background','test.clouds',{'rotation':rotation,'opening_size':opening,'motion_speed':15})
                saved=TemplateManager(root/'installed').get_background('test.clouds')['visual_defaults']
                self.assertEqual((saved['rotation'],saved['opening_size'],saved['motion_speed']),(rotation,opening,15))
            bounded=TemplateManager._normalize_background_visual_defaults(cloud,{'rotation':-5,'opening_size':150})
            self.assertEqual((bounded['rotation'],bounded['opening_size']),(0,100))
            unsupported=TemplateManager._normalize_background_visual_defaults({'capabilities':{}},{'rotation':100,'opening_size':100})
            self.assertEqual((unsupported['rotation'],unsupported['opening_size']),(0,0))

    def test_scene_and_fixed_presentation_use_workspace_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manager=TemplateManager(root/'installed');cloud=install(manager,root)
            values={'background_id':'test.clouds','background_rotation':90,'background_opening_size':1}
            scene=shared.NAMESPACE['_scene_style_with_background_visual_defaults'](manager,'bible',values)
            fixed=shared.NAMESPACE['_presentation_appearance_with_background_visual_defaults'](manager,dict(values,background_mode='fixed'))
            state=OutputState();state.set_scene_style(scene,cloud,{})
            state.set_presentation_appearance(fixed,cloud,{})
            snapshot=state.snapshot()
            self.assertEqual((snapshot['background_rotation'],snapshot['background_opening_size']),(0,65))
            self.assertEqual((snapshot['presentation_background_rotation'],snapshot['presentation_background_opening_size']),(0,65))


class CloudDetailsUiContract(shared.FlareDetailsUiContract):
    def build_cloud(self,animated):
        harness,holder=self.build(False)
        # Build a separate holder with the actual cloud capabilities.
        holder.close()
        harness.component={'package_type':'background','capabilities':{'animation':True,'static_mode':True,'speed':True,'rotation':True,'opening_size':True},'visual_defaults':{'animate':animated,'rotation':0,'opening_size':65,'motion_speed':15}}
        harness.visual_default_widgets={};harness.visual_default_labels={}
        holder=shared.QWidget();layout=shared.QVBoxLayout(holder);harness._build_visual_defaults(layout)
        return harness,holder

    def test_static_opening_remains_enabled_while_motion_controls_disable(self):
        harness,holder=self.build_cloud(False)
        self.assertTrue(harness.visual_default_widgets['opening_size'].isEnabled())
        self.assertFalse(harness.visual_default_widgets['rotation'].isEnabled())
        self.assertFalse(harness.visual_default_widgets['motion_speed'].isEnabled())
        harness.visual_default_widgets['opening_size'].setValue(0)
        values=harness.values()['visual_defaults']
        self.assertEqual((values['opening_size'],values['rotation']),(0,0))
        holder.close()

    def test_three_independent_controls_serialize(self):
        harness,holder=self.build_cloud(True)
        harness.visual_default_widgets['rotation'].setValue(100)
        harness.visual_default_widgets['opening_size'].setValue(25)
        values=harness.values()['visual_defaults']
        self.assertEqual((values['rotation'],values['opening_size'],values['motion_speed']),(100,25,15))
        holder.close()


if __name__=='__main__':unittest.main()
