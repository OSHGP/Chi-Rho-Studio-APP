"""Decoder-thread PCM capture, isolated from player and widget state."""
from threading import Lock
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtMultimedia import QAudioBuffer, QAudioFormat
from .seek_audio_gate import SeekAudioGate


class VideoAudioCapture(QObject):
    errorMessage = Signal(str)

    def __init__(self, ingress, parent=None):
        super().__init__(parent)
        self.ingress = ingress
        self.lock = Lock()
        self.enabled = False
        self.revision = 0
        self.gate = SeekAudioGate()

    def enable(self, enabled):
        with self.lock:
            enabled = bool(enabled)
            if enabled != self.enabled:
                self.revision += 1
                self.enabled = enabled

    def seek(self, position_ms):
        with self.lock:
            self.revision += 1
            self.gate.seek(position_ms)
            self.ingress.flush('video')

    @Slot(QAudioBuffer)
    def receive(self, buffer):
        # DirectConnection runs on the emitting decoder thread. Only immutable
        # QAudioBuffer reads, locked control state and PCM copying are allowed.
        try:
            if not buffer.isValid() or not buffer.byteCount():
                return
            with self.lock:
                if not self.enabled or not self.gate.accepts(buffer.startTime(), buffer.duration()):
                    return
                revision = self.revision
                epoch = self.ingress.config()[0]
            fmt = buffer.format()
            if (fmt.sampleRate() != 48000 or fmt.channelCount() != 2
                    or fmt.sampleFormat() != QAudioFormat.SampleFormat.Float):
                raise ValueError('Presentation decoder returned an unsupported PCM format')
            payload = bytes(buffer.constData())
            if len(payload) != buffer.byteCount():
                raise ValueError('Presentation audio byte count does not match decoder buffer')
            with self.lock:
                if self.enabled and revision == self.revision:
                    self.ingress.submit('video', payload, epoch=epoch)
        except (ValueError, RuntimeError, TypeError, AttributeError) as error:
            self.enable(False)
            self.ingress.flush('video')
            self.errorMessage.emit(str(error))
