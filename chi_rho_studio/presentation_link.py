"""Private Presentation link. No Qt objects or GUI event loop are used here.

Only snapshots/control and bounded video PCM cross this connection. CEF pixels
stay in their existing read-only framebuffers. A slow/broken peer disconnects
instead of accumulating playback history.
"""
from __future__ import annotations

import base64
from collections import deque
import copy
import json
import secrets
import select
import socket
import struct
import sys
import threading
import time

from .audio_ingress import AudioIngress, BUDGET
from .presentation_snapshot import project_presentation_state

MAX_PACKET = 2 * 1024 * 1024
HEADER = struct.Struct("!I")
SOCKET_IO_TIMEOUT = 2.0
STATUS_INTERVAL = 0.02
LINK_GAP_WARNING = 5.0
LINK_HEARTBEAT_TIMEOUT = 15.0


def _report_slow_link(phase: str, started: float) -> None:
    elapsed = time.monotonic() - started
    if elapsed >= 0.25:
        print(f"[CRS PRESENTATION PARENT] SLOW phase={phase} ms={elapsed * 1000:.0f}",
              file=sys.stderr, flush=True)


def encode(message):
    data = json.dumps(message, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > MAX_PACKET:
        raise ValueError("Presentation message exceeds limit")
    return HEADER.pack(len(data)) + data


class Decoder:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        messages = []
        while len(self.buffer) >= 4:
            size = HEADER.unpack_from(self.buffer)[0]
            if not 0 < size <= MAX_PACKET:
                raise ValueError("Invalid Presentation message length")
            if len(self.buffer) < size + 4:
                break
            message = json.loads(bytes(self.buffer[4:4 + size]))
            del self.buffer[:4 + size]
            if not isinstance(message, dict):
                raise ValueError("Invalid Presentation message")
            messages.append(message)
        if len(self.buffer) > MAX_PACKET + 4:
            raise ValueError("Presentation receive buffer exceeds limit")
        return messages


def video_key(snapshot):
    return [snapshot.get("content_revision"),
            snapshot.get("announcement_playback_revision"),
            snapshot.get("video_url")]


def video_active(snapshot):
    return (snapshot.get("content_type") == "announcement"
            and str(snapshot.get("media_kind", "")).casefold() == "video"
            and bool(snapshot.get("video_url"))
            and not snapshot.get("idle") and not snapshot.get("transparent_blank"))


def close_socket(sock):
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()


class PresentationBridge:
    """Parent worker: locked OutputState and AudioIngress only, never widgets."""
    def __init__(self, state, ingress, ready_revision=lambda: -1):
        self.state, self.ingress = state, ingress
        self.snapshot = getattr(state, "presentation_snapshot", state.snapshot)
        self.ready_revision = ready_revision
        self.lock = threading.Lock()
        self.metadata = {}
        self.commands = deque()
        self.serial = 0
        self.status = {}
        self.error = ""
        self.connected = threading.Event()
        self.stopped = threading.Event()
        self.stop = threading.Event()
        self.acks = threading.Condition(self.lock)
        self.ack = 0
        self.audio_epoch = -1
        self.audio_key = None
        self.transport_reports = {}
        self.last_status_at = 0.0
        self.pcm_packets = 0
        self.pcm_bytes = 0
        self.socket = None
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(4)
        self.listener.settimeout(0.2)
        self.port = self.listener.getsockname()[1]
        self.token = secrets.token_hex(32)
        self.thread = threading.Thread(target=self._run, name="CRS Presentation bridge", daemon=True)

    def start(self):
        self.thread.start()

    def publish(self, metadata):
        with self.lock:
            self.metadata = copy.deepcopy(metadata)

    def command(self, action, **values):
        with self.lock:
            if len(self.commands) >= 32:
                raise RuntimeError("Presentation control queue is full")
            self.serial += 1
            self.commands.append(dict(values, action=action, serial=self.serial))
            return self.serial

    def wait_ack(self, serial, timeout):
        with self.acks:
            return self.acks.wait_for(lambda: self.ack >= serial or self.stopped.is_set(), timeout) and self.ack >= serial

    def read_status(self):
        with self.lock:
            return dict(self.status)

    def _accept(self):
        deadline = time.monotonic() + 15
        while not self.stop.is_set() and time.monotonic() < deadline:
            try:
                peer, _ = self.listener.accept()
            except socket.timeout:
                continue
            peer.settimeout(0.5)
            peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                # Fixed-size authentication precedes JSON; untrusted clients
                # cannot ask us to allocate a full protocol buffer.
                token = b""
                while len(token) < 64:
                    chunk = peer.recv(64 - len(token))
                    if not chunk:
                        break
                    token += chunk
                if secrets.compare_digest(token, self.token.encode("ascii")):
                    return peer
            except OSError:
                pass
            close_socket(peer)
        raise RuntimeError("Presentation process did not connect")

    def _receive(self, message):
        kind = message.get("kind")
        if kind == "status":
            # Native metadata/EOF reports use the same revision-guarded state
            # methods as Preview. The authoritative clock stays in the parent,
            # including when its GUI is temporarily unable to report EOF.
            for name, method in (("metadata", "report_announcement_metadata"),
                                 ("ended", "mark_announcement_ended")):
                report = message.get(name)
                if not isinstance(report, dict) or report == self.transport_reports.get(name):
                    continue
                self.transport_reports[name] = report
                snapshot = self.snapshot()
                if video_active(snapshot) and report.get("key") == video_key(snapshot):
                    getattr(self.state, method)(int(report["key"][1]), float(report["position"]))
            with self.acks:
                self.status = message
                self.last_status_at = time.monotonic()
                self.ack = max(self.ack, min(self.serial, int(message.get("ack", 0))))
                self.acks.notify_all()
            return
        if kind not in {"pcm", "flush"}:
            raise ValueError("Unexpected Presentation message")
        snapshot = self.snapshot()
        key = video_key(snapshot)
        if not video_active(snapshot) or message.get("key") != key:
            return
        config = self.ingress.config()
        identity = (snapshot.get("content_revision"), "", snapshot.get("video_url"))
        if config[1] != "video" or config[2] != identity:
            return
        epoch = int(message.get("epoch", -1))
        if key != self.audio_key:
            self.audio_key, self.audio_epoch = key, -1
        if epoch < self.audio_epoch:
            return
        if epoch != self.audio_epoch or kind == "flush":
            self.audio_epoch = epoch
            self.ingress.flush("video")
            config = self.ingress.config()
        if kind == "pcm" and snapshot.get("announcement_playback_state") == "playing":
            payload = base64.b64decode(message.get("data", ""), validate=True)
            if len(payload) > BUDGET:
                raise ValueError("Presentation PCM exceeds budget")
            if self.ingress.submit("video", payload, bool(message.get("gap")), epoch=config[0]):
                self.pcm_packets += 1
                self.pcm_bytes += len(payload)

    def _run(self):
        phase = "accept"
        try:
            self.socket = self._accept()
            # Authentication uses a short receive timeout; connected peers
            # need room for software video decode and PCM bursts on a VM.
            self.socket.settimeout(SOCKET_IO_TIMEOUT)
            self.listener.close()
            self.connected.set()
            decoder = Decoder()
            last_receive = time.monotonic()
            gap_reported = False
            while not self.stop.is_set():
                phase = "snapshot"
                started = time.monotonic()
                snapshot = project_presentation_state(self.snapshot())
                _report_slow_link(phase, started)
                if self.ingress.config()[1] == "video":
                    self.ingress.set_gain(0 if snapshot.get("video_muted") else
                                          max(0, min(100, int(snapshot.get("video_output_volume", 100)))) / 100)
                phase = "publish-state"
                started = time.monotonic()
                with self.lock:
                    metadata, commands = self.metadata, list(self.commands)
                    self.commands.clear()
                payload = encode({"kind": "state", "state": snapshot,
                    "render": metadata, "ready": self.ready_revision(), "commands": commands})
                _report_slow_link(phase, started)
                phase = "send-state"
                started = time.monotonic()
                self.socket.sendall(payload)
                _report_slow_link(phase, started)
                end = time.monotonic() + 0.02
                while not self.stop.is_set() and time.monotonic() < end:
                    phase = "receive"
                    readable, _, _ = select.select([self.socket], [], [], max(0, end - time.monotonic()))
                    if not readable:
                        break
                    started = time.monotonic()
                    data = self.socket.recv(65536)
                    _report_slow_link(phase, started)
                    if not data:
                        raise EOFError("Presentation connection closed")
                    last_receive = time.monotonic()
                    gap_reported = False
                    for message in decoder.feed(data):
                        phase = "handle-" + str(message.get("kind", "unknown"))
                        started = time.monotonic()
                        self._receive(message)
                        _report_slow_link(phase, started)
                gap = time.monotonic() - last_receive
                if gap > LINK_GAP_WARNING and not gap_reported:
                    print(f"[CRS PRESENTATION PARENT] LINK_GAP ms={gap * 1000:.0f}",
                          file=sys.stderr, flush=True)
                    gap_reported = True
                if gap > LINK_HEARTBEAT_TIMEOUT:
                    raise TimeoutError("Presentation process stopped responding")
        except EOFError:
            # Closing the audience window is a normal disconnect. Process
            # crashes are reported separately by the QProcess controller.
            pass
        except (OSError, ValueError, TypeError, RuntimeError) as error:
            if not self.stop.is_set():
                self.error = str(error)
                print(f"[CRS PRESENTATION PARENT] LINK_ERROR phase={phase} "
                      f"type={type(error).__name__} detail={error}",
                      file=sys.stderr, flush=True)
        finally:
            if not self.stop.is_set():
                # Canonical HTML audio also belongs to this audience window.
                # Silence it here even if Settings has blocked the parent GUI
                # and its QProcess-finished handler cannot run yet.
                self.ingress.select(None, None)
            close_socket(self.socket)
            self.listener.close()
            self.stopped.set()
            with self.acks:
                self.acks.notify_all()

    def close(self):
        self.stop.set()
        close_socket(self.socket)
        self.listener.close()


class PresentationClient:
    """Child worker. Latest snapshot mailbox plus at most 150 ms of PCM."""
    def __init__(self, port, token):
        self.port, self.token = int(port), token
        self.lock = threading.Lock()
        self.latest = None
        self.commands = deque()
        self.status = {"kind": "status", "ack": 0}
        self.ingress = AudioIngress()
        self.stop = threading.Event()
        self.stopped = threading.Event()
        self.error = ""
        self.socket = None
        self.thread = threading.Thread(target=self._run, name="CRS Presentation connection", daemon=True)

    def start(self):
        self.thread.start()

    def take(self):
        with self.lock:
            message, commands = self.latest, list(self.commands)
            self.latest = None
            self.commands.clear()
            return message, commands

    def set_status(self, **values):
        with self.lock:
            self.status.update(values)

    def _run(self):
        phase = "connect"
        try:
            self.socket = socket.create_connection(("127.0.0.1", self.port), timeout=2)
            self.socket.settimeout(SOCKET_IO_TIMEOUT)
            self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.socket.sendall(self.token.encode("ascii"))
            # After authentication, never block the receive loop behind an
            # outbound PCM/status write. A partial frame must be completed
            # before another packet; sendall() cannot report its partial
            # progress if a busy Windows VM hits its wall-clock timeout.
            self.socket.setblocking(False)
            decoder = Decoder()
            sent_epoch = -1
            last_receive = time.monotonic()
            gap_reported = False
            last_status_sent = 0.0
            pending = None  # (encoded frame, byte offset, kind, epoch)
            pcm_queue = deque()
            while not self.stop.is_set():
                phase = "receive-state"
                readable, writable, _ = select.select(
                    [self.socket], [self.socket] if pending is not None else [], [], 0.005
                )
                if readable:
                    try:
                        data = self.socket.recv(65536)
                    except BlockingIOError:
                        data = None
                    if data == b"":
                        raise EOFError("Operator connection closed")
                    if data:
                        for message in decoder.feed(data):
                            if message.get("kind") != "state":
                                raise ValueError("Unexpected operator message")
                            with self.lock:
                                self.latest = message
                                self.commands.extend(message.get("commands", []))
                                if len(self.commands) > 32:
                                    raise ValueError("Presentation commands exceeded limit")
                        last_receive = time.monotonic()
                        gap_reported = False
                gap = time.monotonic() - last_receive
                if gap > LINK_GAP_WARNING and not gap_reported:
                    print(f"[CRS PRESENTATION CHILD] LINK_GAP ms={gap * 1000:.0f}",
                          file=sys.stderr, flush=True)
                    gap_reported = True
                if gap > LINK_HEARTBEAT_TIMEOUT:
                    raise TimeoutError("Operator connection stopped responding")
                if pending is not None and writable:
                    packet, offset, kind, packet_epoch = pending
                    phase = kind
                    try:
                        written = self.socket.send(memoryview(packet)[offset:])
                    except BlockingIOError:
                        written = None
                    if written == 0:
                        raise EOFError("Presentation send connection closed")
                    if written:
                        offset += written
                        if offset == len(packet):
                            if kind == "send-flush":
                                sent_epoch = packet_epoch
                            elif kind == "send-status":
                                last_status_sent = time.monotonic()
                            pending = None
                        else:
                            pending = (packet, offset, kind, packet_epoch)

                if pending is not None:
                    continue

                epoch, source, key, _, _ = self.ingress.config()
                if epoch != sent_epoch:
                    pcm_queue.clear()
                    pending = (encode({"kind": "flush", "key": key, "epoch": epoch}),
                               0, "send-flush", epoch)
                elif time.monotonic() - last_status_sent >= STATUS_INTERVAL:
                    with self.lock:
                        status = dict(self.status)
                    pending = (encode(status), 0, "send-status", epoch)
                else:
                    if not pcm_queue:
                        config, chunks, _ = self.ingress.take()
                        if config[0] == sent_epoch and config[1] == "video":
                            pcm_queue.extend(chunks)
                    while pcm_queue:
                        item_epoch, payload, gap = pcm_queue.popleft()
                        if source == "video" and self.ingress.current(item_epoch):
                            pending = (encode({"kind": "pcm", "key": key,
                                "epoch": item_epoch, "gap": gap,
                                "data": base64.b64encode(payload).decode("ascii")}),
                                0, "send-pcm", item_epoch)
                            break
        except (OSError, EOFError, ValueError, TypeError, RuntimeError) as error:
            if not self.stop.is_set():
                self.error = str(error)
                print(f"[CRS PRESENTATION CHILD] LINK_ERROR phase={phase} type={type(error).__name__} detail={error}",
                      file=sys.stderr, flush=True)
        finally:
            close_socket(self.socket)
            self.stopped.set()

    def close(self):
        self.ingress.close()
        self.stop.set()
        close_socket(self.socket)

    # NativeVideoOutput's existing audio facade, with gain applied only by the
    # parent's established sink. Decoder callbacks use ingress directly.
    def set_gain(self, gain):
        pass

    def flush(self, source):
        self.ingress.flush(source)
