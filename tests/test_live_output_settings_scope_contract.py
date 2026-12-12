"""Only dependencies of the displayed output raise the Settings refresh notice."""
import ast,copy,json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
SOURCE=Path(__file__).resolve().parents[1]/'chi_rho_studio/main_window.py'
tree=ast.parse(SOURCE.read_text())
names={'_output_settings_signature_for_live','_refresh_output_settings_pending_state',
       '_apply_pending_output_settings_for_next_slide'}
nodes=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in names]
ns=dict(json=json,CONTENT_TYPES=('bible','hymn','announcement'))
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SOURCE),'exec'),ns)
class Host:
 _output_settings_signature_for_live=ns['_output_settings_signature_for_live']
 _refresh_output_settings_pending_state=ns['_refresh_output_settings_pending_state']
 _apply_pending_output_settings_for_next_slide=ns['_apply_pending_output_settings_for_next_slide']
 def __init__(self,kind='hymn',**flags):
  self.state=SimpleNamespace(snapshot=lambda:dict(content_type=kind,**flags))
  self.queue=[{}];self._live_queue_item_for_scene_style=lambda kind:self.queue[0]
  self._scene_style_with_queue_visual_overrides=lambda kind,style,item:dict(style,**item.get('visual_override',{}))
  self._set_output_settings_pending=Mock();self._set_output_content_pending=Mock();self._apply_output_settings=Mock()
  self._output_settings_pending=False
 def compare(self,before,after):
  self._applied_output_settings_signature=json.dumps(before)
  self._current_output_settings_signature=lambda:json.dumps(after)
  self._refresh_output_settings_pending_state()
  self._output_settings_pending=self._set_output_settings_pending.call_args.args[0]
  return self._output_settings_pending

def document():
 return {'settings':{'scene_styles':{kind:{'font_size':50,'card_id':'frame','background_id':'cloud','card_source':'component'} for kind in ('bible','hymn','announcement')},
 'theme_assignments':{'hymn':'warm','bible':'cool','presentation':'warm'},
 'theme_profiles':{'warm':{'color':'gold'},'cool':{'color':'blue'}},
 'presentation_appearance':{'card_mode':'follow','background_mode':'follow','card_id':'unused'},
 'presentation_transparent_blank_mode':'idle','idle_title':'Welcome','scroll_mode':'continuous'},
 'component_visual_defaults':{'card':{'frame':{'blur':20},'unused':{'blur':10}},'background':{}},
 'card_sizing_references':{'hymn':['v1']}}
class ScopeTests(unittest.TestCase):
 def test_hymn_style_quiet_during_transparent_blank(self):
  before=document();after=copy.deepcopy(before);after['settings']['scene_styles']['hymn']['font_size']=80
  h=Host(transparent_blank=True)
  self.assertFalse(h.compare(before,after));self.assertTrue(h._output_settings_deferred)
  h._apply_pending_output_settings_for_next_slide();h._apply_output_settings.assert_called_once()
 def test_hymn_style_quiet_during_idle_with_retained_queue(self):
  before=document();after=copy.deepcopy(before);after['settings']['scene_styles']['hymn']['font_size']=80
  self.assertFalse(Host(idle=True).compare(before,after))
 def test_live_hymn_style_prompts_and_restoring_clears(self):
  before=document();after=copy.deepcopy(before);after['settings']['scene_styles']['hymn']['font_size']=80
  h=Host();self.assertTrue(h.compare(before,after));self.assertFalse(h.compare(before,before))
 def test_other_scene_and_unassigned_theme_are_quiet(self):
  before=document();after=copy.deepcopy(before);after['settings']['scene_styles']['bible']['font_size']=80
  after['settings']['theme_profiles']['cool']['color']='red'
  self.assertFalse(Host().compare(before,after))
 def test_assigned_theme_and_selected_component_prompt(self):
  before=document()
  for change in ('theme','component'):
   after=copy.deepcopy(before)
   if change=='theme':after['settings']['theme_profiles']['warm']['color']='red'
   else:after['component_visual_defaults']['card']['frame']['blur']=40
   self.assertTrue(Host().compare(before,after))
 def test_unused_component_and_library_version_do_not_prompt(self):
  before=document();after=copy.deepcopy(before);after['component_visual_defaults']['card']['unused']['blur']=40
  after['card_sizing_references']['hymn']=['v2']
  self.assertFalse(Host().compare(before,after))
 def test_idle_and_presentation_blank_changes_still_prompt(self):
  before=document();after=copy.deepcopy(before);after['settings']['idle_title']='Hello'
  self.assertTrue(Host(transparent_blank=True).compare(before,after))
  after=copy.deepcopy(before);after['settings']['presentation_transparent_blank_mode']='black'
  self.assertTrue(Host(transparent_blank=True).compare(before,after))
 def test_queue_visual_override_ignores_working_default(self):
  before=document();after=copy.deepcopy(before);after['settings']['scene_styles']['hymn']['card_id']='another'
  h=Host();h.queue[0]['visual_override']={'card_id':'frame'}
  self.assertFalse(h.compare(before,after))
 def test_inactive_fixed_presentation_choice_is_quiet(self):
  before=document();after=copy.deepcopy(before);after['settings']['presentation_appearance']['card_id']='another'
  self.assertFalse(Host().compare(before,after))
 def test_return_to_content_reveals_deferred_difference(self):
  before=document();after=copy.deepcopy(before);after['settings']['scene_styles']['hymn']['font_size']=80
  h=Host(transparent_blank=True);self.assertFalse(h.compare(before,after))
  h.state=SimpleNamespace(snapshot=lambda:{'content_type':'hymn'})
  self.assertTrue(h.compare(before,after))
if __name__=='__main__':unittest.main()
