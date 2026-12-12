"""Refresh only affected queue previews while preserving occurrence and live ownership."""
from __future__ import annotations
import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())

def method(name):
    node = next(n for n in ast.walk(TREE) if isinstance(n,ast.FunctionDef) and n.name==name)
    ns = {'CONTENT_TYPES':('bible','hymn','announcement'), 'json':json,
          'occurrence_id':lambda item: item['occurrence_id'],
          '_scene_style_with_background_visual_defaults':lambda manager,kind,style: {
              **style, **manager.defaults.get(style.get('card_id'),{})},
          'delete_occurrence_thumbnail':lambda root,item: root.deleted.append(item['occurrence_id'])}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])), 'main_window.py','exec'),ns)
    return ns[name]

class Harness:
    _queue_thumbnail_appearance_signatures = method('_queue_thumbnail_appearance_signatures')
    _refresh_queue_thumbnails_after_settings = method('_refresh_queue_thumbnails_after_settings')
    _scene_style_with_queue_visual_overrides = method('_scene_style_with_queue_visual_overrides')
    def __init__(self):
        self.queue = [{'type':'bible','occurrence_id':'b','card':'linen'},
                      {'type':'hymn','occurrence_id':'h','card':'frame'},
                      {'type':'media','occurrence_id':'m','media_id':'movie'},
                      {'type':'transparent_blank','occurrence_id':'blank'}]
        self.scene_styles = {kind:{'card_width':80,'card_id':'default','font_size':50,
                                   'obs_scene':'Scene','image_filter':''}
                             for kind in ('bible','hymn','announcement')}
        self.theme_profiles = {'sanctuary':{'name':'Sanctuary','primary':'#123456'},
                               'unused':{'primary':'#ABCDEF'}}
        self.theme_assignments = {}
        self.scroll_mode='continuous';self.context_opacity=40
        self.template_manager = SimpleNamespace(defaults={})
        self.workspace = SimpleNamespace(paths=SimpleNamespace(thumbnails=SimpleNamespace(deleted=[])))
        self.queue_previews_enabled=True
        self.cancelled=[];self.scheduled=[]
        self.live_state={'content':'Live slide','revision':42}
        self._cancel_queue_thumbnail_job=lambda item:self.cancelled.append(item['occurrence_id'])
        self._schedule_queue_thumbnail=lambda item:self.scheduled.append(copy.deepcopy(item))
        self._queue_scene_visual_choice=lambda item,role:item.get(role,'')
        self._decode_scene_visual_choice=lambda choice:('card',choice)

    def refresh(self,before,enabled=True):
        self._refresh_queue_thumbnails_after_settings(before,previews_enabled_before=enabled)

class RefreshTests(unittest.TestCase):
    def test_changed_hymn_size_refreshes_only_hymn_and_preserves_queue_live(self):
        h=Harness();before=h._queue_thumbnail_appearance_signatures()
        queue=copy.deepcopy(h.queue);live=copy.deepcopy(h.live_state)
        h.scene_styles['hymn']['card_width']=95
        h.refresh(before)
        self.assertEqual(h.cancelled,['h'])
        self.assertEqual(h.workspace.paths.thumbnails.deleted,['h'])
        self.assertEqual([i['occurrence_id'] for i in h.scheduled],['h'])
        self.assertEqual(h.scheduled[0]['card'],'frame')
        self.assertEqual(h.queue,queue);self.assertEqual(h.live_state,live)

    def test_unchanged_and_nonvisual_edits_do_not_rebuild(self):
        h=Harness();before=h._queue_thumbnail_appearance_signatures()
        h.refresh(before)
        h.scene_styles['hymn'].update(obs_scene='Another scene',image_filter='Christmas',
                                      hymn_title_page_mode='title',card_auto_width_basis='new basis')
        h.theme_profiles['sanctuary']['name']='Renamed theme'
        h.theme_profiles['unused']['primary']='#FFFFFF'
        h.presentation_appearance={'card_width':100}
        h.refresh(before)
        self.assertEqual(h.scheduled,[]);self.assertEqual(h.cancelled,[])

    def test_queued_override_ignores_scene_card_default_change(self):
        h=Harness();before=h._queue_thumbnail_appearance_signatures()
        h.scene_styles['hymn']['card_id']='another_default'
        h.refresh(before)
        self.assertEqual(h.scheduled,[])

    def test_assigned_theme_refreshes_matching_role(self):
        h=Harness();h.theme_assignments['hymn']='unused'
        before=h._queue_thumbnail_appearance_signatures()
        h.theme_profiles['unused']['primary']='#FFFFFF'
        h.refresh(before)
        self.assertEqual([i['occurrence_id'] for i in h.scheduled],['h'])

    def test_component_details_defaults_are_detected(self):
        h=Harness();before=h._queue_thumbnail_appearance_signatures()
        h.template_manager.defaults['frame']={'card_frost':80}
        h.refresh(before)
        self.assertEqual([i['occurrence_id'] for i in h.scheduled],['h'])

    def test_disabled_previews_invalidate_stale_cache_without_jobs(self):
        h=Harness();before=h._queue_thumbnail_appearance_signatures()
        h.queue_previews_enabled=False;h.scene_styles['hymn']['font_size']=70
        h.refresh(before)
        self.assertEqual(h.workspace.paths.thumbnails.deleted,['h'])
        self.assertEqual(h.scheduled,[])
        before=h._queue_thumbnail_appearance_signatures();h.queue_previews_enabled=True
        h.refresh(before,enabled=False)
        self.assertEqual([i['occurrence_id'] for i in h.scheduled],['b','h','m'])

    def test_refresh_is_before_cancel_return_after_dialog_closes(self):
        node=next(n for n in ast.walk(TREE) if isinstance(n,ast.FunctionDef) and n.name=='_open_settings_at')
        source=ast.unparse(node)
        self.assertLess(source.index('thumbnail_appearance_before ='),source.index('dialog.exec()'))
        self.assertLess(source.index('dialog.exec()'),source.index('self._refresh_queue_thumbnails_after_settings('))
        self.assertLess(source.index('self._refresh_queue_thumbnails_after_settings('),source.index('if result !='))

if __name__=='__main__':unittest.main()
