"""One bounded, cross-platform Qt PCM output for local Presentation."""
from collections import deque
import secrets
import time
from pathlib import Path
from PySide6.QtCore import QObject, QSettings, QProcessEnvironment, QTimer, Signal, Slot, QThread
from threading import Event
from .audio_ingress import AudioIngress, CaptureRequest
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
from PySide6.QtWidgets import QApplication
from .audio_protocol import Parser, ProtocolError

CAPTURE_STARTUP_TIMEOUT = 3.0


def presentation_audio(state):
    output = getattr(state, "_presentation_pcm_output", None)
    if output is None:
        output = PresentationAudio(QApplication.instance())
        state._presentation_pcm_output = output
    return output


class _AudioWorker(QObject):
    errorMessage = Signal(str)
    deviceStatusChanged = Signal(str, str)

    def __init__(self, ingress):
        super().__init__()
        self.ingress = ingress
        self.epoch = -1
        self.source = None
        self.identity = None
        self.gain = 1.0
        self.sink = None
        self.device = None
        self.device_id = ""
        self._device_status = None
        self._last_open_attempt = float("-inf")
        self.output = None
        self.queue = deque()
        self.queued_bytes = 0
        self.total_frames = 0
        self.resets = 0
        self.active = False
        self.closed = False
        self.error = ""
        self.endpoints = []
        self.timer = None

    @Slot()
    def initialize(self):
        # Every Qt audio/network object is constructed on this thread.
        self.timer = QTimer(self)
        self.timer.setInterval(5)
        self.timer.timeout.connect(self.drain)
        try:
            self.devices = QMediaDevices(self)
            self.devices.audioOutputsChanged.connect(self.device_changed)
            self.device_changed()
        except Exception as error:
            # A device discovery exception must not prevent mailbox processing
            # (including capture cancellation and shutdown).
            self._report_device_status("failed")
            self.errorMessage.emit(f"Audio device initialization failed: {error}")
        self.timer.start()
        self.drain()

    @Slot()
    def drain(self):
        config, chunks, jobs = self.ingress.take()
        epoch, source, identity, gain, closed = config
        if epoch != self.epoch:
            self.stop()
            self.epoch = epoch
            self.source, self.identity = source, identity
        self.set_gain(gain)
        for job in jobs:
            callback, done, result = job
            try:
                result.append(callback(self))
            except Exception as error:
                result.append(error)
            finally:
                done.set()
        if closed:
            self.close()
            QThread.currentThread().quit()
            return
        for item_epoch, payload, gap in chunks:
            if item_epoch == self.epoch and self.ingress.current(item_epoch):
                self.submit(self.source, payload, gap)
        self.pump()

    def _report_device_status(self, reason):
        status = (self.device_id, reason)
        if status != self._device_status:
            self._device_status = status
            self.deviceStatusChanged.emit(*status)

    def _selected_device(self):
        if not self.device_id:
            device = QMediaDevices.defaultAudioOutput()
            return None if device.isNull() else device
        return next((device for device in QMediaDevices.audioOutputs()
                     if bytes(device.id()).hex() == self.device_id), None)

    def _device_format(self):
        fmt = QAudioFormat()
        fmt.setSampleRate(48000)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
        return fmt

    def set_device(self, device_id):
        self.device_id = device_id
        self._device_status = None
        self._discard_sink()
        self._last_open_attempt = float("-inf")
        self.device_changed()

    def _discard_sink(self):
        self.stop()
        if self.sink:
            self.sink.deleteLater()
            self.sink = None
        self.device = None

    def device_changed(self):
        device = self._selected_device()
        if self.sink and (device is None or bytes(self.device.id()) != bytes(device.id())):
            self._discard_sink()
        if device is None:
            self._report_device_status("missing")
        elif not device.isFormatSupported(self._device_format()):
            self._discard_sink()
            self._report_device_status("unsupported")
        else:
            self._last_open_attempt = float("-inf")
            self._report_device_status("")

    def select(self, source, identity=None):
        if self.closed:
            return
        if (source, identity) != (self.source, self.identity):
            self.stop()
            self.source, self.identity = source, identity
            if source != "video":
                self.set_gain(1.0)

    def set_gain(self, gain):
        gain = max(0.0, min(1.0, float(gain)))
        if gain == self.gain:
            return
        self.gain = gain
        if self.sink:
            self.sink.setVolume(self.gain)

    def flush(self, source):
        if self.source == source:
            self.stop()

    def submit(self, source, payload, gap=False):
        if self.closed or source != self.source:
            return
        try:
            if not self.active and not self.start():
                return
            self.enqueue(payload, gap)
        except (ProtocolError, RuntimeError) as error:
            self.stop()
            self.errorMessage.emit(str(error))

    def capture(self, source):
        endpoint = CefPcmEndpoint(self, source)
        self.endpoints.append(endpoint)
        return endpoint.server.serverPort(), endpoint.token.decode("ascii")

    def release_capture(self, token):
        for endpoint in list(self.endpoints):
            if endpoint.token.decode("ascii") == token:
                self.endpoints.remove(endpoint)
                endpoint.close()
                endpoint.deleteLater()
                break

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        self.stop()
        for endpoint in self.endpoints:
            endpoint.close()
        self.endpoints.clear()
        if self.sink:
            self.sink.deleteLater()
            self.sink = None
    def stop(self):
        self.queue.clear()
        self.queued_bytes = 0
        self.output = None
        self.active = False
        if self.sink:
            self.sink.reset()

    def start(self):
        self.stop()
        device = self._selected_device()
        if device is None:
            self._discard_sink()
            self._report_device_status("missing")
            return False
        fmt = self._device_format()
        if not device.isFormatSupported(fmt):
            self._discard_sink()
            self._report_device_status("unsupported")
            return False
        if self.sink is not None and bytes(self.device.id()) != bytes(device.id()):
            self._discard_sink()
        if self.sink is None:
            # Do not repeatedly reopen a failing physical device for every PCM
            # packet. A device-list change or explicit Apply retries immediately.
            now = time.monotonic()
            if now - self._last_open_attempt < 1.0:
                return False
            self._last_open_attempt = now
            self.device = device
            self.sink = QAudioSink(device, fmt, self)
            self.sink.setBufferSize(48000 * 2 * 4 * 80 // 1000)
        self.sink.setVolume(self.gain)
        self.output = self.sink.start()
        if self.output is None:
            self._discard_sink()
            self._report_device_status("failed")
            return False
        self.active = True
        self._report_device_status("")
        return True

    def enqueue(self, payload, gap=False):
        if not payload or len(payload) % 8 or len(payload) > 1024 * 1024:
            raise ProtocolError("Invalid decoded PCM payload")
        if gap or self.queued_bytes + len(payload) > 48000 * 2 * 4 * 150 // 1000:
            self.resets += 1
            if not self.start():
                return

        # A single decoder buffer can exceed the backlog budget. Do not
        # allocate an unlimited queue or silently play it much later.
        if len(payload) > 48000 * 2 * 4 * 150 // 1000:
            raise ProtocolError("Decoded audio buffer exceeds 150 ms buffer budget")
        self.total_frames += len(payload) // 8
        self.queue.append(payload)
        self.queued_bytes += len(payload)
        self.pump()

    def pump(self):
        if not self.ingress.current(self.epoch):
            self.stop()
            return
        if not self.sink or not self.output:
            return
        while self.queue:
            if not self.ingress.current(self.epoch):
                self.stop()
                return
            free = self.sink.bytesFree()
            if free < 8:
                break
            chunk = self.queue[0]
            count = min(len(chunk), free) // 8 * 8
            written = self.output.write(chunk[:count])
            if written < 0:
                self.stop()
                self._discard_sink()
                self._report_device_status("failed")
                return
            if written == 0:
                break
            self.queued_bytes -= written
            if written == len(chunk):
                self.queue.popleft()
            else:
                self.queue[0] = chunk[written:]


class CefPcmEndpoint(QObject):
    """Private authenticated receiver for one CEF process, never package input."""
    def __init__(self, output, source):
        super().__init__(output)
        self.output = output
        self.source = source
        self.socket = None
        self.connections = set()
        self.closed = False
        self.token = secrets.token_hex(16).encode("ascii")
        self.server = QTcpServer(self)
        if not self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0):
            self.deleteLater()
            raise RuntimeError("Cannot open the Presentation PCM listener")
        self.server.newConnection.connect(self.accept)

    def accept(self):
        while self.server.hasPendingConnections():
            connection = self.server.nextPendingConnection()
            if self.closed or len(self.connections) >= 8:
                connection.abort()
                connection.deleteLater()
                continue
            connection.setReadBufferSize(256 * 1024)
            self.connections.add(connection)
            parser = Parser()
            auth = bytearray()
            state = {"authenticated": False, "generation": 0}

            def receive(c=connection, parser=parser, auth=auth, state=state):
                if self.closed:
                    return
                try:
                    if not state["authenticated"]:
                        auth.extend(bytes(c.read(32 - len(auth))))
                        if len(auth) < 32:
                            return
                        if not secrets.compare_digest(bytes(auth), self.token) or self.socket is not None:
                            c.abort()
                            return
                        self.socket = c
                        state["authenticated"] = True
                    while c.bytesAvailable():
                        for packet in parser.feed(bytes(c.read(65536))):
                            generation = packet["generation"]
                            if packet["kind"] == 1:
                                if generation <= state["generation"]:
                                    raise ProtocolError("CEF audio generation did not advance")
                                state["generation"] = generation
                                self.output.ingress.flush(self.source)
                            elif generation == state["generation"]:
                                if packet["kind"] == 2:
                                    self.output.ingress.submit(self.source, packet["payload"], packet["gap"])
                                else:
                                    self.output.ingress.flush(self.source)
                                    if packet["kind"] == 4:
                                        raise ProtocolError("CEF audio capture failed")
                except (ValueError, RuntimeError) as error:
                    self.output.ingress.flush(self.source)
                    self.output.errorMessage.emit(str(error))
                    c.abort()

            def disconnected(c=connection):
                self.connections.discard(c)
                if self.socket is c:
                    self.socket = None
                    self.output.ingress.flush(self.source)
                c.deleteLater()

            connection.readyRead.connect(receive)
            connection.disconnected.connect(disconnected)
            QTimer.singleShot(3000, lambda c=connection: c.abort() if c in self.connections and c is not self.socket else None)
            receive()

    def close(self):
        self.closed = True
        self.server.close()
        for connection in list(self.connections):
            connection.abort()


class PresentationAudio(QObject):
    """UI facade. PCM and Qt output live on a dedicated event-loop thread."""
    errorMessage = Signal(str)
    outputDeviceChanged = Signal()
    deviceStatusChanged = Signal()

    def __init__(self, parent=None, *, thread_name="CRS Presentation Audio"):
        super().__init__(parent)
        self.ingress = AudioIngress()
        self.output_device_id = ""
        self.output_device_name = ""
        self.device_status = ""
        # Listener errors are separate from device status and survive a later
        # successful device enumeration. Restart is the supported retry.
        self.capture_failed = False
        self._device_settings = None
        self.thread = QThread(self)
        self.thread.setObjectName(thread_name)
        self.worker = _AudioWorker(self.ingress)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.initialize)
        self.worker.errorMessage.connect(self.errorMessage)
        self.worker.deviceStatusChanged.connect(self._receive_device_status)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.start()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.close)

    def configure_output_device(self, workspace_root, *, filename="presentation_audio.ini"):
        self._device_settings = QSettings(
            str(Path(workspace_root) / filename),
            QSettings.Format.IniFormat,
        )
        self.set_output_device(
            str(self._device_settings.value("output/device_id", "") or ""),
            str(self._device_settings.value("output/device_name", "") or ""),
            persist=False,
        )

    def set_output_device(self, device_id, name="", *, persist=True):
        # IDs are opaque Qt device bytes encoded as hex, never translated.
        self.output_device_id = str(device_id)
        self.output_device_name = str(name) if device_id else ""
        self.device_status = "pending"
        self.ingress.flush(self.source)
        done, result = Event(), []
        key = self.output_device_id
        self.ingress.job(lambda worker: worker.set_device(key), done, result)
        if persist and self._device_settings is not None:
            self._device_settings.setValue("output/device_id", key)
            self._device_settings.setValue("output/device_name", self.output_device_name)
            self._device_settings.sync()
        self.outputDeviceChanged.emit()
        self.deviceStatusChanged.emit()

    @Slot(str, str)
    def _receive_device_status(self, device_id, reason):
        if device_id == self.output_device_id:
            self.device_status = reason
            self.deviceStatusChanged.emit()

    @property
    def source(self):
        return self.ingress.config()[1]

    def select(self, source, identity=None, *, gain=None):
        self.ingress.select(source, identity, gain=gain)

    def set_gain(self, gain):
        self.ingress.set_gain(gain)

    def flush(self, source):
        self.ingress.flush(source)

    def submit(self, source, payload, gap=False):
        self.ingress.submit(source, payload, gap)

    def capture(self, session, source):
        # CEF must not fall back to direct audio if the PCM handshake fails.
        # This happens before starting its process, on the application thread.
        session._pcm_capture = True
        session.set_audio_muted(True)
        session._pcm_capture_failed = True
        session._pcm_endpoint_token = ""
        env = QProcessEnvironment.systemEnvironment()
        env.remove("CRS_AUDIO_PORT")
        env.remove("CRS_AUDIO_TOKEN")
        request = CaptureRequest(source)
        started = time.monotonic()
        try:
            self.ingress.job(request.run, Event(), [])
            port, token = request.wait(CAPTURE_STARTUP_TIMEOUT)
        except Exception as error:
            session.process.setProcessEnvironment(env)
            self.capture_failed = True
            self.deviceStatusChanged.emit()
            message = (
                f"Audio listener unavailable for {source} after "
                f"{time.monotonic() - started:.2f}s: {error}. "
                "Affected browser audio is disabled; restart CRS to retry."
            )
            self.errorMessage.emit(message)
            return False
        env.insert("CRS_AUDIO_PORT", str(port))
        env.insert("CRS_AUDIO_TOKEN", token)
        session.process.setProcessEnvironment(env)
        session._pcm_endpoint_token = token
        session._pcm_capture_failed = False
        return True

    def release_capture(self, session):
        token = getattr(session, "_pcm_endpoint_token", "")
        if not token:
            return
        session._pcm_endpoint_token = ""
        # Retired helpers stay muted while their authenticated listener closes.
        session.set_audio_muted(True)
        if not self.ingress.config()[4]:
            self.ingress.job(lambda worker: worker.release_capture(token), Event(), [])

    @Slot()
    def close(self):
        self.ingress.close()
        # Worker shutdown owns sockets, timer and sink. Never destroy a running
        # QThread or terminate it while it is feeding the audio device.
        if self.thread.isRunning():
            self.thread.wait()
