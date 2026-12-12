import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "chi_rho_studio"))
import unittest
from pathlib import Path
from seek_audio_gate import SeekAudioGate

class SeekGateTests(unittest.TestCase):
    def test_forward_seek_rejects_old_audio(self):
        gate=SeekAudioGate();gate.seek(60000)
        self.assertFalse(gate.accepts(1000000, 21000))
        self.assertTrue(gate.accepts(60000000, 21000))
        self.assertTrue(gate.accepts(60021000, 21000))

    def test_backward_seek_rejects_old_audio(self):
        gate=SeekAudioGate();gate.seek(1000)
        self.assertFalse(gate.accepts(60000000,21000))
        self.assertTrue(gate.accepts(1000000,21000))

    def test_restart_and_missing_timestamp(self):
        gate=SeekAudioGate();gate.seek(0)
        self.assertFalse(gate.accepts(-1,21000))
        self.assertTrue(gate.accepts(0,21000))

if __name__=='__main__': unittest.main()
