"""Real Qt thread/TCP test, without an audio device or a running UI loop."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
from pathlib import Path
from threading import Event
import socket
import time
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
try:
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication
except ImportError:
    raise SystemExit('PySide6 is required. Run this test in the CRS virtual environment.')
from chi_rho_studio.presentation_audio import PresentationAudio
from chi_rho_studio.audio_protocol import HEADER

class Sink:
    def __init__(self): self.writes=[]
    def bytesFree(self): return 65536
    def write(self,payload): self.writes.append(payload);return len(payload)
    def reset(self): self.writes.clear()
    def setVolume(self,gain): pass
    def deleteLater(self): pass

class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])
    def job(self,output,callback):
        done,result=Event(),[]
        output.ingress.job(callback,done,result)
        self.assertTrue(done.wait(3),'Worker stopped responding while the UI thread waited')
        if isinstance(result[0],Exception): raise result[0]
        return result[0]
    def test_worker_and_cef_receiver_progress_without_ui_event_processing(self):
        output=PresentationAudio()
        connection=None
        try:
            output.select('html','fixture')
            def setup(worker):
                self.assertNotEqual(QThread.currentThread(), self.app.thread())
                self.assertEqual(worker.timer.thread(),QThread.currentThread())
                def start():
                    worker.stop()
                    if worker.sink is None: worker.sink=Sink()
                    worker.output=worker.sink;worker.active=True
                    return True  # Match _AudioWorker.start() on success.
                worker.start=start
                port,token=worker.capture('html')
                self.assertEqual(worker.endpoints[0].server.thread(),QThread.currentThread())
                return port,token
            port,token=self.job(output,setup)
            connection=socket.create_connection(('127.0.0.1',port),timeout=2)
            packet=lambda kind,seq,payload=b'':HEADER.pack(
                b'CRSA',1,kind,48000,2,len(payload)//8,len(payload),1,0,seq,0,0)+payload
            connection.sendall(token.encode()+packet(1,1)+packet(2,2,b'\0'*800))
            # Event waits intentionally do not run the QApplication event loop.
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                frames=self.job(output,lambda worker:worker.total_frames)
                if frames: break
                Event().wait(.01)
            self.assertEqual(frames,100)
            self.assertTrue(self.job(output,lambda worker:bool(worker.sink.writes)))
            output.flush('html')
            self.job(output,lambda worker:None)
            self.assertEqual(self.job(output,lambda worker:worker.queued_bytes),0)
        finally:
            if connection: connection.close()
            output.close()
        self.assertFalse(output.thread.isRunning())
        output.close()  # idempotent cleanup

if __name__=='__main__': unittest.main()
