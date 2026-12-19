"""Per-user-session operator ownership and bounded Qt local IPC.

The lock, not the socket endpoint, determines ownership. Only its owner may
remove a stale endpoint. Requests are acknowledged when queued, not when opened.
"""
from __future__ import annotations

from collections import deque
import hashlib
import os
from pathlib import Path
import sys
import time

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .launch_request import MAX_REQUEST_BYTES, decode_request, encode_request
from .windows_foreground import grant_foreground_to_owner

ACK = b"OK\n"
REJECT = b"NO\n"
MAX_PENDING = 32
IPC_TIMEOUT_MS = 15000


def _session_id() -> str:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        session = wintypes.DWORD()
        if not ctypes.windll.kernel32.ProcessIdToSessionId(
            os.getpid(), ctypes.byref(session)
        ):
            raise OSError("Could not identify the Windows logon session.")
        return f"windows-{session.value}"
    # XDG session identity is shared by desktop and terminal launches. When it
    # is absent, conservatively limit that user to one unlabelled session.
    return "unix-" + (os.environ.get("XDG_SESSION_ID") or "default")


class SingleInstance(QObject):
    def __init__(self, *, directory: Path | None = None,
                 session_id: str | None = None) -> None:
        super().__init__()
        if directory is None:
            location = QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.AppLocalDataLocation)
            if not location:
                raise OSError("No writable user application data location.")
            directory = Path(location) / "operator-ipc"
        directory.mkdir(parents=True, exist_ok=True)
        identity = str(directory.resolve()) + "|" + (session_id or _session_id())
        token = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
        self.name = "chi-rho-studio-" + token
        self.lock = QLockFile(str(directory / (token + ".lock")))
        # An old timestamp alone must not evict a live, long-running operator.
        self.lock.setStaleLockTime(0)
        self.server: QLocalServer | None = None
        self.pending: deque[Path | None] = deque()
        self.connections: dict[QLocalSocket, bytearray] = {}
        self.primary = False
        self.closed = False
        self.accepting_requests = lambda: True

    def start(self, path: Path | None) -> bool:
        """True: primary. False: secondary request acknowledged. Else raise."""
        request = encode_request(path)
        if not self.lock.tryLock(0):
            if self.lock.error() != QLockFile.LockError.LockFailedError:
                raise OSError("Could not acquire the Chi Rho Studio instance lock.")
            self._forward(request)
            return False
        self.primary = True
        try:
            QLocalServer.removeServer(self.name)
            self.server = QLocalServer(self)
            self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            self.server.newConnection.connect(self._accept)
            if not self.server.listen(self.name):
                raise OSError(self.server.errorString())
            if path is not None:
                self.pending.append(path)
            return True
        except BaseException:
            self.close()
            raise

    def _forward(self, request: bytes) -> None:
        # Retry only before sending. A missing acknowledgement after sending is
        # ambiguous; retrying then could open the same plan twice.
        deadline = time.monotonic() + IPC_TIMEOUT_MS / 1000
        socket = QLocalSocket()
        while time.monotonic() < deadline:
            socket.abort()
            socket.connectToServer(self.name)
            if socket.waitForConnected(200):
                break
            time.sleep(0.05)
        else:
            raise OSError("Chi Rho Studio is running but could not be contacted.")
        try:
            # Explorer may grant the new process foreground privileges. Pass
            # them only to the current operator, before delivering the request.
            # Denial is not an IPC failure and must not prevent plan opening.
            grant_foreground_to_owner(self.lock)
            if socket.write(request) != len(request):
                raise OSError("Could not send the launch request.")
            socket.flush()
            while socket.bytesToWrite() > 0:
                remaining = int((deadline - time.monotonic()) * 1000)
                if remaining <= 0 or not socket.waitForBytesWritten(remaining):
                    raise OSError("Could not send the launch request.")
            reply = bytearray()
            while time.monotonic() < deadline:
                reply.extend(bytes(socket.readAll()))
                if b"\n" in reply or len(reply) > len(ACK):
                    break
                remaining = max(1, int((deadline - time.monotonic()) * 1000))
                if not socket.waitForReadyRead(remaining):
                    reply.extend(bytes(socket.readAll()))
                    break
            if reply != ACK:
                raise OSError("Chi Rho Studio did not acknowledge the launch request.")
        finally:
            socket.abort()

    def _accept(self) -> None:
        while self.server is not None and self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            if socket is None:
                break
            if len(self.connections) >= MAX_PENDING:
                socket.abort()
                socket.deleteLater()
                continue
            self.connections[socket] = bytearray()
            socket.setReadBufferSize(MAX_REQUEST_BYTES + 1)
            timer = QTimer(socket)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda s=socket: self._drop(s))
            socket.disconnected.connect(lambda s=socket: self._drop(s))
            socket.readyRead.connect(lambda s=socket: self._read(s))
            timer.start(IPC_TIMEOUT_MS)
            self._read(socket)

    def _drop(self, socket: QLocalSocket) -> None:
        if self.connections.pop(socket, None) is not None:
            socket.abort()
            socket.deleteLater()

    def _read(self, socket: QLocalSocket) -> None:
        buffer = self.connections.get(socket)
        if buffer is None:
            return
        buffer.extend(bytes(socket.readAll()))
        if len(buffer) > MAX_REQUEST_BYTES:
            self._reply(socket, REJECT)
        elif b"\n" in buffer:
            try:
                if (buffer.count(b"\n") != 1 or len(self.pending) >= MAX_PENDING
                        or not self.accepting_requests()):
                    raise ValueError("Malformed or full request queue.")
                path = decode_request(bytes(buffer))
            except (ValueError, UnicodeError, RecursionError):
                self._reply(socket, REJECT)
                return
            self.pending.append(path)
            self._reply(socket, ACK)

    def _reply(self, socket: QLocalSocket, response: bytes) -> None:
        # Remove ownership before disconnect: its signal can run synchronously.
        self.connections.pop(socket, None)
        socket.write(response)
        socket.flush()
        socket.disconnectFromServer()
        if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            socket.deleteLater()
        else:
            socket.disconnected.connect(socket.deleteLater)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        for socket in list(self.connections):
            self._drop(socket)
        if self.server is not None:
            self.server.close()
            self.server = None
        if self.primary:
            QLocalServer.removeServer(self.name)
            self.lock.unlock()
            self.primary = False
        self.pending.clear()
