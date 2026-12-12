"""Run real Details providers from plain saved data with Appearance unopened."""
import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from test_scene_preview_model import Manager, Translator, build_scene_preview_state, normalize_scene_style
ROOT=Path(__file__).resolve().parents[1]
TREE=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
SETTINGS=next(n for n in TREE.body if isinstance(n,ast.ClassDef) and n.name=='SettingsDialog')

def function(name,*,outer=None,**namespace):
    scope=TREE if outer=='__module__' else SETTINGS
    if outer and outer!='__module__':scope=next(n for n in SETTINGS.body if isinstance(n,ast.FunctionDef) and n.name==outer)
    node=copy.deepcopy(next(n for n in scope.body if isinstance(n,ast.FunctionDef) and n.name==name))
    for n in ast.walk(node):
        if isinstance(n,ast.arg):n.annotation=None
        if isinstance(n,ast.FunctionDef):n.returns=None
    ns=dict(copy=copy,json=json,Path=Path,**namespace)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'details','exec'),ns)
    return ns[name]

# The existing production component-default resolver, not an imitation.
visual_keys=next(n.value for n in TREE.body if isinstance(n,ast.Assign) and any(
    isinstance(t,ast.Name) and t.id=='BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in n.targets))
card_defaults=function('_card_visual_defaults_for_style',outer='__module__')
style_defaults=function('_scene_style_with_background_visual_defaults',outer='__module__',
    _card_visual_defaults_for_style=card_defaults, normalize_scene_style=normalize_scene_style,
    BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS=ast.literal_eval(visual_keys))

class Components(Manager):
    def get_card(self,id):return {'visual_defaults':{'blur':65,'frost':30}}
    def get_background(self,id):return {'visual_defaults':{'motion_speed':22,'intensity':48}}

class DependenciesTests(unittest.TestCase):
    def setUp(self):
        self.owner=SimpleNamespace(parent_window=SimpleNamespace(server=object(),cef_custom_html=object()),
            scene_style_editors={},_scene_styles={'announcement':normalize_scene_style('announcement',{'card_width':82}),
                                                 'bible':normalize_scene_style('bible',{'font_size':50})},
            template_manager=Components(),translator=Translator(),
            _scene_assigned_theme_for_preview=lambda kind:{'name':kind+' theme'},
            _draft_theme_for_html_scene_media=lambda media,controls:{'name':'Media theme'})
        self.owner._settings_details_preview_state=lambda kind,theme:function('_settings_details_preview_state',
            normalize_scene_style=normalize_scene_style,_scene_style_with_background_visual_defaults=style_defaults,
            build_scene_preview_state=build_scene_preview_state)(self.owner,kind,theme)
        self.library=SimpleNamespace(source_path=lambda media:SimpleNamespace(is_file=lambda:True),
                                    source_url=lambda media:'/user-assets/items/test/index.html')

    def test_services_exist_before_appearance(self):
        server,manager=function('_settings_details_preview_services')(self.owner)
        self.assertIs(server,self.owner.parent_window.server)
        self.assertIs(manager,self.owner.parent_window.cef_custom_html)
        self.assertFalse(hasattr(self.owner,'appearance_preview'))

    def test_preview_requires_no_editor_or_widget_dependencies(self):
        # No workspace, OBS controls, SceneStyleEditor factory, or Appearance
        # widgets exist on this owner or in the method's execution namespace.
        state=self.owner._settings_details_preview_state('announcement',{'name':'Theme'})
        self.assertEqual(state['card_width'],82)
        self.assertEqual(self.owner.scene_style_editors,{})
        self.assertFalse(hasattr(self.owner,'_details_scene_preview_editors'))
        self.assertFalse(hasattr(self.owner,'appearance_preview'))

    def test_opened_editor_values_remain_current_draft_authority(self):
        style=normalize_scene_style('announcement',{'card_width':55})
        self.owner.scene_style_editors['announcement']=SimpleNamespace(values=lambda:copy.deepcopy(style))
        state=self.owner._settings_details_preview_state('announcement',{'name':'Theme'})
        self.assertEqual(state['card_width'],55)
        self.assertFalse(hasattr(self.owner,'_details_scene_preview_editors'))

    def test_saved_data_changes_are_read_without_cache_invalidation(self):
        first=self.owner._settings_details_preview_state('announcement',{'name':'Theme'})
        self.owner._scene_styles['announcement']['card_width']=65
        second=self.owner._settings_details_preview_state('announcement',{'name':'Theme'})
        self.assertEqual(first['card_width'],82)
        self.assertEqual(second['card_width'],65)
        self.assertGreater(second['revision'],first['revision'])

    def test_component_owned_defaults_still_apply(self):
        state=self.owner._settings_details_preview_state('announcement',{'name':'Theme'})
        self.assertEqual(state['card_blur'],65)
        self.assertEqual(state['card_frost'],30)
        self.assertEqual(state['background_motion_speed'],22)
        self.assertEqual(state['background_intensity'],48)

    def test_preview_does_not_write_saved_settings(self):
        before=copy.deepcopy(self.owner._scene_styles)
        state=self.owner._settings_details_preview_state('bible',{'name':'Theme'})
        state['background_capabilities']['animate']=False
        self.assertEqual(self.owner._scene_styles,before)

    def media_provider(self,**extra):
        return function('details_preview_state',outer='_settings_show_media_details',
            self=self.owner,library=self.library,MediaLibraryError=RuntimeError,**extra)

    def test_plain_html_state_before_appearance(self):
        state=self.media_provider()({'kind':'html','title':'Test HTML'},None)
        self.assertEqual(state['html_url'],'/user-assets/items/test/index.html')
        self.assertEqual(state['media_kind'],'html')
        self.assertFalse(state['idle'])
        self.assertFalse(hasattr(self.owner,'appearance_preview'))

    def test_crs_html_controls_identity_and_theme_before_appearance(self):
        self.owner._draft_church_identity_for_html_scene_preview=lambda:{'name':'Church'}
        self.owner._draft_announcement_theme_for_html_scene=lambda:{'name':'Media theme'}
        self.owner._draft_html_scene_theme_profiles=lambda:{}
        provider=self.media_provider(
            resolve_html_scene_control_values=lambda manifest,values:dict(values),
            resolve_html_scene_church_uses=lambda manifest,identity:{'church':identity['name']},
            resolve_html_scene_theme_uses=lambda manifest,theme:{'theme':theme['name']},
            resolve_html_scene_theme_overrides=lambda *args,**kw:{},build_html_scene_state=lambda **kw:kw)
        state=provider({'kind':'html','title':'Scene','crs_scene_manifest':{}},{'speed':25})
        self.assertEqual(state['crs_scene_state']['controls']['speed'],25)
        self.assertEqual(state['crs_scene_state']['resolved_uses'],{'church':'Church','theme':'Media theme'})
        self.assertTrue(state['html_url'])

    def test_media_provider_uses_current_open_scene_draft(self):
        style=normalize_scene_style('announcement',{'card_width':44})
        self.owner.scene_style_editors['announcement']=SimpleNamespace(values=lambda:copy.deepcopy(style))
        self.assertEqual(self.media_provider()({'kind':'html','title':'HTML'},None)['card_width'],44)

    def component_provider(self):
        return function('details_preview_state',outer='_settings_show_scene_package_details',self=self.owner)

    def test_html_css_background_state_before_appearance(self):
        state=self.component_provider()({'package_type':'background','id':'quiet-glow'},
                                       {'animate':False,'motion_speed':30,'intensity':50})
        self.assertIn('quiet-glow/fragment.html',state['background_fragment_url'])
        self.assertFalse(state['background_animate'])
        self.assertEqual(state['background_motion_speed'],30)
        self.assertEqual(state['church_theme']['name'],'bible theme')

    def test_canvas_background_state_before_appearance(self):
        state=self.component_provider()({'package_type':'background','id':'stars'},
                                       {'reduced_motion':True,'motion_speed':15})
        self.assertIn('stars/worker.js',state['background_script_url'])
        self.assertTrue(state['background_reduced_motion'])
        self.assertEqual(state['background_id'],'stars')

    def test_card_state_before_appearance(self):
        state=self.component_provider()({'package_type':'card','id':'glass'}, {'blur':50,'frost':40})
        self.assertIn('glass/fragment.html',state['card_fragment_url'])
        self.assertEqual(state['card_blur'],50)
        self.assertEqual(state['card_frost'],40)
        self.assertTrue(state['visual_preview_card_only'])

if __name__=='__main__':unittest.main()
