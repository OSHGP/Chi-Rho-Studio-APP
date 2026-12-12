"""Operator-side lifecycle for the isolated Presentation window."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile
import time

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from .presentation_link import PresentationBridge, video_key
from .presentation_activation import PresentationActivation


class PresentationController(QObject):
    closed = Signal()
    errorMessage = Signal(str)
    windowStateChanged = Signal()
    focusPreviewRequested = Signal()

    def __init__(self, translator, state, media_root, manager, fullscreen_action,
                 seed=None, parent=None):
        super().__init__(parent)
        self.translator, self.state = translator, state
        self.media_root, self.manager = Path(media_root), manager
        self.fullscreen_action = fullscreen_action
        self._closed = False
        self._closing = False
        self._started = False
        self._fullscreen = False
        self._minimized = False
        self._last_error = ""
        self._focus_request = 0
        self.runtime = Path(tempfile.mkdtemp(prefix="presentation-", dir=manager.workspace_root / ".cef_runtime"))
        self.seed_path = ""
        self.seed_key = None
        snapshot = state.snapshot()
        if (snapshot.get("announcement_playback_state") == "ended"
                and seed is not None and not seed.isNull()):
            path = self.runtime / "end-frame.png"
            if seed.save(str(path), "PNG"):
                self.seed_path, self.seed_key = str(path), video_key(snapshot)
        self.bridge = PresentationBridge(state, manager.presentation_audio.ingress,
            lambda: manager.output_server.local_render_ready_revision("presentation")
            if manager.output_server is not None else -1)
        self.activation = PresentationActivation(self)
        self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("CRS_PRESENTATION_PORT", str(self.bridge.port))
        env.insert("CRS_PRESENTATION_TOKEN", self.bridge.token)
        self.process.setProcessEnvironment(env)
        root = Path(__file__).resolve().parent.parent
        self.process.setWorkingDirectory(str(root))
        self.process.setProgram(sys.executable)
        self.process.setArguments(["--crs-presentation-child"] if getattr(sys, "frozen", False)
                                  else ["-m", "chi_rho_studio.presentation_process"])
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        # Drain process output continuously. Qt's default internal buffers must
        # not grow without bound if the multimedia backend is noisy.
        self.process.readyReadStandardOutput.connect(self._drain_stdout)
        self.process.readyReadStandardError.connect(self._drain_stderr)
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._tick)
        self._publish()

    def _publish(self):
        metadata = self.manager.presentation_descriptor()
        metadata.update(media_root=str(self.media_root),
            title=self.translator.tr("app.presentation", "Chi Rho Studio -- Presentation Output"),
            fullscreen_shortcut=self.fullscreen_action.shortcut().toString(),
            focus_shortcut=getattr(self.parent(), "keyboard_shortcuts", {}).get("focus_output_preview", ""),
            seed_path=self.seed_path, seed_key=self.seed_key)
        self.bridge.publish(metadata)

    def show(self):
        if self._started or self._closed:
            return
        self._started = True
        self._started_at = time.monotonic()
        self.manager.attach_external_presentation(self)
        self.bridge.start()
        self.timer.start()
        self.process.start()

    def _tick(self):
        if self._closed:
            return
        self._publish()
        status = self.bridge.read_status()
        if (not status.get("ready") and not self._closing
                and time.monotonic() - self._started_at > 15):
            self.errorMessage.emit("Presentation window startup timed out.")
            self.close()
            return
        focus_request = int(status.get("focus_request", 0))
        if focus_request > self._focus_request:
            self._focus_request = focus_request
            self.focusPreviewRequested.emit()
        flags = bool(status.get("fullscreen")), bool(status.get("minimized"))
        if flags != (self._fullscreen, self._minimized):
            self._fullscreen, self._minimized = flags
            self.windowStateChanged.emit()
        error = str(status.get("error") or self.bridge.error or "")
        if error and error != self._last_error and not self._closing:
            self._last_error = error
            self.errorMessage.emit(error)
        if self.bridge.stopped.is_set() and not self._closing:
            self.close()

    def _drain_stdout(self):
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace").strip()
        if output:
            print(output[-8192:])

    def _drain_stderr(self):
        output = bytes(self.process.readAllStandardError()).decode("utf-8", "replace").strip()
        if output:
            print(output[-8192:], file=sys.stderr)

    def _process_error(self, error):
        if not self._closing:
            self.errorMessage.emit(self.process.errorString())
        if error == QProcess.ProcessError.FailedToStart:
            self._finished()

    def _finished(self, *_args):
        if self._closed:
            return
        if (_args and not self._closing
                and (int(_args[0]) != 0 or _args[1] == QProcess.ExitStatus.CrashExit)):
            self.errorMessage.emit("Presentation process exited unexpectedly. Reopen Presentation to continue.")
        self._closed = True
        self.timer.stop()
        self.activation.close()
        self.bridge.close()
        self.manager.detach_external_presentation(self)
        shutil.rmtree(self.runtime, ignore_errors=True)
        self.closed.emit()
        self.deleteLater()

    def isFullScreen(self):
        return self._fullscreen

    @property
    def audio_active(self):
        return (self.bridge.connected.is_set() and not self.bridge.stop.is_set()
                and not self.bridge.stopped.is_set())

    def activate(self):
        if not self._closing and not self._closed:
            self.activation.request(self.process.processId(), self._send_activation)

    def _send_activation(self, token):
        if not self._closing and not self._closed:
            self.bridge.command("activate", token=token)

    def toggle_fullscreen(self):
        if not self._closing:
            self.bridge.command("fullscreen")

    def promote_for_video_take(self):
        # Raster-backed Presentation has no embedded browser to promote.
        pass

    def sync_presentation_audio(self):
        self.manager.sync_presentation_audio_policy()

    def release_assets(self, root):
        if self._closed:
            return True
        serial = self.bridge.command("release_assets", root=str(root))
        if self.bridge.wait_ack(serial, 2):
            return True
        # A child that cannot acknowledge must exit before mounted files can be
        # deleted. This exceptional bounded wait is never used opening Settings.
        return self.shutdown()

    def close(self):
        if self._closing or self._closed:
            return
        self._closing = True
        self.bridge.close()
        self.manager.sync_presentation_audio_policy()
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self._finished()
            return
        QTimer.singleShot(1000, self._terminate)
        QTimer.singleShot(2000, self._kill)

    def _terminate(self):
        if not self._closed and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()

    def _kill(self):
        if not self._closed and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def shutdown(self):
        """Drain before app/workspace teardown; regular close stays asynchronous."""
        self.close()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            if not self.process.waitForFinished(1000):
                self.process.terminate()
                if not self.process.waitForFinished(500):
                    self.process.kill()
                    self.process.waitForFinished(1000)
        stopped = self.process.state() == QProcess.ProcessState.NotRunning
        if stopped:
            self._finished()
        return stopped
