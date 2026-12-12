import ast
import sys
from pathlib import Path
from threading import Lock, Thread
from types import SimpleNamespace
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'chi_rho_studio'))
from audio_ingress import AudioIngress
from seek_audio_gate import SeekAudioGate

class Signal:
    def __init__(self,*args): self.messages=[]
    def emit(self,text): self.messages.append(text)
class Object:
    def __init__(self,*args): pass
fmt = SimpleNamespace(sampleRate=lambda:48000,channelCount=lambda:2,sampleFormat=lambda:1)
class Buffer:
    def __init__(self,start=60000000): self.start=start
    def isValid(self): return True
    def byteCount(self): return 80
    def startTime(self): return self.start
    def duration(self): return 21000
    def format(self): return fmt
    def constData(self): return b'x'*80
namespace = dict(QObject=Object,Signal=Signal,Slot=lambda *a:lambda f:f,QAudioBuffer=Buffer,
                 QAudioFormat=SimpleNamespace(SampleFormat=SimpleNamespace(Float=1)),
                 Lock=Lock,SeekAudioGate=SeekAudioGate)
tree=ast.parse((ROOT/'chi_rho_studio/video_audio_capture.py').read_text())
node=next(n for n in tree.body if isinstance(n,ast.ClassDef))
exec(compile(ast.Module(body=[node],type_ignores=[]),'capture','exec'),namespace)
Capture=namespace['VideoAudioCapture']

class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.q=AudioIngress();self.q.select('video','v')
        self.c=Capture(self.q);self.c.enable(True)
    def test_seek_discards_old_timestamp_then_accepts_new(self):
        self.c.seek(60000)
        self.c.receive(Buffer(1000000));self.assertEqual(self.q.take()[1],[])
        self.c.receive(Buffer());self.assertEqual(len(self.q.take()[1]),1)
    def test_pause_prevents_pcm(self):
        self.c.enable(False);self.c.receive(Buffer())
        self.assertEqual(self.q.take()[1],[])
    def test_source_changes_during_copy_reject_old_pcm(self):
        q=self.q
        class RacingBuffer(Buffer):
            def constData(self):
                q.select('video','other');return super().constData()
        self.c.receive(RacingBuffer());self.assertEqual(self.q.take()[1],[])
    def test_decoder_thread_needs_no_player_or_widget(self):
        thread=Thread(target=lambda:self.c.receive(Buffer()))
        thread.start();thread.join(1)
        self.assertFalse(thread.is_alive());self.assertEqual(len(self.q.take()[1]),1)

if __name__=='__main__': unittest.main()
