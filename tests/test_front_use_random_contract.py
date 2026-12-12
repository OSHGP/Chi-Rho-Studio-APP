"""Production front visual controls, sticky Random, and resolved queue choices."""
import ast
import json
import os
import random
from pathlib import Path
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QEvent, QCoreApplication
from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QFormLayout, QLineEdit, QToolButton, QWidget, QHBoxLayout, QComboBox, QCheckBox
from PySide6.QtWidgets import QListWidget
from chi_rho_studio.control_reminders import set_control_reminder
from chi_rho_studio.filter_checklist import FilterChecklistMenu
from chi_rho_studio.queue_visual_settings import QUEUE_VISUAL_SETTINGS
from chi_rho_studio.scene_visual_filter import scene_visual_matches_filter
ROOT = Path(__file__).resolve().parents[1]
class InfoGroup(QGroupBox):
    def __init__(self, title):
        super().__init__(title); self.info_button = QLabel(self)
    def setInfoToolTip(self, text): self.setToolTip(text)
NAMES = {
    '_queue_thumbnail_directory', '_delete_active_queue_thumbnails',
    'remove_queue_item', 'clear_queue', '_clear_queue_contents', '_detach_empty_host_service_plan',
    '_refresh_front_scene_image_controls_for_queue_selection',
    '_encode_scene_visual_choice', '_decode_scene_visual_choice', '_normalize_front_scene_visual_choice',
    '_queue_scene_visual_choice', '_store_scene_visual_override', '_scene_style_with_queue_visual_overrides',
    '_default_front_scene_image_selection', '_normalize_front_scene_image_selections',
    '_capture_front_scene_image_selection', '_front_scene_image_filter_value',
    '_front_scene_image_filter_is_exact', '_front_scene_image_exact_keywords',
    '_set_front_scene_image_exact_keywords', '_front_scene_image_filter_state',
    '_front_scene_visuals', '_front_scene_visual_group', '_add_front_scene_visual_group_header',
    '_front_scene_visual_combo_choice', '_front_scene_image_choice_changed',
    '_front_media_visuals_visible', '_front_scene_image_group',
    '_populate_front_scene_image_filter', '_populate_front_scene_image_choice',
    '_refresh_front_scene_image_controls', '_choose_random_scene_image', '_nearest_queue_scene_image',
    '_apply_front_scene_image_selection', '_front_scene_image_filter_changed',
    '_front_scene_image_filter_text_changed', '_sync_front_scene_image_filter_checks'}
tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in NAMES]
ns = dict(Qt=Qt, json=json, random=random, QGroupBox=QGroupBox, QFormLayout=QFormLayout,
          QLabel=QLabel, QLineEdit=QLineEdit, QToolButton=QToolButton, QWidget=QWidget,
          QHBoxLayout=QHBoxLayout, QComboBox=QComboBox, QCheckBox=QCheckBox,
          FilterChecklistMenu=FilterChecklistMenu, _InfoGroupBox=InfoGroup,
          set_control_reminder=set_control_reminder, QUEUE_VISUAL_SETTINGS=QUEUE_VISUAL_SETTINGS,
          _configure_long_settings_combo=lambda _:None, _install_scene_image_thumbnail_tooltip=lambda _:None,
          _scene_visual_hover_preview_path=lambda *args:None, _set_scene_image_combo_preview=lambda *args:None,
          scene_visual_matches_filter=scene_visual_matches_filter, scene_visual_is_animated=lambda _:False,
          localized_scene_component_text=lambda tr, visual, key:visual.get(key,''),
          delete_queue_thumbnails=lambda *args:None,
          queue_digest=lambda queue:'empty-digest',
          delete_occurrence_thumbnail=lambda *args:None,
          QMessageBox=SimpleNamespace(information=lambda *args:None),
          QUEUE_BACKGROUND_VISUAL_STYLE_KEY='scene_background_visual_style')
module=ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0),
    ast.ClassDef(name='Front',bases=[],keywords=[],body=methods,decorator_list=[])],type_ignores=[])
exec(compile(ast.fix_missing_locations(module), '<Front Random>', 'exec'), ns)

class FrontRandomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        f=self.f=ns['Front']()
        f.i18n=SimpleNamespace(tr=lambda key, fallback, **values:fallback.format(**values))
        f.scene_styles={'bible':{},'hymn':{},'announcement':{'video_mode':'framed'}}
        f.workspace=SimpleNamespace(paths=SimpleNamespace(thumbnails=ROOT))
        f.guest_session_root=None; f._guest_bulk_thumbnail_ids=set()
        self.visuals=[{'id':name,'package_type':role+'_image','name':name,'keywords':[tag],'enabled':enabled}
                      for role in ('card','background') for name,tag,enabled in
                      [('match-a','test-frame',True),('match-b','test-frame',True),('disabled','test-frame',False),('other','other',True)]]
        f.template_manager=SimpleNamespace(list_scene_visuals=lambda role,enabled_only=False:
            [v for v in self.visuals if v['package_type']==role+'_image' and (not enabled_only or v['enabled'])])
        f._loading_session=False; f._save_session=lambda:None
        f._refresh_front_card_sizing_warning=lambda _kind:None
        f._random_scene_visual_cycles={};f.queue=[]
        f._front_scene_image_selections={}
        for kind in ('bible','hymn','announcement'):
            f._front_scene_image_group(kind);f._refresh_front_scene_image_controls(kind)
    def tearDown(self):
        for controls in self.f._front_scene_image_controls.values():
            controls['group'].deleteLater()
            if controls['card_label'] is None:
                controls['card'].deleteLater();controls['card_random'].deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
    def setup_random(self, kind, role):
        f=self.f;c=f._front_scene_image_controls[kind]
        c['filter'].setText('test-frame');f._front_scene_image_filter_changed(kind)
        c[role+'_random'].setChecked(True)
        return c
    def test_successive_additions_resolve_but_keep_random_checked(self):
        f=self.f;c=self.setup_random('hymn','card')
        items=[]
        for index in range(6):
            item=f._apply_front_scene_image_selection({'type':'hymn'},'hymn',insertion_index=len(f.queue))
            self.assertIn(item['scene_card_image_id'], {'match-a','match-b','other'})
            f.queue.append(item);items.append(item)
            f._refresh_front_scene_image_controls('hymn',queue_item=item)
            self.assertTrue(c['card_random'].isChecked())
            self.assertEqual(f._front_scene_visual_combo_choice(c['card'],'card'), 'card_image:'+item['scene_card_image_id'])
        self.assertNotEqual(items[0]['scene_card_image_id'],items[1]['scene_card_image_id'])
        # Loading/replaying a queued item shows its exact choice, without rerolling.
        f._refresh_front_scene_image_controls('hymn',queue_item=items[0])
        self.assertEqual(f._front_scene_visual_combo_choice(c['card'],'card'),'card_image:'+items[0]['scene_card_image_id'])
        style=f._scene_style_with_queue_visual_overrides('hymn',{},items[0])
        self.assertEqual(style['card_image_id'],items[0]['scene_card_image_id'])
        c['card_random'].setChecked(False)
        kept=f._apply_front_scene_image_selection({'type':'hymn'},'hymn')
        self.assertEqual(kept['scene_card_image_id'],items[0]['scene_card_image_id'])
    def test_roles_independent_and_preferences_survive_normalization(self):
        f=self.f;c=self.setup_random('bible','background')
        c['card'].setCurrentIndex(c['card'].findData('card_image:match-a'))
        item=f._apply_front_scene_image_selection({'type':'bible'},'bible')
        self.assertEqual(item['scene_card_image_id'],'match-a')
        self.assertIn(item['scene_background_image_id'],{'match-a','match-b','other'})
        restored=f._normalize_front_scene_image_selections(json.loads(json.dumps(f._front_scene_image_selections)))
        self.assertTrue(restored['bible']['background_random'])
        self.assertFalse(restored['bible']['card_random'])
        f._front_scene_image_selections=restored;f._refresh_front_scene_image_controls('bible',queue_item=item)
        self.assertTrue(c['background_random'].isChecked())
    def test_settings_random_defaults_and_front_dropdowns(self):
        f=self.f;f.scene_styles['bible']={'card_source':'image','card_image_style':'random'}
        f._refresh_front_scene_image_controls('bible',use_defaults=True)
        c=f._front_scene_image_controls['bible']
        self.assertTrue(c['card_random'].isChecked())
        for controls in f._front_scene_image_controls.values():
            for role in ('card','background'):
                self.assertEqual(controls[role].findData('__random__'),-1)
        # The checkbox occupies the row immediately below its selector.
        form=c['group'].layout()
        row,_=form.getWidgetPosition(c['card'])
        random_row,_=form.getWidgetPosition(c['card_random'])
        self.assertEqual(random_row,row+1)
    def test_media_framed_fullscreen_blank_and_no_card_override(self):
        f=self.f;c=self.setup_random('announcement','background')
        self.assertTrue(c['card_random'].isHidden())
        self.assertFalse(c['group'].isHidden())
        item=f._apply_front_scene_image_selection({'type':'media'},'announcement')
        self.assertIn('scene_background_image_id',item)
        self.assertNotIn('scene_card_image_id',item)
        f.scene_styles['announcement']['video_mode']='fullscreen'
        f._refresh_front_scene_image_controls('announcement',queue_item=item)
        self.assertTrue(c['group'].isHidden())
        self.assertEqual(f._apply_front_scene_image_selection({'type':'media'},'announcement'),{'type':'media'})
        f.scene_styles['announcement']['video_mode']='framed'
        f._refresh_front_scene_image_controls('announcement',queue_item={'type':'transparent_blank'})
        self.assertTrue(c['group'].isHidden())
    def test_empty_and_single_eligible_random_pool(self):
        f=self.f;c=self.setup_random('bible','card')
        c['filter'].setText('not-present')
        item=f._apply_front_scene_image_selection({'type':'bible'},'bible')
        self.assertIn(item['scene_card_image_id'], {'match-a','match-b','other'})
        c['filter'].setText('other')
        item=f._apply_front_scene_image_selection({'type':'bible'},'bible')
        self.assertIn(item['scene_card_image_id'], {'match-a','match-b','other'})


    def test_shared_filter_falls_back_independently_without_disabled_items(self):
        f=self.f;c=f._front_scene_image_controls['bible']
        for role in ('card','background'):
            c[role+'_random'].setChecked(True)
        for matching_role in ('card','background'):
            for visual in self.visuals:
                role=visual['package_type'].removesuffix('_image')
                visual['keywords']=['role-only' if role==matching_role or not visual['enabled'] else 'other']
            for exact in (False, True):
                if exact:
                    f._set_front_scene_image_exact_keywords('bible',['role-only'])
                else:
                    f._set_front_scene_image_exact_keywords('bible',[])
                    c['filter'].setText('role-only')
                for _ in range(6):
                    item=f._apply_front_scene_image_selection({'type':'bible'},'bible')
                    for role in ('card','background'):
                        self.assertIn(item['scene_'+role+'_image_id'],{'match-a','match-b','other'})
        # An empty enabled library must not fall back to a disabled image.
        for visual in self.visuals: visual['enabled']=False
        item=f._apply_front_scene_image_selection({'type':'bible'},'bible')
        self.assertNotIn('scene_card_image_id',item)
        self.assertNotIn('scene_background_image_id',item)


    def test_random_requires_two_enabled_visuals_per_role(self):
        f=self.f;c=self.setup_random('bible','card')
        c['background_random'].setChecked(True)
        for visual in self.visuals:
            if visual['package_type']=='card_image':
                visual['enabled']=visual['id']=='match-a'
        f._refresh_front_scene_image_controls('bible')
        self.assertFalse(c['card_random'].isEnabled())
        self.assertFalse(c['card_random'].isChecked())
        self.assertTrue(c['background_random'].isEnabled())
        self.assertTrue(c['background_random'].isChecked())
        for visual in self.visuals:
            if visual['package_type']=='card_image' and visual['id']=='match-b':
                visual['enabled']=True
        f._refresh_front_scene_image_controls('bible')
        self.assertTrue(c['card_random'].isEnabled())
        self.assertFalse(c['card_random'].isChecked())
        c['card_random'].setChecked(True)
        c['filter'].setText('not-present')
        f._front_scene_image_filter_changed('bible')
        self.assertTrue(c['card_random'].isEnabled())
        item=f._apply_front_scene_image_selection({'type':'bible'},'bible')
        self.assertIn(item['scene_card_image_id'],{'match-a','match-b'})
        for visual in self.visuals: visual['enabled']=False
        f._refresh_front_scene_image_controls('bible')
        for role in ('card','background'):
            self.assertFalse(c[role+'_random'].isEnabled())
            self.assertFalse(c[role+'_random'].isChecked())


    def test_shared_cycles_ignore_front_filters_and_exhaust_before_refill(self):
        f=self.f
        for role in ('card','background'):
            self.visuals.append({'id':'fourth','package_type':role+'_image',
                'name':'fourth','keywords':['fourth'],'enabled':True})
        for kind in ('bible','hymn','announcement'):
            c=f._front_scene_image_controls[kind]
            c['card_random'].setChecked(True)
            c['background_random'].setChecked(True)
        cards=[];backgrounds=[]
        for index in range(16):
            kind=('hymn','bible','hymn','hymn')[index%4]
            c=f._front_scene_image_controls[kind]
            c['filter'].setText(('test-frame','other','fourth','missing')[index%4])
            item=f._apply_front_scene_image_selection({'type':kind},kind,insertion_index=len(f.queue))
            f.queue.append(item)
            cards.append(item['scene_card_image_id'])
            backgrounds.append(item['scene_background_image_id'])
        expected={'match-a','match-b','other','fourth'}
        for draws in (cards,backgrounds):
            for start in range(0,16,4): self.assertEqual(set(draws[start:start+4]),expected)
            self.assertTrue(all(a!=b for a,b in zip(draws,draws[1:])))
        # Framed Media draws from the same Background cycle, not a third pool.
        media=f._apply_front_scene_image_selection({'type':'media'},'announcement')
        self.assertNotEqual(media['scene_background_image_id'],backgrounds[-1])
        self.assertEqual(len(f._random_scene_visual_cycles['background']['remaining']),3)
        self.assertEqual(f._random_scene_visual_cycles['card']['remaining'],[])

    def test_manual_disabled_choice_and_queue_selection_do_not_consume_cycles(self):
        import copy
        f=self.f;c=self.setup_random('hymn','card')
        item=f._apply_front_scene_image_selection({'type':'hymn'},'hymn')
        before=copy.deepcopy(f._random_scene_visual_cycles)
        f._refresh_front_scene_image_controls('hymn',queue_item=item)
        c['card_random'].setChecked(False)
        c['filter'].setText('test-frame');f._front_scene_image_filter_changed('hymn')
        index=c['card'].findData('card_image:disabled')
        self.assertGreaterEqual(index,0)
        c['card'].setCurrentIndex(index)
        manual=f._apply_front_scene_image_selection({'type':'hymn'},'hymn')
        self.assertEqual(manual['scene_card_image_id'],'disabled')
        self.assertEqual(f._random_scene_visual_cycles,before)

    def test_enabled_changes_preserve_unused_choices_and_other_role(self):
        import copy
        f=self.f
        first=f._choose_random_scene_image('bible','card_image','missing')
        f._choose_random_scene_image('hymn','background_image','other')
        background=copy.deepcopy(f._random_scene_visual_cycles['background'])
        card=f._random_scene_visual_cycles['card']
        removed=card['remaining'][0]
        removed_id=removed.split(':',1)[1]
        for v in self.visuals:
            if v['package_type']=='card_image' and v['id']==removed_id: v['enabled']=False
        self.visuals.append({'id':'new','package_type':'card_image','name':'new',
                            'keywords':[],'enabled':True})
        expected=(set(card['remaining'])-{removed})|{'card_image:new'}
        draws={f._choose_random_scene_image(kind,'card_image','test-frame')
               for kind in ('hymn','bible')}
        self.assertEqual(draws,expected)
        self.assertNotIn(first,draws)
        self.assertEqual(f._random_scene_visual_cycles['background'],background)


    def prepare_clear_queue(self):
        f=self.f
        f._is_guest_plan=lambda:False
        f._confirm_clear_queue=lambda:True
        f._refresh_service_plan_template_actions=lambda:None
        f._cancel_quick_recall_for_manual_queue_take=lambda:None
        f._cancel_all_queue_thumbnail_jobs=lambda:None
        f._refresh_queue_labels=lambda *args,**kwargs:None
        f._reconcile_detached_media=lambda:None
        f._reset_live_outputs_to_idle=lambda:None
        f.queue_list=SimpleNamespace(clear=lambda:None,currentRow=lambda:-1)
        f.current_queue_index=-1
        f.queue=[{'type':'hymn','scene_card_image_id':'match-a'}]
        return f

    def test_clear_queue_resets_selectors_and_restores_scene_random_defaults(self):
        f=self.prepare_clear_queue()
        f.scene_styles['bible']={'card_source':'image','card_image_style':'random'}
        f.scene_styles['hymn']={'background_source':'image','background_image_style':'random'}
        f.scene_styles['announcement']={'video_mode':'framed','background_source':'image',
                                      'background_image_style':'random'}
        for kind,c in f._front_scene_image_controls.items():
            for role in ('card','background'):
                c[role].setCurrentIndex(c[role].findData(role+'_image:match-a'))
                c[role+'_random'].setChecked(True)
            f._capture_front_scene_image_selection(kind,save=False)
        saved=[]
        f._save_session=lambda:saved.append(json.loads(json.dumps(f._front_scene_image_selections)))
        f.clear_queue()
        self.assertEqual(f.queue,[])
        self.assertEqual(f.current_queue_index,-1)
        expected={'bible':(True,False),'hymn':(False,True),'announcement':(False,True)}
        for kind,c in f._front_scene_image_controls.items():
            for role in ('card','background'):
                self.assertEqual(f._front_scene_visual_combo_choice(c[role],role),'__default__')
            self.assertEqual((c['card_random'].isChecked(),c['background_random'].isChecked()),expected[kind])
        self.assertEqual(len(saved),1)
        self.assertEqual(saved[0]['bible']['card'],'__default__')
        self.assertTrue(saved[0]['bible']['card_random'])
        # Scene Random still cannot activate below the two-enabled threshold.
        for v in self.visuals: v['enabled']=False
        f.clear_queue()
        for c in f._front_scene_image_controls.values():
            for role in ('card','background'):
                self.assertFalse(c[role+'_random'].isChecked())
                self.assertFalse(c[role+'_random'].isEnabled())

    def test_canceled_clear_keeps_working_visual_choices(self):
        f=self.prepare_clear_queue();f.current_queue_index=0
        f._confirm_clear_queue=lambda:False
        f.state=SimpleNamespace(snapshot=lambda:{'content_type':'announcement',
                                  'media_kind':'video','video_url':'local-video'})
        c=f._front_scene_image_controls['hymn']
        c['card'].setCurrentIndex(c['card'].findData('card_image:match-a'))
        c['card_random'].setChecked(True)
        f.clear_queue()
        self.assertEqual(len(f.queue),1)
        self.assertEqual(f._front_scene_visual_combo_choice(c['card'],'card'),'card_image:match-a')
        self.assertTrue(c['card_random'].isChecked())


    def prepare_remove_queue(self, items):
        f=self.prepare_clear_queue()
        f.queue=items
        f.queue_list=QListWidget(f._front_scene_image_controls['bible']['group'])
        f.queue_list.addItems([item['type'] for item in items])
        f.queue_list.setCurrentRow(0)
        f._queue_selection_changed=lambda _row:None
        f._refresh_local_html_preload=lambda:None
        f._cancel_queue_thumbnail_job=lambda item:None
        for kind,c in f._front_scene_image_controls.items():
            for role in ('card','background'):
                c[role].setCurrentIndex(c[role].findData(role+'_image:match-a'))
                c[role+'_random'].setChecked(False)
            f._capture_front_scene_image_selection(kind,save=False)
        return f

    def test_remove_last_of_each_type_resets_only_its_tab_before_save(self):
        for removed_type in ('bible','hymn','media','announcement'):
            kind='announcement' if removed_type in ('media','announcement') else removed_type
            with self.subTest(removed_type=removed_type):
                other_kind='hymn' if kind!='hymn' else 'bible'
                f=self.prepare_remove_queue([{'type':removed_type},{'type':other_kind}])
                f.scene_styles[kind].update(background_source='image',background_image_style='random')
                saved=[]
                f._save_session=lambda:saved.append(json.loads(json.dumps(f._front_scene_image_selections)))
                f.remove_queue_item()
                for tab,c in f._front_scene_image_controls.items():
                    expected='__default__' if tab==kind else 'background_image:match-a'
                    self.assertEqual(f._front_scene_visual_combo_choice(c['background'],'background'),expected)
                    self.assertEqual(c['background_random'].isChecked(),tab==kind)
                self.assertEqual(saved[0][kind]['background'],'__default__')
                self.assertTrue(saved[0][kind]['background_random'])
                self.assertEqual(len(f.queue),1)

    def test_remove_with_same_type_remaining_keeps_working_choices(self):
        for first,second,kind in (('bible','bible','bible'),('hymn','hymn','hymn'),
                                  ('media','announcement','announcement')):
            with self.subTest(kind=kind):
                f=self.prepare_remove_queue([{'type':first},{'type':second}])
                c=f._front_scene_image_controls[kind]
                f.remove_queue_item()
                self.assertEqual(f._front_scene_visual_combo_choice(c['background'],'background'),'background_image:match-a')
                self.assertFalse(c['background_random'].isChecked())

    def test_remove_last_live_video_restores_only_media_visual_defaults(self):
        f = self.prepare_remove_queue([{"type": "media", "media_kind": "video"}])
        f.scene_styles["announcement"].update(
            background_source="image", background_image_style="random"
        )
        controls = f._front_scene_image_controls
        controls["hymn"]["card_random"].setChecked(True)
        before = json.loads(json.dumps(f._front_scene_image_selections))
        self.assertEqual(before["announcement"]["background"], "background_image:match-a")
        self.assertFalse(before["announcement"]["background_random"])
        saved = []
        f._save_session = lambda: saved.append(json.loads(json.dumps(f._front_scene_image_selections)))
        f.current_queue_index = 0
        f.state = SimpleNamespace(
            snapshot=lambda: {"content_type": "announcement", "media_kind": "video", "video_url": "local-video"},
            announcement_stop=lambda: None,
        )
        f.remove_queue_item()

        self.assertEqual(f.queue, [])
        self.assertEqual(f.current_queue_index, -1)
        media = controls["announcement"]
        self.assertEqual(f._front_scene_visual_combo_choice(media["background"], "background"), "__default__")
        self.assertTrue(media["background_random"].isChecked())
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["announcement"]["background"], "__default__")
        self.assertTrue(saved[0]["announcement"]["background_random"])
        for kind in ("bible", "hymn"):
            self.assertEqual(saved[0][kind], before[kind])
            for role in ("card", "background"):
                self.assertEqual(f._front_scene_visual_combo_choice(controls[kind][role], role), before[kind][role])
                self.assertEqual(controls[kind][role + "_random"].isChecked(), before[kind][role + "_random"])

    def test_remove_with_no_selected_row_preserves_queue_and_working_visuals(self):
        f = self.prepare_remove_queue([{"type": "media", "media_kind": "video"}, {"type": "hymn"}])
        controls = f._front_scene_image_controls
        controls["announcement"]["background_random"].setChecked(True)
        controls["bible"]["card_random"].setChecked(True)

        def working_visuals():
            return {
                (kind, role): (f._front_scene_visual_combo_choice(tab[role], role),
                               tab[role + "_random"].isChecked())
                for kind, tab in controls.items() for role in ("card", "background")
            }

        queue_before = [item.copy() for item in f.queue]
        visuals_before = working_visuals()
        selections_before = json.loads(json.dumps(f._front_scene_image_selections))
        saved = []
        f._save_session = lambda: saved.append(True)
        f.queue_list.setCurrentRow(-1)
        self.assertEqual(f.queue_list.currentRow(), -1)
        f.remove_queue_item()
        self.assertEqual(f.queue, queue_before)
        self.assertEqual(working_visuals(), visuals_before)
        self.assertEqual(f._front_scene_image_selections, selections_before)
        self.assertEqual(saved, [])

if __name__=='__main__':unittest.main()
