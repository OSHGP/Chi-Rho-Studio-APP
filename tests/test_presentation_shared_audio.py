"""Exercise production ownership, bounded queue and policy without audio hardware."""
import ast
from collections import deque
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]

class Signal:
    def __init__(self,*args): self.messages=[]
    def emit(self,value): self.messages.append(value)
    def connect(self,*args): pass
class Object:
    def __init__(self,*args): pass
class Timer(Object):
    timeout=Signal()
    def setInterval(self,*args): pass
    def start(self): pass
    def stop(self): pass
class Device:
    def isNull(self): return False
    def isFormatSupported(self,fmt): return True
class Devices(Object):
    audioOutputsChanged=Signal()
    @staticmethod
    def defaultAudioOutput(): return DEVICE
DEVICE=Device()
class Format:
    class SampleFormat: Float=1
    def setSampleRate(self,*args): pass
    def setChannelCount(self,*args): pass
    def setSampleFormat(self,*args): pass
class Sink(Object):
    def __init__(self,*args): self.writes=[];self.gain=1;self.free=0;self.resets=0;self.starts=0
    def setBufferSize(self,*args): pass
    def setVolume(self,value): self.gain=value
    def start(self): self.starts+=1;return self
    def reset(self): self.resets+=1;self.writes.clear()
    def bytesFree(self): return self.free
    def write(self,payload): self.writes.append(payload);return len(payload)
    def deleteLater(self): pass

def load_class(path,name,namespace):
    tree=ast.parse(path.read_text())
    node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),'exec'),namespace)
    return namespace[name]

import sys
sys.path.insert(0,str(ROOT/'chi_rho_studio'))
from audio_protocol import ProtocolError
from audio_ingress import AudioIngress

NAMESPACE={'QObject':Object,'Signal':Signal,'QTimer':Timer,'QMediaDevices':Devices,
           'QAudioFormat':Format,'QAudioSink':Sink,'deque':deque,'ProtocolError':ProtocolError,'Slot':lambda *a:lambda f:f}
Worker=load_class(ROOT/'chi_rho_studio/presentation_audio.py','_AudioWorker',NAMESPACE)
class Output(Worker):
    # Deterministic backend adapter, without hardware or Qt event scheduling.
    def __init__(self):
        super().__init__(AudioIngress())
        self.initialize()
    def select(self, source, identity=None):
        self.ingress.select(source,identity)
        config=self.ingress.config()
        if self.epoch != config[0]:
            self.stop();self.epoch=config[0]
        self.source,self.identity=source,identity
        self.set_gain(config[3])
    def set_gain(self, gain):
        self.ingress.set_gain(gain)
        super().set_gain(gain)


class OutputTests(unittest.TestCase):
    def test_inactive_source_cannot_play_or_flush_owner(self):
        output=Output();output.select('video');output.submit('video',b'x'*80)
        self.assertEqual(output.queued_bytes,80)
        output.submit('html',b'y'*80);output.flush('html')
        self.assertEqual(output.queued_bytes,80)

    def test_source_switch_flushes_and_reuses_sink(self):
        output=Output();output.select('html','a');output.submit('html',b'x'*80)
        sink=output.sink;output.select('video','b')
        self.assertEqual(output.queued_bytes,0)
        output.submit('video',b'y'*80)
        self.assertIs(output.sink,sink)
        output.select('video','b')
        self.assertEqual(output.queued_bytes,80)

    def test_muted_video_gain_and_html_reset(self):
        output=Output();output.select('video');output.set_gain(0)
        output.submit('video',b'x'*80);self.assertEqual(output.sink.gain,0)
        output.select('html');self.assertEqual(output.sink.gain,1)

    def test_queue_budget_and_frame_aligned_writes(self):
        output=Output();output.select('video')
        for _ in range(10): output.submit('video',b'x'*8000)
        self.assertLessEqual(output.queued_bytes,57600)
        self.assertGreater(output.resets,0)
        output.sink.free=31;output.pump()
        self.assertTrue(all(len(p)%8==0 for p in output.sink.writes))

    def test_close_rejects_late_buffers_and_clears_audio(self):
        output=Output();output.select('video');output.submit('video',b'x'*80)
        output.close();output.submit('video',b'y'*80)
        self.assertEqual(output.queued_bytes,0);self.assertIsNone(output.sink)

    def test_format_size_error_stops_output(self):
        output=Output();output.select('video');output.submit('video',b'x'*3)
        self.assertFalse(output.active);self.assertEqual(output.queued_bytes,0)

class Session:
    def set_audio_muted(self,*args): pass
    def set_audio_volume(self,*args): pass
class Host:
    role='presentation'
class PolicyTests(unittest.TestCase):
    def policy(self):
        tree=ast.parse((ROOT/'chi_rho_studio/cef_custom_html.py').read_text())
        methods=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in
                 ('_sync_presentation_audio_policy','_video_state','_html_source')]
        cls=ast.ClassDef(name='Policy',bases=[],keywords=[],body=methods,decorator_list=[])
        namespace={};exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),'policy','exec'),namespace)
        owner=namespace['Policy']();owner._hosts=[Host()];owner._scene_sessions={}
        owner.preview_scene_session=Session();owner.presentation_scene_session=Session();owner.session=Session()
        owner._live_source='';owner._custom_visible=True;owner.presentation_audio=Output();owner._presentation_audio_policy=lambda s:(70,s.get('mute',False))
        return owner
    def test_html_permission_closed_and_video_ownership(self):
        owner=self.policy();owner._live_source='/user-assets/items/a/index.html'
        owner._sync_presentation_audio_policy({'content_type':'announcement','media_kind':'html','html_url':owner._live_source,'html_audio_allowed':False})
        self.assertIsNone(owner.presentation_audio.source)
        owner._sync_presentation_audio_policy({'content_type':'announcement','media_kind':'html','html_url':owner._live_source,'html_audio_allowed':True})
        self.assertEqual(owner.presentation_audio.source,'html')
        self.assertEqual(owner.presentation_audio.gain,0.7)
        owner._sync_presentation_audio_policy({'content_type':'announcement','media_kind':'video','video_url':'v','mute':True})
        self.assertEqual(owner.presentation_audio.source,'video')
        owner._hosts=[];owner._sync_presentation_audio_policy({'content_type':'announcement','media_kind':'html','html_url':owner._live_source,'html_audio_allowed':True})
        self.assertIsNone(owner.presentation_audio.source)

    def test_capture_stays_attached_and_preview_has_no_sink(self):
        source=(ROOT/'chi_rho_studio/native_video.py').read_text()
        self.assertEqual(source.count('setAudioBufferOutput('),1)
        self.assertNotIn('self.audio_output = QAudioOutput(',source)
        self.assertIn('self.player.setAudioOutput(None)',source)
        self.assertIn('self._prepare_audio_seek(visual_target_ms)',source)

if __name__=='__main__': unittest.main()
