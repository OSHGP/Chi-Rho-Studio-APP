import ast
import copy
import importlib.util
from pathlib import Path
import threading
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('gradient_timeline', ROOT/'chi_rho_studio/gradient_timeline.py')
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
GradientTimeline = module.GradientTimeline

class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.timeline = GradientTimeline(lambda: self.now)
        self.state = dict(background_motion_speed=1, background_animate=True,
                          background_capabilities={'reduced_motion': True})

    def sample(self):
        return self.timeline.sample(self.state, 1000+self.now)

    def test_late_join_and_repeated_samples_do_not_reset_phase(self):
        self.sample(); self.now=45
        first=self.sample(); second=self.sample()
        self.assertEqual(first,second); self.assertAlmostEqual(first['phase'],.5)
        self.now=90; self.assertAlmostEqual(self.sample()['phase'],1)

    def test_pause_resume_and_speed_preserve_position(self):
        self.sample(); self.now=45
        self.state['background_animate']=False
        held=self.sample(); self.now=100
        self.assertEqual(self.sample()['phase'],held['phase'])
        self.state.update(background_animate=True,background_motion_speed=100)
        self.assertEqual(self.sample()['phase'],held['phase'])
        self.now=106; self.assertAlmostEqual(self.sample()['phase'],1.5)
        self.state['background_reduced_motion']=True
        self.assertAlmostEqual(self.sample()['rate'],1/12)

    def test_visibility_does_not_stop_shared_clock(self):
        self.sample(); self.now=45
        self.state.update(idle=True,overlay_visible=False,background_id='stars')
        self.assertAlmostEqual(self.sample()['phase'],.5)
        self.now=90;self.assertAlmostEqual(self.sample()['phase'],1)

    def test_bad_speed_is_bounded(self):
        for speed in ['bad',None,float('nan'),float('inf'),-10,1000]:
            self.state['background_motion_speed']=speed
            self.assertTrue(1/90 <= self.sample()['rate'] <= 1/6)

    def test_production_snapshot_does_not_change_revisions_or_saved_state(self):
        tree=ast.parse((ROOT/'chi_rho_studio/state.py').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='OutputState')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='snapshot')
        ns=dict(copy=copy,time=SimpleNamespace(time=lambda:1000+self.now))
        exec(compile(ast.Module(body=[method],type_ignores=[]),'<snapshot>','exec'),ns)
        saved=dict(self.state,revision=12,content_revision=7)
        owner=SimpleNamespace(_lock=threading.RLock(),_state=saved.copy(),_gradient_timeline=self.timeline)
        ns['snapshot'](owner);self.now=45
        snap=ns['snapshot'](owner)
        self.assertEqual(owner._state,saved)
        self.assertAlmostEqual(snap['gradient_timeline']['phase'],.5)
        self.assertEqual((snap['revision'],snap['content_revision']),(12,7))

class StateIntegrationTests(unittest.TestCase):
    def test_setters_pause_at_change_and_clone_remains_independent(self):
        from chi_rho_studio.state import OutputState
        now = [0.0]
        state = OutputState()
        state._gradient_timeline = GradientTimeline(lambda: now[0])
        background = dict(id='gradient', capabilities={'reduced_motion': True})
        style = dict(background_animate=True, background_motion_speed=1)
        state.set_scene_style(style, background, {})
        now[0] = 45
        state.set_scene_style(dict(style, background_animate=False), background, {})
        now[0] = 90
        self.assertAlmostEqual(state.snapshot()['gradient_timeline']['phase'], .5)
        cloned = state.clone()
        cloned.set_scene_components(background, {}, True, 'scroll', 'right_to_left', 0, 100)
        now[0] = 96
        self.assertAlmostEqual(cloned.snapshot()['gradient_timeline']['phase'], 1.5)
        self.assertAlmostEqual(state.snapshot()['gradient_timeline']['phase'], .5)
        self.assertNotIn('gradient_timeline', state.presentation_snapshot())

if __name__=='__main__': unittest.main()
