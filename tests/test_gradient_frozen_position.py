"""Exercise draft capture, disk persistence, output and production dialog methods.

Dialog widgets are small test doubles; real CEF/Qt visual acceptance is separate.
"""
import ast
import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest

from chi_rho_studio.gradient_timeline import GradientDraft, GradientTimeline, normalize_gradient_phase
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.queue_visual_settings import store_queue_visual_values, apply_queue_visual_settings
from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]
BUNDLED = ROOT / 'chi_rho_studio/component_packages/bundled'

class Check:
    def __init__(self, checked): self.checked = checked
    def isChecked(self): return self.checked
class OtherWidget: pass
class DialogBase:
    def done(self, result): self.result = result

# Execute the actual dialog methods without importing the entire GUI application.
TREE = ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
CLS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name=='ScenePackageDetailsDialog')
METHODS = {'values', '_schedule_live_preview_update', '_live_preview_state', '_navigate', '_finish', 'done'}
node = ast.ClassDef(name='Details', bases=[ast.Name(id='DialogBase',ctx=ast.Load())], keywords=[],
                    body=[n for n in CLS.body if isinstance(n, ast.FunctionDef) and n.name in METHODS], decorator_list=[])
ns = dict(DialogBase=DialogBase, QCheckBox=Check, QSlider=OtherWidget,
          QComboBox=OtherWidget, QSpinBox=OtherWidget, ColorPickerField=OtherWidget)
exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])), '<production Details>', 'exec'),ns)
Details = ns['Details']

class FrozenPositionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.manager = TemplateManager(Path(self.tmp.name), BUNDLED)
        self.component = self.manager.get_background('gradient')
        self.now = 0

    def draft(self, phase=0): return GradientDraft(phase, lambda: self.now)

    def test_capture_does_not_drift_when_save_is_delayed(self):
        d=self.draft(); moving=dict(animate=True,motion_speed=1)
        d.update(moving,{})
        self.now=45; held=d.update(dict(moving,animate=False),{})
        self.assertAlmostEqual(held['gradient_phase'],.5)
        self.now=500
        self.assertEqual(d.update(dict(held,intensity=80),{})['gradient_phase'],.5)
        self.assertEqual(d.snapshot['rate'],0)
        d.update(dict(held,animate=True),{});self.now=590
        d.update(dict(held,animate=True),{})
        self.assertAlmostEqual(d.snapshot['phase'],1.5)

    def test_save_reload_and_new_output_share_captured_position(self):
        values=dict(self.component['visual_defaults'],animate=False,gradient_phase=2.375)
        self.manager.update_component_visual_defaults('background','gradient',values)
        restarted=TemplateManager(Path(self.tmp.name),BUNDLED)
        restored=restarted.get_background('gradient')['visual_defaults']
        self.assertEqual(restored['gradient_phase'],2.375)
        d=self.draft(restored['gradient_phase']);d.update(restored,{})
        self.assertEqual(d.snapshot['phase'],2.375)
        state=OutputState()
        state.set_scene_style(dict(background_animate=False,background_gradient_phase=restored['gradient_phase']),self.component,{})
        self.assertEqual(state.snapshot()['gradient_timeline']['phase'],2.375)
        state.set_presentation_appearance(dict(background_mode='fixed',background_id='gradient',background_animate=False,background_gradient_phase=2.375),self.component,{})
        self.assertEqual(state.snapshot()['presentation_background_gradient_phase'],2.375)

    def test_draft_and_cancel_do_not_mutate_library_or_live_output(self):
        before=self.manager.get_background('gradient')['visual_defaults']
        output=OutputState(); saved=copy.deepcopy(output._state)
        d=self.draft();d.update(dict(animate=True,motion_speed=1),{})
        self.now=45;d.update(dict(animate=False,motion_speed=1),{})
        del d
        self.assertEqual(self.manager.get_background('gradient')['visual_defaults'],before)
        self.assertEqual(output._state,saved)

    def test_queue_round_trip_keeps_own_phase_separate_from_library(self):
        item={'scene_background_id':'gradient'}
        store_queue_visual_values(self.manager,item,'background','gradient',dict(animate=False,gradient_phase=3.75))
        item=json.loads(json.dumps(item))
        style=apply_queue_visual_settings(self.manager,item,{'background_id':'gradient'})
        self.assertEqual(style['background_gradient_phase'],3.75)
        self.assertFalse(style['background_animate'])
        self.assertEqual(self.manager.get_background('gradient')['visual_defaults']['gradient_phase'],0)

    def test_invalid_phase_and_other_backgrounds(self):
        for value in [None,'bad',float('inf'),float('nan'),-1]:
            self.assertEqual(normalize_gradient_phase(value),0)
        self.assertEqual(normalize_gradient_phase(102.375),2.375)
        for component in [dict(id='stars',built_in=True),dict(id='gradient',built_in=False)]:
            values=self.manager._normalize_background_visual_defaults(component,{'gradient_phase':12})
            self.assertNotIn('gradient_phase',values)

    def make_dialog(self):
        dialog=Details();dialog.component=copy.deepcopy(self.component)
        dialog.component['visual_defaults']['motion_speed']=1
        dialog._gradient_draft=self.draft()
        dialog.metadata_editable=False;dialog.visual_defaults_group=object()
        dialog.visual_default_widgets={'animate':Check(True)}
        for name in ['title_entry','author_entry','description_entry','keywords_entry','enabled_check']:
            setattr(dialog,name,None)
        dialog.live_preview_panel=SimpleNamespace(schedule_update=lambda:None)
        dialog._validate=lambda:True
        dialog._shutdown_live_preview=lambda:setattr(dialog,'live_preview_panel',None)
        dialog._preview_state_provider=lambda component,values:dict(background_id='gradient',background_gradient_phase=values['gradient_phase'])
        dialog.values()
        return dialog

    def stop_dialog(self, dialog):
        self.now=45;dialog.visual_default_widgets['animate'].checked=False
        dialog._schedule_live_preview_update()
        self.now=200

    def test_save_after_preview_shutdown_keeps_capture(self):
        dialog=self.make_dialog();self.stop_dialog(dialog)
        dialog._finish(1)
        self.assertIsNone(dialog.live_preview_panel)
        self.assertEqual(dialog.result,1)
        self.assertEqual(dialog.values()['visual_defaults']['gradient_phase'],.5)

    def test_prev_next_payload_commits_before_navigation_and_close_does_not_undo(self):
        for direction in [-1,1]:
            with self.subTest(direction=direction):
                self.now=0;dialog=self.make_dialog();self.stop_dialog(dialog);events=[]
                def navigate(step,values):
                    self.manager.update_component_visual_defaults('background','gradient',values['visual_defaults'])
                    events.append(('save',step,values['visual_defaults']['gradient_phase']))
                    return {'component':{'id':'next'}}
                dialog.navigation_callback=navigate
                dialog.load_component=lambda **kw:events.append(('load',kw['component']['id']))
                dialog._navigate(direction)
                dialog.done(0)  # Window close/reject has no commit path.
                self.assertEqual(events,[('save',direction,.5),('load','next')])
                self.assertEqual(self.manager.get_background('gradient')['visual_defaults']['gradient_phase'],.5)

    def test_failed_navigation_keeps_draft_and_no_next_item(self):
        dialog=self.make_dialog();self.stop_dialog(dialog);loaded=[]
        dialog.navigation_callback=lambda *args:None
        dialog.load_component=lambda **kw:loaded.append(kw)
        dialog._navigate(1)
        self.assertFalse(loaded)
        self.assertEqual(dialog.values()['visual_defaults']['gradient_phase'],.5)

    def test_late_preview_response_calibrates_without_mutating_draft(self):
        tree=ast.parse((ROOT/'chi_rho_studio/server.py').read_text())
        branch=next(n for n in ast.walk(tree) if isinstance(n,ast.If)
                    and isinstance(n.test,ast.Compare)
                    and any(isinstance(x,ast.Constant) and x.value=='/api/settings-preview-state' for x in n.test.comparators))
        fn=ast.FunctionDef(name='get',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='self')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=[branch],decorator_list=[])
        env=dict(path='/api/settings-preview-state',query={'token':['test']},copy=copy,time=SimpleNamespace(time=lambda:5000))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'<production HTTP branch>','exec'),env)
        original=dict(revision=7,server_time=1000,gradient_preview_timeline=dict(phase=.5,rate=.1,timestamp=1000))
        responses=[]
        server=SimpleNamespace(settings_preview_lock=threading.RLock(),settings_preview_states={'test':original})
        env['get'](SimpleNamespace(server=server,_json=lambda value:responses.append(value)))
        self.assertEqual(responses[0]['server_time'],5000)
        self.assertEqual(responses[0]['gradient_preview_timeline']['timestamp'],1000)
        self.assertEqual(original['server_time'],1000)
        self.assertEqual(original['revision'],7)

    def test_preview_publishes_isolated_clock_and_saved_seed(self):
        dialog=self.make_dialog();self.stop_dialog(dialog)
        state=dialog._live_preview_state()
        self.assertEqual(state['background_gradient_phase'],.5)
        self.assertEqual(state['gradient_preview_timeline']['phase'],.5)
        self.assertEqual(state['gradient_preview_timeline']['rate'],0)
        self.assertNotIn('gradient_timeline',state)

if __name__=='__main__': unittest.main()
