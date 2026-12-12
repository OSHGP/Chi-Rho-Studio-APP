"""Exercise the native correction decision without initializing Qt/decoders."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/native_video.py'
tree = ast.parse(source.read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'NativeVideoOutput')
methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in {'_allow_native_position_correction','_note_native_sync_tick'}]
clock = SimpleNamespace(now=0.0)
namespace = {'time': SimpleNamespace(monotonic=lambda: clock.now)}
exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), str(source), 'exec'), namespace)
correct = namespace['_allow_native_position_correction']
note_tick = namespace['_note_native_sync_tick']

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        clock.now = 0.0
        self.player = SimpleNamespace(role='preview', _last_preview_seek_at=float('-inf'), _preview_drift_since=None, _native_sync_seen_at=None, _native_recovery_until=0.0)

    def allow(self, drift=2000, force=False, playing=True):
        return correct(self.player, force=force, drift_ms=drift, tolerance_ms=120, playing=playing)

    def test_reproduced_repeated_seek_sequence_waits_for_recovery(self):
        self.assertTrue(self.allow())
        for moment in (.143, .286, .430, .578, .728, .879):
            clock.now = moment
            self.assertFalse(self.allow())
        clock.now = 1.0
        self.assertTrue(self.allow())

    def test_explicit_restart_and_scrub_bypass_recovery(self):
        self.assertTrue(self.allow(force=True))
        clock.now = .05
        self.assertTrue(self.allow(force=True, drift=0))
        self.assertFalse(self.allow())

    def test_recovered_playback_does_not_seek_again(self):
        self.assertTrue(self.allow())
        clock.now = 2
        self.assertFalse(self.allow(drift=50))

    def test_sustained_drift_eventually_corrected(self):
        self.assertTrue(self.allow(drift=2000))
        clock.now = .999
        self.assertFalse(self.allow(drift=2000))
        clock.now = 1
        self.assertTrue(self.allow(drift=2000))

    def test_queue_edit_transient_drift_does_not_seek(self):
        self.assertFalse(self.allow(drift=123))
        clock.now = .15
        self.assertFalse(self.allow(drift=160))
        clock.now = .2
        self.assertFalse(self.allow(drift=50))
        clock.now = .3
        self.assertFalse(self.allow(drift=140))
        clock.now = .5
        self.assertFalse(self.allow(drift=50))

    def test_small_sustained_drift_eventually_corrected(self):
        self.assertFalse(self.allow(drift=160))
        clock.now = .349
        self.assertFalse(self.allow(drift=160))
        clock.now = .35
        self.assertTrue(self.allow(drift=160))

    def test_paused_position_correction_remains_immediate(self):
        self.assertTrue(self.allow(drift=160, playing=False))
        clock.now = .05
        self.assertTrue(self.allow(drift=160, playing=False))

    def test_presentation_uses_same_stable_correction_policy(self):
        self.player.role = 'presentation'
        self.assertFalse(self.allow(drift=160))
        clock.now = .35
        self.assertTrue(self.allow(drift=160))
        clock.now = .4
        self.assertFalse(self.allow(drift=160))
        self.assertTrue(self.allow(force=True, drift=0))

    def test_delayed_tick_does_not_seek_continuing_decoder(self):
        for role in ('preview','presentation'):
            self.setUp();self.player.role=role
            note_tick(self.player)
            clock.now=.45;note_tick(self.player)
            self.assertFalse(self.allow(drift=400))
            clock.now=.5;note_tick(self.player)
            self.assertFalse(self.allow(drift=45))
            clock.now=.85;note_tick(self.player)
            self.assertFalse(self.allow(drift=50))

    def test_real_seek_and_restart_bypass_post_stall_recovery(self):
        note_tick(self.player)
        clock.now=.4;note_tick(self.player)
        self.assertTrue(self.allow(force=True,drift=60000))
        self.assertTrue(self.allow(force=True,drift=0))
        self.assertTrue(self.allow(playing=False,drift=160))

    def test_persistent_large_drift_recovers_after_settle_period(self):
        note_tick(self.player)
        clock.now=.4;note_tick(self.player)
        self.assertFalse(self.allow(drift=2000))
        clock.now=.76
        self.assertTrue(self.allow(drift=2000))

    def test_normal_tick_does_not_delay_legitimate_large_correction(self):
        note_tick(self.player)
        clock.now=.05;note_tick(self.player)
        self.assertTrue(self.allow(drift=2000))

if __name__ == '__main__':
    unittest.main()
