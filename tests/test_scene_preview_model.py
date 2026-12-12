"""Data-builder parity against captured pre-extraction renderer-state hashes."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from chi_rho_studio.scene_preview import build_scene_preview_state, scene_preview_sample
from chi_rho_studio.scene_styles import normalize_scene_style
from chi_rho_studio.theme_data import DEFAULT_THEMES

class Translator:
    def tr(self,key,fallback,**values):return fallback.format(**values)

class Manager:
    def get_background(self, identity): return {}
    def get_card(self, identity): return {}
    def _normalize_background_visual_defaults(self, component, values): return values
    def _normalize_card_visual_defaults(self, component, values): return values
    def __init__(self):self.reads=[]
    def component_urls(self,kind,id):
        self.reads.append(('component',kind,id))
        if id=='missing':raise KeyError(id)
        return dict(id=id,stylesheet_url=f'/components/{kind}/{id}/style.css',
            fragment_url=f'/components/{kind}/{id}/fragment.html',
            script_url=f'/components/{kind}/{id}/worker.js',capabilities={'animate':True})
    def get_scene_image(self,kind,id):
        self.reads.append(('image',kind,id))
        if id!='fixed-disabled':raise KeyError(id)
        return dict(id=id,enabled=False)
    def list_scene_images(self,kind,enabled_only=False,keyword=''):
        self.reads.append(('images',kind,enabled_only,keyword))
        return [{'id':'first-enabled'},{'id':'second-enabled'}]
    def scene_image_url(self,kind,id):return f'/images/{kind}/{id}.png'

def captured_style(kind, values):
    # These golden hashes describe the pre-extraction schema/defaults, not
    # the current first-run product choices. Pin that historical input and
    # leave the golden output unchanged. New defaults/colors have dedicated tests.
    previous = ({"card_position": "top", "card_size": "automatic", "card_width": 100,
                 "card_height": 35, "background_id": "transparent"} if kind == "bible" else {})
    if kind == "hymn":
        previous["hymn_title_page_mode"] = "none"
    style = normalize_scene_style(kind, {**previous, **values})
    for key in ("scroll_mode", "background_color_mode", "background_custom_color", "background_gradient_phase", "background_gradient_style", "background_gradient_angle", "background_gradient_center_x", "background_gradient_center_y"):
        style.pop(key, None)
    return style

def cases():
    result={}
    for kind in ('bible','hymn','announcement'):
        for position in ('top','bottom','left','right','center'):
            style=captured_style(kind,dict(card_position=position,font_size=58,
                line_spacing=125,card_width=65,card_height=75,card_blur=70,
                background_id='stars',card_id='glass',background_motion_speed=18))
            result[kind+'-'+position]=(kind,style,'sanctuary')
        for mode in ('fixed-disabled','random','missing-fixed','missing-component','cover-images'):
            style=captured_style(kind,dict(background_source='image',card_source='image',
                background_image_id='fixed-disabled',card_image_id='fixed-disabled',image_filter='clouds'))
            if mode=='random':
                style['background_image_style']=style['card_image_style']='random'
            elif mode=='missing-fixed':
                style['background_image_id']=style['card_image_id']='missing'
            elif mode=='missing-component':
                style['background_id']=style['card_id']='missing'
            elif mode=='cover-images':
                style['background_image_fit']=style['card_image_fit']='cover'
                style.update(video_mode='framed',video_fit='cover')
            result[kind+'-'+mode]=(kind,style,'still_waters')
    return result

def digest(state):
    return hashlib.sha256(json.dumps(state,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

class PreviewModelTests(unittest.TestCase):
    def test_all_renderer_fields_match_pre_extraction_output(self):
        golden=json.loads((ROOT/'tests/fixtures/scene_preview_state_hashes.json').read_text())
        self.assertEqual(set(golden),set(cases()))
        for name,(kind,style,theme_id) in cases().items():
            with self.subTest(name=name):
                state=build_scene_preview_state(kind,style,Manager(),Translator(),
                    copy.deepcopy(DEFAULT_THEMES[theme_id]),revision=7)
                if name.endswith('missing-component'):
                    # The former Transparent/plain-panel recovery was deliberately
                    # replaced by scene defaults; keep golden coverage for all
                    # other fields by restoring only these inactive image backings.
                    state['background_id']='transparent'
                    state['card_id']='plain_panel'
                    for role, identity in [('background','transparent'),('card','plain_panel')]:
                        for asset, filename in [('stylesheet','style.css'),('fragment','fragment.html'),('script','worker.js')]:
                            state[f'{role}_{asset}_url']=f'/components/{role}/{identity}/{filename}'
                self.assertEqual(digest(state),golden[name])

    def test_inputs_and_nested_values_are_independent(self):
        style=normalize_scene_style('bible',{'card_position':'left'})
        theme=copy.deepcopy(DEFAULT_THEMES['sanctuary']);before=copy.deepcopy((style,theme))
        state=build_scene_preview_state('bible',style,Manager(),Translator(),theme)
        state['church_theme']['name']='Changed';state['verses'][0]['text']='Changed'
        self.assertEqual((style,theme),before)
        fresh=build_scene_preview_state('bible',style,Manager(),Translator(),theme)
        self.assertNotEqual(fresh['verses'][0]['text'],'Changed')
        self.assertNotEqual(fresh['church_theme']['name'],'Changed')

    def test_fixed_disabled_image_is_preserved(self):
        manager=Manager();style=normalize_scene_style('bible',{
            'background_source':'image','background_image_id':'fixed-disabled'})
        state=build_scene_preview_state('bible',style,manager,Translator(),DEFAULT_THEMES['sanctuary'])
        self.assertEqual(state['background_image_url'],'/images/background_image/fixed-disabled.png')
        self.assertNotIn(('images','background_image',True,''),manager.reads)

    def test_missing_components_fall_back_to_existing_defaults(self):
        style=normalize_scene_style('bible',{'background_id':'missing','card_id':'missing'})
        state=build_scene_preview_state('bible',style,Manager(),Translator(),DEFAULT_THEMES['sanctuary'])
        self.assertEqual(state['background_id'],'two_color_gradient')
        self.assertEqual(state['card_id'],'simple_frame')

    def test_missing_fixed_image_uses_first_enabled_match(self):
        style=normalize_scene_style('bible',{'background_source':'image','background_image_id':'missing','image_filter':'clouds'})
        manager=Manager();state=build_scene_preview_state('bible',style,manager,Translator(),DEFAULT_THEMES['sanctuary'])
        self.assertEqual(state['background_image_url'],'/images/background_image/first-enabled.png')
        self.assertIn(('images','background_image',True,'clouds'),manager.reads)

    def test_revision_is_supplied_by_caller(self):
        style=normalize_scene_style('announcement',{})
        for revision in (1,12):
            state=build_scene_preview_state('announcement',style,Manager(),Translator(),DEFAULT_THEMES['sanctuary'],revision=revision)
            self.assertEqual(state['revision'],revision)
            self.assertEqual(state['content_revision'],revision)

    def test_module_imports_without_qt(self):
        import ast
        tree=ast.parse((ROOT/'chi_rho_studio/scene_preview.py').read_text())
        imports=[n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
        self.assertFalse(any('PySide' in (name or '') for name in imports))
        self.assertEqual(scene_preview_sample('announcement'),('Media Preview','',[]))


class EditorDelegateTests(unittest.TestCase):
    def delegate(self,owner,theme=None):
        import ast
        tree=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SceneStyleEditor')
        node=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_preview_state')
        ns={'build_scene_preview_state':build_scene_preview_state}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'editor-delegate','exec'),ns)
        return ns['_preview_state'](owner,theme)
    def owner(self):
        from types import SimpleNamespace
        style=normalize_scene_style('bible',{'font_size':60})
        return SimpleNamespace(content_type='bible',values=lambda:copy.deepcopy(style),
            template_manager=Manager(),translator=Translator(),_preview_revision=4,
            _preview_theme=copy.deepcopy(DEFAULT_THEMES['sanctuary']))
    def test_editor_revision_advances_without_changing_saved_values(self):
        owner=self.owner();first=self.delegate(owner);second=self.delegate(owner)
        self.assertEqual((first['revision'],second['revision'],owner._preview_revision),(5,6,6))
        self.assertEqual(first['font_size'],60)
    def test_explicit_theme_override_is_used(self):
        owner=self.owner();theme=copy.deepcopy(DEFAULT_THEMES['still_waters'])
        state=self.delegate(owner,theme)
        self.assertEqual(state['church_theme']['name'],theme['name'])
        self.assertEqual(owner._preview_theme,DEFAULT_THEMES['sanctuary'])
    def test_current_editor_values_reach_shared_builder(self):
        owner=self.owner();owner.values=lambda:normalize_scene_style('bible',{'font_size':42,'card_position':'right'})
        state=self.delegate(owner)
        self.assertEqual(state['font_size'],42)
        self.assertEqual(state['text_layout'],'text_right')

if __name__=='__main__':unittest.main()
