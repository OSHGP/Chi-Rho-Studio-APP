"""Audience window running without the operator's Qt event loop."""
from __future__ import annotations

import os
from pathlib import Path
import sys

from PySide6.QtCore import QEvent, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QKeySequence, QPalette, QPixmap
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget

from .cef_custom_html import CefCompositeSceneHost, _FrameReader, media_target_geometry
from .native_video import NativeVideoOutput, RasterVideoBackdropController
from .presentation_link import PresentationClient, video_active, video_key
from .presentation_activation import APP_ID, restore_and_activate


class RemoteState:
    def __init__(self, audio):
        self.value = {}
        self._presentation_pcm_output = audio

    def snapshot(self):
        # This object is used only by the child GUI thread. Network updates are
        # copied from the locked mailbox, never applied from its worker thread.
        return dict(self.value)

    def report_announcement_metadata(self, revision, duration):
        self._presentation_pcm_output.set_status(metadata={
            "key": video_key(self.value), "position": duration})
        return True

    def mark_announcement_ended(self, revision, position=0.0):
        self._presentation_pcm_output.set_status(ended={
            "key": video_key(self.value), "position": position})
        return True


class PresentationWindow(QMainWindow):
    def __init__(self, client, message):
        super().__init__()
        self.client = client
        self.state = RemoteState(client)
        self.state.value = message["state"]
        self.render = message["render"]
        self.ready_revision = int(message["ready"])
        self.readers = {}
        self.scene_image = QImage()
        self._closing = False
        self._restore_state = Qt.WindowState.WindowNoState
        self._custom_identity = None
        self._consumed_custom_identity = None
        self._shortcut = None
        self._focus_shortcut = None
        self._focus_request = 0
        self._seeded = False
        self.resize(1280, 720)
        self.host = CefCompositeSceneHost(self.state, role="presentation", parent=self)
        self.stack = QStackedWidget(self)
        palette = self.stack.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self.stack.setPalette(palette)
        self.stack.setAutoFillBackground(True)
        self.native = NativeVideoOutput("presentation", self.state,
                                        Path(self.render["media_root"]), self.stack,
                                        report_transport=True)
        self.native.errorMessage.connect(lambda text: self.client.set_status(error=text))
        self.stack.addWidget(self.host)
        self.stack.addWidget(self.native)
        self.stack.setCurrentWidget(self.host)
        self.backdrop = RasterVideoBackdropController(
            lambda: self.scene_image,
            lambda: media_target_geometry(self.state.snapshot(), "presentation",
                                          self.stack.width(), self.stack.height()),
            self.native, self.stack, self.host, self,
            renderer_ready_provider=self.target_ready,
            outgoing_capture_callback=self.release_custom,
        )
        self.setCentralWidget(self.stack)
        self.fullscreen_action = QAction(self)
        self.fullscreen_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.fullscreen_action.triggered.connect(self.toggle_fullscreen)
        self.addAction(self.fullscreen_action)
        self.focus_action = QAction(self)
        self.focus_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.focus_action.triggered.connect(self.request_preview_focus)
        self.addAction(self.focus_action)
        self.timer = QTimer(self)
        self.timer.setInterval(8)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.apply_message(message)
        self.tick_frames()
        self.native.sync_now()
        self._seed_end_frame()
        self.timer.start()

    def _read(self, name, path):
        previous = self.readers.get(name)
        if previous is not None and str(previous.path) != path:
            previous.close()
            self.readers.pop(name)
            previous = None
        if not path:
            return None
        if previous is None:
            previous = self.readers[name] = _FrameReader(Path(path))
        try:
            return previous.read_new()
        except (OSError, ValueError):
            previous.close()
            return None

    def apply_message(self, message):
        self.state.value = message["state"]
        self.render = message["render"]
        self.ready_revision = int(message["ready"])
        snapshot = self.state.value
        self.client.ingress.select("video" if video_active(snapshot) else None, video_key(snapshot))
        self.setWindowTitle(self.render.get("title", "Chi Rho Studio -- Presentation Output"))
        shortcut = self.render.get("fullscreen_shortcut", "")
        if shortcut != self._shortcut:
            self._shortcut = shortcut
            self.fullscreen_action.setShortcut(QKeySequence(shortcut))
        shortcut = self.render.get("focus_shortcut", "")
        if shortcut != self._focus_shortcut:
            self._focus_shortcut = shortcut
            self.focus_action.setShortcut(QKeySequence(shortcut))

    def tick_frames(self):
        image = self._read("scene", self.render.get("scene_path", ""))
        if image is not None:
            self.scene_image = image
            self.host.set_scene_frame(image)
        snapshot = self.state.value
        source = self.render.get("custom_source", "")
        identity = (source, self.render.get("custom_revision"), self.render.get("custom_path"))
        current_html = (snapshot.get("media_kind") == "html"
                        and snapshot.get("content_type") == "announcement"
                        and not snapshot.get("idle") and not snapshot.get("transparent_blank"))
        target = snapshot.get("html_url") or snapshot.get("media_url") or ""
        fresh = (current_html and source == target and bool(source)
                 and self.render.get("custom_ready")
                 and self.render.get("custom_revision") == snapshot.get("content_revision"))
        if fresh:
            # A new navigation may reuse the same mmap. Reset the reader's
            # sequence once its parent reports the new document ready.
            if identity != self._consumed_custom_identity:
                old = self.readers.pop("custom", None)
                if old is not None:
                    old.close()
                self._consumed_custom_identity = identity
            image = self._read("custom", self.render.get("custom_path", ""))
            if image is not None:
                self.host.set_custom_active(True)
                self.host.set_custom_frame(image)
                self._custom_identity = identity
        elif not current_html and not video_active(snapshot):
            if self.target_ready(snapshot):
                self.release_custom()
        # Video releases the outgoing HTML only after capturing its startup
        # cover. A source reload keeps the outgoing raster until fresh pixels.

    def target_ready(self, snapshot):
        source = (snapshot.get("html_url") or snapshot.get("media_url") or "")
        if (snapshot.get("media_kind") == "html" and snapshot.get("content_type") == "announcement"
                and not snapshot.get("idle") and not snapshot.get("transparent_blank")):
            return (self.host.custom_frame_available() and self._custom_identity is not None
                    and self._custom_identity[:2] == (source, snapshot.get("content_revision")))
        return self.host.scene_frame_available() and self.ready_revision >= int(snapshot.get("content_revision", -1))

    def release_custom(self):
        self.host.set_custom_active(False)
        self._custom_identity = None

    def _seed_end_frame(self):
        if self._seeded:
            return
        self._seeded = True
        snapshot = self.state.value
        if (snapshot.get("announcement_playback_state") == "ended"
                and self.render.get("seed_key") == video_key(snapshot)):
            path = self.render.get("seed_path", "")
            if path:
                pixmap = QPixmap(path)
                if not pixmap.isNull():
                    self.native.seed_end_frame(pixmap)
                    self.native.sync_now()

    def tick(self):
        if self.client.stopped.is_set():
            self.close()
            return
        message, commands = self.client.take()
        if message is not None:
            self.apply_message(message)
        self.tick_frames()
        # Native timers remain independent; this immediate sync also ensures a
        # release-assets acknowledgement follows consumption of the Host state.
        if message is not None:
            self.native.sync_now()
        for command in commands:
            self.apply_command(command)
            self.client.set_status(ack=int(command["serial"]))
        self.client.set_status(fullscreen=self.isFullScreen(), minimized=self.isMinimized(), ready=True,
            scene_frames=self.host.scene_frame_serial(),
            custom_sequence=self.readers["custom"].sequence if "custom" in self.readers else 0,
            video_source=self.native._source_url,
            video_position_ms=self.native.player.position(),
            video_ready=not self.native._presentation_initial_frame_pending)

    def apply_command(self, command):
        action = command.get("action")
        if action == "fullscreen":
            self.toggle_fullscreen()
        elif action == "activate":
            restore_and_activate(self, str(command.get("token") or ""))
        elif action == "release_assets":
            root = Path(command["root"]).resolve()
            path = self.native._source_path
            if path is not None and Path(path).resolve().is_relative_to(root):
                # Inactive players otherwise retain their paused source. Drop
                # that handle before the parent removes a Guest mount.
                self.native._audio_receiver.enable(False)
                self.client.flush("video")
                self.native.player.stop()
                self.native.player.setSource(QUrl())
                self.native._source_url = ""
                self.native._source_path = None
                self.native.sync_now()
        elif action == "close":
            self.close()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.setWindowState(getattr(self, "_windowed_state", Qt.WindowState.WindowNoState))
        else:
            self._windowed_state = self.windowState() & ~(
                Qt.WindowState.WindowFullScreen | Qt.WindowState.WindowMinimized)
            self.setWindowState(self._windowed_state | Qt.WindowState.WindowFullScreen)
        self.show()

    def request_preview_focus(self):
        self._focus_request += 1
        self.client.set_status(focus_request=self._focus_request)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            current = self.windowState()
            # A minimized compositor state may omit fullscreen/maximized bits.
            if current & Qt.WindowState.WindowMinimized:
                old = event.oldState()
                if not old & Qt.WindowState.WindowMinimized:
                    self._restore_state = old & ~Qt.WindowState.WindowMinimized
            else:
                self._restore_state = current
            self.client.set_status(fullscreen=self.isFullScreen(), minimized=self.isMinimized())

    def closeEvent(self, event):
        if not self._closing:
            self._closing = True
            self.timer.stop()
            self.backdrop.shutdown()
            self.native.shutdown()
            for reader in self.readers.values():
                reader.close()
            self.client.close()
        super().closeEvent(event)


def run():
    port = os.environ.pop("CRS_PRESENTATION_PORT", "")
    token = os.environ.pop("CRS_PRESENTATION_TOKEN", "")
    if not port or len(token) != 64:
        return 2
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Chi Rho Studio Presentation")
    app.setDesktopFileName(APP_ID)
    app.setOrganizationName("Chi Rho Studio")
    app.setQuitOnLastWindowClosed(True)
    icon = Path(__file__).resolve().parent.parent / "assets" / "chi_rho_studio_icon.png"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    client = PresentationClient(port, token)
    holder = []
    timer = QTimer()

    def start_window():
        if client.stopped.is_set():
            app.exit(1)
            return
        message, commands = client.take()
        if message is None or not message.get("render", {}).get("media_root"):
            return
        try:
            window = PresentationWindow(client, message)
        except Exception:
            import traceback
            traceback.print_exc()
            app.exit(1)
            return
        holder.append(window)
        window.show()
        for command in commands:
            window.apply_command(command)
            client.set_status(ack=int(command["serial"]))
        timer.stop()

    timer.setInterval(10)
    timer.timeout.connect(start_window)
    timer.start()
    client.start()
    app.aboutToQuit.connect(client.close)
    result = app.exec()
    client.close()
    client.thread.join(timeout=1)
    return result


if __name__ == "__main__":
    raise SystemExit(run())
