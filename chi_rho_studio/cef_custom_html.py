from __future__ import annotations

import base64
import binascii
import json
import mmap
import os
import shutil
import struct
import time
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QEvent, QObject, QProcess, QRectF, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QPainter, QPalette, QWheelEvent
from PySide6.QtWidgets import QApplication, QMenu, QStackedLayout, QWidget

from .html_package_policy import html_package_root_for_url
from .cef_runtime_paths import resolve_cef_helper, cef_build_hint
from .video_frame_capture import VideoFrameCapture
from .preview_appearance import paint_preview_checkerboard
from .presentation_audio import PresentationAudio, presentation_audio

HEADER_BYTES = 64
MAGIC = 0x46535243  # CRSF
VERSION = 2
HEADER = struct.Struct("<6I2Q24s")

INPUT_SHIFT = 1 << 0
INPUT_CTRL = 1 << 1
INPUT_ALT = 1 << 2
INPUT_META = 1 << 3
INPUT_KEYPAD = 1 << 4
INPUT_REPEAT = 1 << 5
INPUT_LEFT = 1 << 8
INPUT_MIDDLE = 1 << 9
INPUT_RIGHT = 1 << 10


def _input_modifiers(modifiers, buttons=Qt.MouseButton.NoButton, repeat=False) -> int:
    mask = 0
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        mask |= INPUT_SHIFT
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        mask |= INPUT_CTRL
    if modifiers & Qt.KeyboardModifier.AltModifier:
        mask |= INPUT_ALT
    if modifiers & Qt.KeyboardModifier.MetaModifier:
        mask |= INPUT_META
    if modifiers & Qt.KeyboardModifier.KeypadModifier:
        mask |= INPUT_KEYPAD
    if repeat:
        mask |= INPUT_REPEAT
    if buttons & Qt.MouseButton.LeftButton:
        mask |= INPUT_LEFT
    if buttons & Qt.MouseButton.MiddleButton:
        mask |= INPUT_MIDDLE
    if buttons & Qt.MouseButton.RightButton:
        mask |= INPUT_RIGHT
    return mask


def _cef_mouse_button(button) -> int:
    if button == Qt.MouseButton.MiddleButton:
        return 2
    if button == Qt.MouseButton.RightButton:
        return 3
    return 1


def _qt_key_to_vkey(key: int) -> int:
    if ord("A") <= key <= ord("Z"):
        return key
    if ord("0") <= key <= ord("9"):
        return key
    mapping = {
        int(Qt.Key.Key_Backspace): 0x08,
        int(Qt.Key.Key_Tab): 0x09,
        int(Qt.Key.Key_Return): 0x0D,
        int(Qt.Key.Key_Enter): 0x0D,
        int(Qt.Key.Key_Shift): 0x10,
        int(Qt.Key.Key_Control): 0x11,
        int(Qt.Key.Key_Alt): 0x12,
        int(Qt.Key.Key_Pause): 0x13,
        int(Qt.Key.Key_CapsLock): 0x14,
        int(Qt.Key.Key_Escape): 0x1B,
        int(Qt.Key.Key_Space): 0x20,
        int(Qt.Key.Key_PageUp): 0x21,
        int(Qt.Key.Key_PageDown): 0x22,
        int(Qt.Key.Key_End): 0x23,
        int(Qt.Key.Key_Home): 0x24,
        int(Qt.Key.Key_Left): 0x25,
        int(Qt.Key.Key_Up): 0x26,
        int(Qt.Key.Key_Right): 0x27,
        int(Qt.Key.Key_Down): 0x28,
        int(Qt.Key.Key_Insert): 0x2D,
        int(Qt.Key.Key_Delete): 0x2E,
    }
    if key in mapping:
        return mapping[key]
    f1 = int(Qt.Key.Key_F1)
    f12 = int(Qt.Key.Key_F12)
    if f1 <= key <= f12:
        return 0x70 + (key - f1)
    return 0


def _reserved_crs_shortcut(event: QKeyEvent) -> bool:
    key = int(event.key())
    mods = event.modifiers()
    if int(Qt.Key.Key_F1) <= key <= int(Qt.Key.Key_F12):
        return True
    if key in {
        int(Qt.Key.Key_Up),
        int(Qt.Key.Key_Down),
        int(Qt.Key.Key_PageUp),
        int(Qt.Key.Key_PageDown),
        int(Qt.Key.Key_Home),
    }:
        return True
    if key == int(Qt.Key.Key_Space) and mods == Qt.KeyboardModifier.NoModifier:
        return True
    if key in {int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)} and (
        mods & Qt.KeyboardModifier.ControlModifier
    ):
        return True
    return False


class _FrameReader:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.file = None
        self.mm = None
        self.sequence = 0
        self._frame_bytes = b""

    def close(self) -> None:
        if self.mm is not None:
            self.mm.close()
            self.mm = None
        if self.file is not None:
            self.file.close()
            self.file = None
        self.sequence = 0
        self._frame_bytes = b""

    def _ensure_open(self) -> bool:
        if self.mm is not None:
            return True
        try:
            if not self.path.exists() or self.path.stat().st_size < HEADER_BYTES:
                return False
            self.file = self.path.open("rb", buffering=0)
            self.mm = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
            return True
        except OSError:
            self.close()
            return False

    def read_new(self) -> QImage | None:
        if not self._ensure_open():
            return None
        raw = self.mm[:HEADER_BYTES]
        (
            magic,
            version,
            width,
            height,
            stride,
            pixel_format,
            seq1,
            _paint_ns,
            _reserved,
        ) = HEADER.unpack(raw)
        if magic != MAGIC or version != VERSION or pixel_format != 1:
            return None
        if width <= 0 or height <= 0 or seq1 == 0 or (seq1 & 1):
            return None
        if seq1 == self.sequence:
            return None
        end = HEADER_BYTES + stride * height
        if end > len(self.mm):
            return None
        frame = self.mm[HEADER_BYTES:end]
        seq2 = HEADER.unpack(self.mm[:HEADER_BYTES])[6]
        if seq2 != seq1 or (seq2 & 1):
            return None
        self.sequence = seq1
        self._frame_bytes = frame
        image = QImage(
            self._frame_bytes,
            width,
            height,
            stride,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        return image.copy()


class CefCustomHtmlSurface(QWidget):
    """Transparent Qt-painted CEF surface; Preview may forward input."""

    reloadRequested = Signal()

    def __init__(self, *, interactive: bool, command_sink=None, parent=None):
        super().__init__(parent)
        self.interactive = bool(interactive)
        self.command_sink = command_sink
        self._image = QImage()
        self._target = QRectF()
        # Keep the destination as normalized viewport coordinates too.  CEF
        # itself remains fixed at 1280x720; during a live Qt resize we can
        # therefore rescale the last completed frame immediately instead of
        # hiding the surface until the next geometry refresh.
        self._target_norm = QRectF()
        self._inside_content = False
        self._last_source_xy = (0, 0)
        self._context_position = None
        self._reload_shortcut_provider = None
        self._context_labels_provider = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        if self.interactive:
            self.setMouseTracking(True)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        else:
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_image(self, image: QImage) -> None:
        self._image = image.copy() if image is not None and not image.isNull() else QImage()
        self._sync_visibility()
        self.update()

    def clear_image(self) -> None:
        self._image = QImage()
        self.hide()
        self.update()

    def has_image(self) -> bool:
        return not self._image.isNull()

    def has_target_geometry(self) -> bool:
        return not self._target_norm.isEmpty()

    def set_target_geometry(self, geometry: dict | None) -> None:
        if not isinstance(geometry, dict) or not bool(geometry.get("visible", False)):
            self._target_norm = QRectF()
            self._target = QRectF()
            self._sync_visibility()
            return
        try:
            vw = float(geometry.get("viewport_width", 0.0))
            vh = float(geometry.get("viewport_height", 0.0))
            x = float(geometry.get("x", 0.0))
            y = float(geometry.get("y", 0.0))
            w = float(geometry.get("width", 0.0))
            h = float(geometry.get("height", 0.0))
        except (TypeError, ValueError, OverflowError):
            self._target_norm = QRectF()
            self._target = QRectF()
            self._sync_visibility()
            return
        if vw <= 1 or vh <= 1 or w <= 1 or h <= 1:
            self._target_norm = QRectF()
            self._target = QRectF()
            self._sync_visibility()
            return

        self._target_norm = QRectF(x / vw, y / vh, w / vw, h / vh)
        self._apply_normalized_target()
        self._sync_visibility()
        self.update()

    def _apply_normalized_target(self) -> None:
        """Scale the cached CEF destination immediately to this widget.

        The browser framebuffer does not change size when the operator window
        is dragged.  Keeping the target normalized lets QPainter continuously
        scale the most recent complete frame while Qt changes geometry, rather
        than briefly hiding the surface between resize and geometry-refresh
        events.
        """
        if (
            self._target_norm.isEmpty()
            or self.width() <= 1
            or self.height() <= 1
        ):
            self._target = QRectF()
            return
        self._target = QRectF(
            self._target_norm.x() * self.width(),
            self._target_norm.y() * self.height(),
            self._target_norm.width() * self.width(),
            self._target_norm.height() * self.height(),
        ).intersected(QRectF(self.rect()))

    def _sync_visibility(self) -> None:
        if not self._image.isNull() and not self._target.isEmpty():
            self.show()
            self.raise_()
        else:
            self.hide()

    def _map_to_source(self, position):
        if self._image.isNull() or self._target.isEmpty() or not self._target.contains(position):
            return None
        fx = (position.x() - self._target.x()) / self._target.width()
        fy = (position.y() - self._target.y()) / self._target.height()
        x = max(0, min(self._image.width() - 1, int(fx * self._image.width())))
        y = max(0, min(self._image.height() - 1, int(fy * self._image.height())))
        self._last_source_xy = (x, y)
        return x, y

    def _send(self, command: str) -> None:
        if self.interactive and self.command_sink is not None:
            self.command_sink(command)

    def set_reload_shortcut_provider(self, provider) -> None:
        self._reload_shortcut_provider = provider

    def set_context_labels_provider(self, provider) -> None:
        self._context_labels_provider = provider

    def show_context_menu(self, editable: bool, selection: bool) -> None:
        if not self.interactive or not self.isVisible() or self._context_position is None:
            return
        labels = self._context_labels_provider() if self._context_labels_provider else {}
        menu = QMenu(self)
        select_all = menu.addAction(labels.get("select_all", "Select All"))
        select_all.triggered.connect(
            lambda _checked=False: self._send("edit select-all")
        )
        menu.addSeparator()
        for label, command, enabled in (
            ("Cut", "cut", editable and selection),
            ("Copy", "copy", selection),
            ("Paste", "paste", editable),
        ):
            action = menu.addAction(labels.get(command, label))
            action.setEnabled(bool(enabled))
            if command == "copy":
                action.triggered.connect(
                    lambda _checked=False: self._send("copy-selected")
                )
            else:
                action.triggered.connect(
                    lambda _checked=False, command=command:
                    self._send(f"edit {command}")
                )
        menu.addSeparator()
        shortcut = (
            str(self._reload_shortcut_provider() or "").strip()
            if self._reload_shortcut_provider is not None
            else ""
        )
        reload_action = menu.addAction(
            labels.get("reload", "Reload") + (f"\t{shortcut}" if shortcut else "")
        )
        reload_action.triggered.connect(
            lambda _checked=False: self.reloadRequested.emit()
        )
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self._context_position)
        self._context_position = None

    def _send_leave(self, modifiers=0) -> None:
        if not self._inside_content:
            return
        x, y = self._last_source_xy
        self._send(f"move {x} {y} {modifiers} 1")
        self._inside_content = False

    def paintEvent(self, event) -> None:
        if self._image.isNull() or self._target.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(self._target, self._image)
        painter.end()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Do not hide/clear the CEF surface here.  That old behavior caused a
        # visible black/blank flash during interactive window resizing.  CEF
        # remains fixed-size, so repaint the cached frame at the new Qt size
        # immediately and let the host's normal refresh_geometry() follow up.
        self._apply_normalized_target()
        # Preserve the existing stacking order while resizing.  Visibility is
        # already authoritative from set_target_geometry()/set_image(); raising
        # here could momentarily put the scene surface above active Custom HTML.
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        mapped = self._map_to_source(event.position())
        modifiers = _input_modifiers(event.modifiers(), event.buttons())
        if mapped is None:
            self._send_leave(modifiers)
            event.ignore()
            return
        self._inside_content = True
        self._send(f"move {mapped[0]} {mapped[1]} {modifiers} 0")
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        mapped = self._map_to_source(event.position())
        if mapped is None:
            event.ignore()
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if event.button() == Qt.MouseButton.RightButton:
            self._context_position = event.globalPosition().toPoint()
        self._inside_content = True
        modifiers = _input_modifiers(event.modifiers(), event.buttons())
        self._send("focus 1")
        self._send(
            f"click {mapped[0]} {mapped[1]} {_cef_mouse_button(event.button())} 0 1 {modifiers}"
        )
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        mapped = self._map_to_source(event.position()) or self._last_source_xy
        modifiers = _input_modifiers(event.modifiers(), event.buttons())
        self._send(
            f"click {mapped[0]} {mapped[1]} {_cef_mouse_button(event.button())} 1 1 {modifiers}"
        )
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        mapped = self._map_to_source(event.position())
        if mapped is None:
            event.ignore()
            return
        modifiers = _input_modifiers(event.modifiers(), event.buttons())
        self._send(
            f"click {mapped[0]} {mapped[1]} {_cef_mouse_button(event.button())} 0 2 {modifiers}"
        )
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        mapped = self._map_to_source(event.position())
        if mapped is None:
            event.ignore()
            return
        delta = event.angleDelta()
        modifiers = _input_modifiers(event.modifiers(), event.buttons())
        self._send(f"wheel {mapped[0]} {mapped[1]} {delta.x()} {delta.y()} {modifiers}")
        event.accept()

    def leaveEvent(self, event) -> None:
        self._send_leave()
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self._send("focus 1")
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._send("focus 0")
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if _reserved_crs_shortcut(event):
            event.ignore()
            return
        key = int(event.key())
        vkey = _qt_key_to_vkey(key)
        native = int(event.nativeScanCode())
        modifiers = _input_modifiers(event.modifiers(), repeat=event.isAutoRepeat())
        self._send(f"key 0 {vkey} {native} {modifiers} 0")
        for ch in event.text():
            codepoint = ord(ch)
            if 0 < codepoint <= 0xFFFF:
                self._send(f"key 2 {vkey} {native} {modifiers} {codepoint}")
        event.accept()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if _reserved_crs_shortcut(event):
            event.ignore()
            return
        key = int(event.key())
        vkey = _qt_key_to_vkey(key)
        native = int(event.nativeScanCode())
        modifiers = _input_modifiers(event.modifiers(), repeat=event.isAutoRepeat())
        self._send(f"key 1 {vkey} {native} {modifiers} 0")
        event.accept()


class CefMediaPreviewSurface(CefCustomHtmlSurface):
    """Enlarged Media Details input: wheel, left clicks and left-button drags."""

    def __init__(self, parent=None):
        super().__init__(interactive=True, parent=parent)
        self._left_pressed = False

    def cancel_drag(self) -> None:
        if not getattr(self, "_left_pressed", False):
            return
        self._left_pressed = False
        x, y = self._last_source_xy
        # Complete the press at a known in-content position before telling CEF
        # the pointer left. A late release after a leave may miss the iframe.
        self._send(f"move {x} {y} {INPUT_LEFT} 0")
        self._inside_content = True
        self._send(f"click {x} {y} 1 1 1 0")
        self._send_leave()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.UngrabMouse:
            self.cancel_drag()
        return super().event(event)

    def focusOutEvent(self, event) -> None:
        self.cancel_drag()
        super().focusOutEvent(event)

    def hideEvent(self, event) -> None:
        self.cancel_drag()
        super().hideEvent(event)

    def leaveEvent(self, event) -> None:
        self.cancel_drag()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._left_pressed and self._map_to_source(event.position()) is None:
            self.cancel_drag()  # Stop at the content edge, before the CEF leave.
            event.ignore()
            return
        buttons = event.buttons()
        if buttons not in (Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton):
            event.ignore()
            return
        if buttons == Qt.MouseButton.LeftButton and not self._left_pressed:
            event.ignore()  # A press outside this preview does not start a drag.
            return
        if buttons == Qt.MouseButton.NoButton:
            self.cancel_drag()  # Recover if the release was lost outside Qt.
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        if self._map_to_source(event.position()) is None:
            event.ignore()
            return
        self._left_pressed = True
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._left_pressed:
            event.ignore()
            return
        self._left_pressed = False
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        if self._map_to_source(event.position()) is None:
            event.ignore()
            return
        self._left_pressed = True
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.buttons() != Qt.MouseButton.NoButton:
            event.ignore()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        event.ignore()  # Keep keys with Qt, including the dialog's F11/Escape.

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        event.ignore()


def _fit_rect(width: float, height: float, ratio: float) -> QRectF:
    """Center a fixed-aspect rectangle inside the available Qt host area."""

    if width <= 1 or height <= 1 or ratio <= 0:
        return QRectF()
    viewport_ratio = width / height
    if viewport_ratio > ratio:
        fit_h = height
        fit_w = fit_h * ratio
    else:
        fit_w = width
        fit_h = fit_w / ratio
    return QRectF((width - fit_w) / 2.0, (height - fit_h) / 2.0, fit_w, fit_h)


def _scene_frame_rect(width: float, height: float) -> QRectF:
    """Return the 16:9 Qt destination for the fixed 1280x720 CEF framebuffer."""

    return _fit_rect(width, height, 16.0 / 9.0)


def _scene_stage_rect(snapshot: dict, role: str, width: float, height: float) -> QRectF:
    """Fit the fixed 16:9 stage once, including Presentation output."""

    return _scene_frame_rect(width, height)


def media_target_geometry(snapshot: dict, role: str, width: float, height: float) -> dict | None:
    """Mirror the renderer's Media card geometry without querying a live browser DOM.

    This intentionally follows ``resolvedCardGeometry`` in standard_renderer.
    It is used for the shared Custom-HTML overlay and the native-video opening.
    """

    if not isinstance(snapshot, dict):
        return None
    if str(snapshot.get("content_type", "")).casefold() != "announcement":
        return None
    stage = _scene_stage_rect(snapshot, role, float(width), float(height))
    if stage.isEmpty():
        return None

    mode = str(snapshot.get("video_mode") or "fullscreen").casefold()
    if role == "presentation" and snapshot.get("presentation_card_size") == "fullscreen":
        mode = "fullscreen"
    if mode == "fullscreen":
        target = stage
    else:
        size = "large" if role == "presentation" else str(snapshot.get("card_size") or "automatic").casefold()
        try:
            requested_width = float(snapshot.get("card_width", 75) or 75)
        except (TypeError, ValueError, OverflowError):
            requested_width = 75.0
        if size in {"automatic", "large"}:
            width_pct = 82.0
        elif size == "small":
            width_pct = 48.0
        elif size == "medium":
            width_pct = 65.0
        else:
            width_pct = requested_width
        width_pct = max(20.0, min(100.0, width_pct))
        stage_ratio = stage.width() / stage.height()
        media_ratio = 16.0 / 9.0
        height_pct = width_pct * stage_ratio / media_ratio
        if height_pct > 100.0:
            width_pct *= 100.0 / height_pct
            height_pct = 100.0
        target_w = stage.width() * width_pct / 100.0
        target_h = stage.height() * height_pct / 100.0
        position = "center" if role == "presentation" else str(snapshot.get("card_position") or "center").casefold()
        offset_x = (stage.width() - target_w) / 2.0
        offset_y = (stage.height() - target_h) / 2.0
        if position == "left":
            offset_x = 0.0
        elif position == "right":
            offset_x = stage.width() - target_w
        elif position == "top":
            offset_y = 0.0
        elif position == "bottom":
            offset_y = stage.height() - target_h
        target = QRectF(stage.x() + offset_x, stage.y() + offset_y, target_w, target_h)

    return {
        "visible": True,
        "x": target.x(),
        "y": target.y(),
        "width": target.width(),
        "height": target.height(),
        "viewport_width": float(width),
        "viewport_height": float(height),
    }


class CefCompositeSceneHost(QWidget):
    """CEF-painted standard scene plus an optional shared Custom-HTML layer.

    The standard Preview/Presentation scene is a role-specific CEF browser.
    Imported Custom HTML remains a separate shared CEF browser so both local
    surfaces see the exact same random/video/document state.
    """

    sceneFrameCommitted = Signal()
    customFrameCommitted = Signal()
    reloadRequested = Signal()

    def __init__(
        self,
        state,
        *,
        role: str,
        scene_command_sink=None,
        custom_command_sink=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        if role not in {"preview", "presentation"}:
            raise ValueError(f"Unsupported CEF scene role: {role}")
        self.state = state
        self.role = role
        self._preview_checkerboard = False
        if role == "presentation":
            # The fixed 16:9 CEF frame may be letterboxed in a resized output
            # window. Paint the exposed Qt host black, independent of the
            # browser frame and its selected Church Theme.
            palette = self.palette()
            palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
            self.setPalette(palette)
            self.setAutoFillBackground(True)
        interactive = role == "preview"
        self.scene_surface = CefCustomHtmlSurface(
            interactive=interactive,
            command_sink=scene_command_sink,
            parent=self,
        )
        self.custom_surface = CefCustomHtmlSurface(
            interactive=interactive,
            command_sink=custom_command_sink,
            parent=self,
        )
        self.scene_surface.reloadRequested.connect(self.reloadRequested.emit)
        self.custom_surface.reloadRequested.connect(self.reloadRequested.emit)
        self._custom_active = False
        # Monotonic count of standard-scene CEF frames committed into this Qt
        # host.  Cold-start native Video uses this to distinguish "the renderer
        # posted its ready beacon" from "the corresponding framebuffer has
        # actually crossed into Qt."  Those events can race during CEF startup.
        self._scene_frame_serial = 0
        layout = QStackedLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setStackingMode(QStackedLayout.StackingMode.StackAll)
        layout.addWidget(self.scene_surface)
        layout.addWidget(self.custom_surface)
        layout.setCurrentWidget(self.custom_surface)
        self._layout = layout
        # Geometry changes are cheap when the host is stable, but live window
        # dragging can produce a storm of intermediate Qt layout sizes.  Keep
        # painting/scaling the last completed CEF frame immediately and debounce
        # only the authoritative target-geometry recalculation.
        self._resize_geometry_pending = False
        self._resize_geometry_timer = QTimer(self)
        self._resize_geometry_timer.setSingleShot(True)
        self._resize_geometry_timer.setInterval(45)
        self._resize_geometry_timer.timeout.connect(self._finish_resize_geometry)

        self._geometry_timer = QTimer(self)
        self._geometry_timer.setInterval(50)
        self._geometry_timer.timeout.connect(self._periodic_geometry_refresh)
        self._geometry_timer.start()

    def set_preview_checkerboard(self, enabled: bool) -> None:
        self._preview_checkerboard = self.role == "preview" and bool(enabled)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.role == "preview":
            painter = QPainter(self)
            if self._preview_checkerboard:
                paint_preview_checkerboard(painter, self.rect())
            else:
                snapshot = self.state.snapshot()
                color = "#f3f3f1" if snapshot.get("presentation_matte") == "light" else "#111111"
                painter.fillRect(self.rect(), QColor(color))
            painter.end()

    def set_reload_shortcut_provider(self, provider) -> None:
        self.scene_surface.set_reload_shortcut_provider(provider)
        self.custom_surface.set_reload_shortcut_provider(provider)

    def set_context_labels_provider(self, provider) -> None:
        self.scene_surface.set_context_labels_provider(provider)
        self.custom_surface.set_context_labels_provider(provider)

    def _full_geometry(self) -> dict | None:
        """Fit the fixed 1280x720 CEF raster without distorting it.

        The old gg implementation stretched the raster to the entire Qt host,
        which squashed a 16:9 scene whenever the operator layout became narrow
        or tall.  Keep the browser canvas 16:9 and letterbox/pillarbox it here.
        """

        frame = _scene_frame_rect(float(self.width()), float(self.height()))
        if frame.isEmpty():
            return None
        return {
            "visible": True,
            "x": frame.x(),
            "y": frame.y(),
            "width": frame.width(),
            "height": frame.height(),
            "viewport_width": float(self.width()),
            "viewport_height": float(self.height()),
        }

    def set_scene_frame(self, image: QImage) -> None:
        # CEF may deliver ~60 frames/sec.  Do not turn every frame into a host
        # geometry recalculation while Qt is live-resizing the operator window.
        # The surface itself immediately scales the last/new frame using its
        # normalized last-good target.  Geometry settles separately after the
        # resize debounce expires.
        if (
            not self.scene_surface.has_target_geometry()
            and not self._resize_geometry_pending
        ):
            self.refresh_geometry()
        self.scene_surface.set_image(image)
        self.scene_surface.show()
        self.scene_surface.lower()
        self._scene_frame_serial += 1
        self.sceneFrameCommitted.emit()

    def clear_scene_frame(self) -> None:
        self.scene_surface.clear_image()

    def set_custom_active(self, active: bool) -> None:
        self._custom_active = bool(active)
        if not self._custom_active:
            self.custom_surface.set_target_geometry(None)
            self.custom_surface.clear_image()
        else:
            self.refresh_geometry()

    def set_custom_frame(self, image: QImage) -> None:
        if not self._custom_active:
            return
        if (
            not self.custom_surface.has_target_geometry()
            and not self._resize_geometry_pending
        ):
            self.refresh_geometry()
        self.custom_surface.set_image(image)
        self.custom_surface.raise_()
        self.customFrameCommitted.emit()

    def scene_frame_available(self) -> bool:
        return self.scene_surface.has_image()

    def scene_frame_serial(self) -> int:
        return int(self._scene_frame_serial)

    def custom_frame_available(self) -> bool:
        return self._custom_active and self.custom_surface.has_image()

    def clear_custom_frame(self) -> None:
        self.custom_surface.clear_image()

    def _periodic_geometry_refresh(self) -> None:
        # The regular 50 ms refresh remains useful for renderer/state changes,
        # but it must not defeat the live-resize debounce.
        if self._resize_geometry_pending:
            return
        self.refresh_geometry()

    def _finish_resize_geometry(self) -> None:
        self._resize_geometry_pending = False
        self.refresh_geometry(force=True)

    def refresh_geometry(self, *, force: bool = False) -> None:
        # While resize events are still arriving, the last known good target is
        # authoritative.  paintEvent/resizeEvent keep scaling that target and
        # incoming CEF frames remain live.  Only geometry calculation is
        # postponed until the drag has been quiet for 45 ms.
        if self._resize_geometry_pending and not force:
            return

        # A momentary zero/invalid host size is normal while the operator drags
        # the main window.  Do not turn that transient layout state into
        # scene_surface.set_target_geometry(None), which would clear the cached
        # destination and hide the CEF scene until a later timer tick.
        geometry = self._full_geometry()
        if geometry is not None:
            self.scene_surface.set_target_geometry(geometry)
        if not self._custom_active:
            return
        try:
            snapshot = self.state.snapshot()
        except Exception:
            snapshot = {}
        geometry = media_target_geometry(snapshot, self.role, self.width(), self.height())
        # refresh_geometry() does not run while the resize debounce is active,
        # so a None here is an authoritative stable-state hide, not transient
        # live-resize geometry.  Preserve normal Custom HTML visibility rules.
        self.custom_surface.set_target_geometry(geometry)
        if geometry:
            self.custom_surface.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Restart the single-shot timer on every live resize event.  The CEF
        # surfaces themselves keep repainting/scaling immediately; this delays
        # only the authoritative rectangle calculation until Qt's layout has
        # stopped moving briefly.
        self._resize_geometry_pending = True
        self._resize_geometry_timer.start()



class CefCustomHtmlSession(QObject):
    frameReady = Signal(QImage)
    frameCleared = Signal()
    firstFrameReady = Signal()
    errorMessage = Signal(str)
    logMessage = Signal(str)
    mediaStateReady = Signal(dict)
    operatorStateReady = Signal(dict)
    viewStateReady = Signal(dict)
    queueThumbnailRepaintFence = Signal(object)
    contextMenuRequested = Signal(bool, bool)
    shutdownFinished = Signal()

    def __init__(
        self,
        *,
        application_root: Path,
        workspace_root: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 60,
        session_name: str = "custom-html",
        package_only: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.application_root = Path(application_root).resolve()
        self.workspace_root = Path(workspace_root).resolve()
        self.media_root = (self.workspace_root / "media").resolve()
        self.package_only = bool(package_only)
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.session_name = "".join(
            ch if ch.isalnum() or ch in {"-", "_"} else "-"
            for ch in str(session_name or "cef-session")
        ).strip("-") or "cef-session"
        self.helper_path = self._resolve_helper_path()
        self.runtime_root = (
            self.workspace_root / ".cef_runtime" / f"process-{os.getpid()}" / self.session_name
        )
        self.cache_root = self.runtime_root / "cache"
        self.runtime_root.mkdir(parents=True, exist_ok=True)
        self.cache_root.mkdir(parents=True, exist_ok=True)
        self._generation = 0
        self._frame_path = self.runtime_root / "frame-unassigned.bin"
        self._reader = _FrameReader(self._frame_path)
        self._last_frame_sequence = 0
        self._current_url = ""
        self._pending_url = ""
        self._last_image = QImage()
        self._shutdown_started = False
        self._async_shutdown_pending = False
        self._async_shutdown_timers = ()
        self._pcm_capture = False
        self._pcm_capture_failed = False
        self._audio_muted = False
        self._audio_volume = 100
        self._first_frame_seen = False
        self._closing_generation = 0
        self._parked = False
        self._suppress_frames = False
        self._reveal_after_load = False
        self._stdout_pending = b""
        self._queue_thumbnail_repaint_supported = False
        self.process = QProcess(self)
        self.process.started.connect(self._process_started)
        self.process.finished.connect(self._process_finished)
        self.process.readyReadStandardOutput.connect(self._read_stdout)
        self.process.readyReadStandardError.connect(self._read_stderr)
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(8)
        self.poll_timer.timeout.connect(self._poll_frame)
        self.poll_timer.start()

    def _resolve_helper_path(self) -> Path:
        return resolve_cef_helper(self.application_root)

    def resolve_url(self, value: str) -> str:
        value = str(value or "").strip()
        if value.startswith(("http://", "https://", "file://", "about:")):
            return value
        if value.startswith("/user-assets/"):
            relative = unquote(value.removeprefix("/user-assets/")).replace("\\", "/").strip("/")
            if not relative:
                return ""
            target = (self.media_root / relative).resolve()
            try:
                target.relative_to(self.media_root)
            except ValueError:
                self.errorMessage.emit(
                    f"CEF Custom HTML path escapes the portable media library: {value}"
                )
                return ""
            return QUrl.fromLocalFile(str(target)).toString()
        return QUrl.fromLocalFile(str(Path(value).expanduser().resolve())).toString()

    def available(self) -> bool:
        return self.helper_path.is_file() and os.access(self.helper_path, os.X_OK)

    @property
    def last_image(self) -> QImage:
        return self._last_image.copy() if not self._last_image.isNull() else QImage()

    @property
    def frame_path(self) -> Path:
        return Path(self._frame_path)

    def send_command(self, command: str) -> None:
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        self.process.write((command + "\n").encode("utf-8"))

    @property
    def queue_thumbnail_repaint_generation(self) -> int | None:
        if (
            self._queue_thumbnail_repaint_supported
            and not self._parked
            and not self._suppress_frames
            and not self._shutdown_started
            and not self._closing_generation
            and self.process.state() == QProcess.ProcessState.Running
        ):
            return self._generation
        return None

    def send_input_command(self, command: str) -> None:
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        if command.startswith("move ") and self.process.bytesToWrite() > 65536:
            return
        self.process.write((command + "\n").encode("utf-8"))

    def set_audio_muted(self, muted: bool) -> None:
        muted = bool(muted) or self._pcm_capture
        if self._audio_muted == muted:
            return
        self._audio_muted = muted
        self.send_command(
            f"mute {1 if self._audio_muted else 0}"
        )

    def set_audio_volume(self, percent: int) -> None:
        try:
            volume = int(percent)
        except (TypeError, ValueError):
            volume = 100

        volume = max(
            0,
            min(100, volume),
        )

        if self._audio_volume == volume:
            return

        self._audio_volume = volume
        self.send_command(
            f"volume {self._audio_volume}"
        )

    def warm(self) -> bool:
        """Keep an idle browser process ready on about:blank.

        This removes Chromium process/browser startup from the first Custom HTML
        take.  The blank document is hidden, so no imported page is left running
        while Custom HTML is inactive.
        """
        if self._shutdown_started:
            return False
        if not self.available():
            return False
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return True
        self._parked = True
        self._suppress_frames = True
        self._reveal_after_load = False
        self._start("about:blank")
        self.logMessage.emit(f"[CRS CEF] WARM session={self.session_name}")
        return True

    def show_url(
        self,
        value: str,
        *,
        force_reload: bool = False,
    ) -> bool:
        if self._shutdown_started:
            return False
        package_root_url = ""
        if self.package_only:
            try:
                root = html_package_root_for_url(self.media_root, value)
            except ValueError as error:
                self.logMessage.emit(f"[CRS CEF] PACKAGE_SOURCE_BLOCKED {error}")
                return False
            if root is None:
                self.logMessage.emit("[CRS CEF] PACKAGE_SOURCE_BLOCKED non-package URL")
                return False
            package_root_url = root.as_uri()
        url = self.resolve_url(value)
        if not url:
            return False
        if not self.available():
            self.errorMessage.emit(
                "CEF Custom HTML helper is not built. " + cef_build_hint()
            )
            return False
        state = self.process.state()
        if state == QProcess.ProcessState.NotRunning:
            self._parked = False
            self._suppress_frames = False
            self._reveal_after_load = False
            self._start(url, package_root_url)
            return True
        if self._closing_generation:
            self._pending_url = str(value)
            return True

        if (
            url == self._current_url
            and not self._parked
            and not force_reload
        ):
            self.send_command("show")
            self.send_command(f"mute {1 if self._audio_muted else 0}")
            self.send_command(f"volume {self._audio_volume}")
            return True

        # Navigate while hidden.  Qt can keep displaying the outgoing scene (or
        # the previous HTML frame for HTML -> HTML) until the incoming document
        # has completed its main-frame load and produces a fresh OSR frame.
        self._current_url = url
        self._first_frame_seen = False
        self._parked = False
        self._suppress_frames = True
        self._reveal_after_load = True
        self.send_command("focus 0")
        self.send_command("hide")
        if self.package_only:
            self.send_command("load-package " + package_root_url + " " + url)
        else:
            self.send_command("load " + url)
        return True

    def park(self) -> None:
        """Stop imported content but retain the initialized CEF process.

        The active document is replaced with about:blank while the browser is
        hidden.  This stops JS/CSS/video from the imported page without paying
        the Chromium startup cost on the next Custom HTML take.
        """
        self._pending_url = ""
        self._last_image = QImage()
        self.frameCleared.emit()
        self._first_frame_seen = False
        self._parked = True
        self._suppress_frames = True
        self._reveal_after_load = False
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self._current_url = ""
            self._reader.close()
            self.warm()
            return
        if self._closing_generation:
            return
        self._current_url = "about:blank"
        self.send_command("focus 0")
        self.send_command("mute 1")
        self.send_command("hide")
        self.send_command("load about:blank")
        self.logMessage.emit(f"[CRS CEF] PARK session={self.session_name} generation={self._generation}")

    def retire(self) -> None:
        """Fully destroy the process family (shutdown/error recovery path)."""
        self._pending_url = ""
        self._last_image = QImage()
        self.frameCleared.emit()
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self._current_url = ""
            self._reader.close()
            return
        if self._closing_generation:
            return
        self._parked = False
        self._suppress_frames = True
        self._reveal_after_load = False
        self._closing_generation = self._generation
        token = self._closing_generation
        self.send_command("hide")
        self.send_command("close")
        QTimer.singleShot(1800, lambda tok=token: self._retire_timeout(tok, False))
        QTimer.singleShot(3000, lambda tok=token: self._retire_timeout(tok, True))

    def _retire_timeout(self, token: int, hard: bool) -> None:
        if token != self._closing_generation or self.process.state() == QProcess.ProcessState.NotRunning:
            return
        if hard:
            self.logMessage.emit(f"[CRS CEF] KILL session={self.session_name} generation={token}")
            self.process.kill()
        else:
            self.logMessage.emit(f"[CRS CEF] TERMINATE session={self.session_name} generation={token}")
            self.process.terminate()

    def _prepare_framebuffer(self) -> None:
        old = self._frame_path
        self._reader.close()
        if old.name != "frame-unassigned.bin":
            try:
                old.unlink()
            except OSError:
                pass
        self._generation += 1
        self._frame_path = self.runtime_root / f"frame-{self._generation:04d}.bin"
        self._reader = _FrameReader(self._frame_path)
        self.logMessage.emit(
            f"[CRS CEF] FRAMEBUFFER_NEW session={self.session_name} generation={self._generation} path={self._frame_path}"
        )

    def _start(self, url: str, package_root_url: str = "") -> None:
        self._operator_bridge_version = 0
        self._view_bridge_version = 0
        self._queue_thumbnail_repaint_supported = False
        self._prepare_framebuffer()
        self._last_frame_sequence = 0
        self._stdout_pending = b""
        self._current_url = url
        self._last_image = QImage()
        self._first_frame_seen = False
        self._closing_generation = 0
        self.frameCleared.emit()
        args = [
            f"--url={url}",
            f"--frame-file={self._frame_path}",
            f"--width={self.width}",
            f"--height={self.height}",
            f"--fps={self.fps}",
            f"--root-cache-path={self.cache_root}",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-features=OptimizationGuideOnDeviceModel,OptimizationGuideModelExecution,LogOnDeviceMetricsOnStartup,OptimizationHints",
        ]
        if self._pcm_capture_failed:
            # No authenticated PCM endpoint is available. Disable Chromium's
            # physical audio output from process launch; the normal mute
            # commands also remain asserted, including after navigation.
            args.append("--disable-audio-output")
        if self.session_name == "queue-thumbnail":
            args.append("--queue-thumbnail-repaint")
        if self.package_only:
            args.append("--html-package-only")
            if package_root_url:
                args.append(f"--package-root={package_root_url}")
        self.process.setProgram(str(self.helper_path))
        self.process.setArguments(args)
        self.process.setWorkingDirectory(str(self.helper_path.parent))
        self.process.start()

    def _process_started(self) -> None:
        self.logMessage.emit(
            f"[CRS CEF] START session={self.session_name} generation={self._generation} pid={int(self.process.processId())} url={self._current_url}"
        )

    def _process_finished(self, code, status) -> None:
        finished_generation = self._generation
        finished_frame = self._frame_path
        self._queue_thumbnail_repaint_supported = False
        self._last_frame_sequence = 0
        self._reader.close()
        self._last_image = QImage()
        self.frameCleared.emit()
        try:
            finished_frame.unlink()
        except OSError:
            pass
        self.logMessage.emit(
            f"[CRS CEF] RETIRED session={self.session_name} generation={finished_generation} code={code} status={status}"
        )
        self._closing_generation = 0
        self._current_url = ""
        self._parked = False
        self._suppress_frames = False
        self._reveal_after_load = False
        pending = self._pending_url
        self._pending_url = ""
        if pending:
            QTimer.singleShot(0, lambda url=pending: self.show_url(url))

    def _read_stdout(self) -> None:
        self._stdout_pending += bytes(self.process.readAllStandardOutput())
        while b"\n" in self._stdout_pending:
            raw_line, self._stdout_pending = self._stdout_pending.split(b"\n", 1)
            line = raw_line.decode("utf-8", "replace").rstrip("\r")
            if not line:
                continue
            if self._handle_private_stdout_line(line):
                continue
            self.logMessage.emit(line)
            if "[CEF OSR] READY" in line:
                self.send_command(f"mute {1 if self._audio_muted else 0}")
                self.send_command(f"volume {self._audio_volume}")
                if self._parked:
                    self.send_command("hide")
                continue
            if "[CEF OSR] LOAD_END" in line and self._reveal_after_load:
                loaded_url = line.split(" url=", 1)[1].strip() if " url=" in line else ""
                # Ignore an about:blank completion left over from parking.  For
                # real pages, allow redirects by revealing on the first non-blank
                # main-frame completion after our requested navigation.
                if loaded_url == "about:blank" and self._current_url != "about:blank":
                    continue
                self._reveal_after_load = False
                self._suppress_frames = False
                self.send_command(f"mute {1 if self._audio_muted else 0}")
                self.send_command(f"volume {self._audio_volume}")
                self.send_command("show")
                self.logMessage.emit(
                    f"[CRS CEF] REVEAL session={self.session_name} generation={self._generation} url={loaded_url or self._current_url}"
                )

    def _handle_private_stdout_line(self, line: str) -> bool:
        if line == "[CEF OSR] QUEUE_THUMBNAIL_REPAINT 1":
            self._queue_thumbnail_repaint_supported = self.session_name == "queue-thumbnail"
            return True
        repaint_prefix = "[CEF OSR] QUEUE_REPAINT_FENCE "
        if line.startswith(repaint_prefix):
            generation = self.queue_thumbnail_repaint_generation
            parts = line[len(repaint_prefix):].split() if len(line) <= 128 else []
            if (
                generation is not None
                and len(parts) == 2
                and all(part.isascii() and part.isdecimal() for part in parts)
            ):
                request, fence = map(int, parts)
                if request > 0 and fence % 2 == 0:
                    self.queueThumbnailRepaintFence.emit((generation, request, fence))
            return True
        if line == "[CEF OSR] VIEW_BRIDGE 1":
            self._view_bridge_version = 1
            return True
        if line.startswith("[CEF OSR] VIEW_STATE "):
            if len(line) <= 65536:
                try:
                    value = json.loads(line.partition("VIEW_STATE ")[2])
                    if isinstance(value, dict):
                        self.viewStateReady.emit(value)
                except (ValueError, TypeError):
                    pass
            return True
        if line in ("[CEF OSR] OPERATOR_BRIDGE 1", "[CEF OSR] OPERATOR_BRIDGE 2"):
            self._operator_bridge_version = int(line[-1])
            return True
        if line.startswith("[CEF OSR] OPERATOR_STATE "):
            if len(line) <= (131072 if getattr(self, "_operator_bridge_version", 0) >= 2 else 32768):
                try:
                    value = json.loads(line.partition("OPERATOR_STATE ")[2])
                    if isinstance(value, dict):
                        self.operatorStateReady.emit(value)
                except (ValueError, TypeError):
                    pass
            return True
        if line.startswith("[CEF OSR] MEDIA_STATE "):
            if len(line) <= 16384:
                try:
                    value = json.loads(line.partition("MEDIA_STATE ")[2])
                    if isinstance(value, dict):
                        self.mediaStateReady.emit(value)
                except (ValueError, TypeError):
                    pass
            return True
        if line.startswith("[CEF OSR] CONTEXT_MENU "):
            self.contextMenuRequested.emit(
                "editable=1" in line,
                "selection=1" in line,
            )
            return True
        if line.startswith("[CEF OSR] CLIPBOARD_TEXT text64="):
            encoded = line.partition(" text64=")[2]
            try:
                selected_text = base64.b64decode(
                    encoded, validate=True
                ).decode("utf-8", "replace")
            except (ValueError, binascii.Error):
                return True
            QApplication.clipboard().setText(selected_text)
            return True
        return False

    def _read_stderr(self) -> None:
        text = bytes(self.process.readAllStandardError()).decode("utf-8", "replace")
        for line in text.splitlines():
            if line:
                self.logMessage.emit(line)

    def _poll_frame(self) -> None:
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        try:
            image = self._reader.read_new()
        except (BufferError, OSError, ValueError):
            return
        if image is None or image.isNull():
            return
        if self._suppress_frames:
            return
        self._last_image = image.copy()
        self._last_frame_sequence = self._reader.sequence
        self.frameReady.emit(image)
        if not self._first_frame_seen:
            self._first_frame_seen = True
            self.firstFrameReady.emit()
            self.logMessage.emit(f"[CRS CEF] FIRST_FRAME session={self.session_name} generation={self._generation}")

    def shutdown_async(self) -> None:
        """Retire an owned Settings preview without waiting in the GUI thread.

        The manager must retain this session until shutdownFinished. A normal
        application shutdown may still call shutdown() to drain it synchronously.
        """
        if self._shutdown_started:
            return
        self._shutdown_started = True
        self._async_shutdown_pending = True
        self.poll_timer.stop()
        self._pending_url = ""
        self._suppress_frames = True
        self._reveal_after_load = False
        self.set_audio_muted(True)
        self._last_image = QImage()

        # Owned timers are cancelled before session deletion. In particular,
        # no delayed lambda may act on a deleted session or a replacement helper.
        finish = QTimer(self)
        terminate = QTimer(self)
        kill = QTimer(self)
        self._async_shutdown_timers = (finish, terminate, kill)
        for timer in self._async_shutdown_timers:
            timer.setSingleShot(True)
        finish.timeout.connect(self._finish_async_shutdown)
        terminate.timeout.connect(self._terminate_async_shutdown)
        kill.timeout.connect(self._kill_async_shutdown)
        self.process.stateChanged.connect(self._async_shutdown_state_changed)
        self.process.errorOccurred.connect(self._async_shutdown_state_changed)
        if self.process.state() == QProcess.ProcessState.NotRunning:
            finish.start(0)
            return
        self.send_command("hide")
        self.send_command("close")
        terminate.start(1200)
        kill.start(2000)

    def _async_shutdown_state_changed(self, *_args) -> None:
        if (
            self._async_shutdown_pending
            and self.process.state() == QProcess.ProcessState.NotRunning
        ):
            # Let QProcess finished/error delivery and _process_finished complete
            # before removing its framebuffer/cache and releasing ownership.
            self._async_shutdown_timers[0].start(0)

    def _terminate_async_shutdown(self) -> None:
        if self._async_shutdown_pending and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()

    def _kill_async_shutdown(self) -> None:
        if self._async_shutdown_pending and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def _finish_async_shutdown(self) -> None:
        if self._async_shutdown_pending and self.process.state() == QProcess.ProcessState.NotRunning:
            self.shutdown()

    def shutdown(self) -> None:
        was_async = self._async_shutdown_pending
        if self._shutdown_started and not was_async:
            return
        self._shutdown_started = True
        self._async_shutdown_pending = False
        for timer in self._async_shutdown_timers:
            timer.stop()
        self.poll_timer.stop()
        self._pending_url = ""
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.send_command("hide")
            self.send_command("close")
            if not self.process.waitForFinished(1200):
                self.process.terminate()
                if not self.process.waitForFinished(800):
                    self.process.kill()
                    self.process.waitForFinished(800)
        self._reader.close()
        try:
            shutil.rmtree(self.runtime_root)
        except OSError:
            pass

        if was_async:
            self.shutdownFinished.emit()


class CefSettingsPreviewHost(QWidget):
    """Small CEF-painted standard-renderer surface for Settings/Appearance."""

    firstFrameReady = Signal()

    def __init__(
        self,
        *,
        application_root: Path,
        workspace_root: Path,
        url: str,
        session_name: str,
        audio_output=None,
        media_pointer_input: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.surface = (
            CefMediaPreviewSurface(parent=self)
            if media_pointer_input else
            CefCustomHtmlSurface(interactive=False, command_sink=None, parent=self)
        )
        layout = QStackedLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.surface)
        self._layout = layout
        self.session = CefCustomHtmlSession(
            application_root=application_root,
            workspace_root=workspace_root,
            session_name=session_name,
            parent=self,
        )
        if media_pointer_input:
            self.surface.command_sink = self.session.send_input_command
        self._audio_output = audio_output
        self._audio_source = session_name
        self._preview_volume = 50
        self._audio_released = False
        if audio_output is not None:
            audio_output.capture(self.session, self._audio_source)
        self._preview_url = str(url)
        self._waiting_for_ready = True
        self._preview_muted = True
        self.session.set_audio_muted(True)
        self.session.frameReady.connect(self._set_frame)
        self.session.frameCleared.connect(self.surface.clear_image)
        self.session.firstFrameReady.connect(self.firstFrameReady.emit)
        self.session.logMessage.connect(self._load_preview_after_mute)
        self.session.logMessage.connect(print)
        # The helper starts on about:blank. Its first READY event is the
        # earliest point at which it can accept a mute command. Only then
        # load authored HTML, whose audio may autoplay immediately.
        if not self.session.warm():
            self._waiting_for_ready = False
            self.session.show_url(self._preview_url)

    def _load_preview_after_mute(self, message: str) -> None:
        if not self._waiting_for_ready or "[CEF OSR] READY" not in message:
            return
        self._waiting_for_ready = False
        self.session.send_command(
            f"mute {1 if self._preview_muted or self._audio_output is not None else 0}"
        )
        self.session.show_url(self._preview_url)

    def set_audio_volume(self, percent: int) -> None:
        self._preview_volume = max(0, min(100, int(percent)))
        if self._audio_output is None:
            self.session.set_audio_volume(self._preview_volume)
        elif self._audio_output.source == self._audio_source:
            # PCM is captured at unity; apply preview gain once at its own sink.
            self._audio_output.set_gain(self._preview_volume / 100.0)

    def set_audio_muted(self, muted: bool) -> None:
        self._preview_muted = bool(muted)
        if self._audio_output is None:
            self.session.set_audio_muted(self._preview_muted)
            return
        self.session.set_audio_muted(True)
        if not self._preview_muted and not self._audio_released:
            self._audio_output.select(
                self._audio_source, self._audio_source,
                gain=self._preview_volume / 100.0,
            )
        elif self._audio_output.source == self._audio_source:
            self._audio_output.select(None)

    def _release_audio(self) -> None:
        if self._audio_released:
            return
        self.set_audio_muted(True)
        self._audio_released = True
        if self._audio_output is not None:
            self._audio_output.release_capture(self.session)

    def _set_frame(self, image: QImage) -> None:
        self.surface.set_image(image)
        self._refresh_geometry()

    def _refresh_geometry(self) -> None:
        if self.width() <= 1 or self.height() <= 1:
            return
        self.surface.set_target_geometry(
            {
                "visible": True,
                "x": 0.0,
                "y": 0.0,
                "width": float(self.session.width),
                "height": float(self.session.height),
                "viewport_width": float(self.session.width),
                "viewport_height": float(self.session.height),
            }
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._refresh_geometry)

    def shutdown(self) -> None:
        cancel_drag = getattr(self.surface, "cancel_drag", None)
        if cancel_drag is not None:
            cancel_drag()
        self.surface.command_sink = None
        self._release_audio()
        self._waiting_for_ready = False
        self.session.shutdown()

    def detach_session(self, owner: QObject) -> CefCustomHtmlSession:
        """Detach all widget callbacks before the dialog deletes this host."""
        cancel_drag = getattr(self.surface, "cancel_drag", None)
        if cancel_drag is not None:
            cancel_drag()
        self.surface.command_sink = None
        self._release_audio()
        self._waiting_for_ready = False
        self.hide()
        session = self.session
        session.set_audio_muted(True)
        session.frameReady.disconnect(self._set_frame)
        session.frameCleared.disconnect(self.surface.clear_image)
        session.firstFrameReady.disconnect(self.firstFrameReady.emit)
        session.logMessage.disconnect(self._load_preview_after_mute)
        session.setParent(owner)
        return session




class CefQueueThumbnailRenderer(QObject):
    """Serialized, isolated CEF renderer for persistent queue preview PNGs."""

    errorMessage = Signal(str)
    thumbnailReady = Signal(str)

    def __init__(
        self,
        *,
        application_root: Path,
        workspace_root: Path,
        server_url: str,
        output_server,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.application_root = Path(application_root)
        self.workspace_root = Path(workspace_root)
        self.server_url = str(server_url).rstrip("/")
        self.output_server = output_server

        self.session = CefCustomHtmlSession(
            application_root=self.application_root,
            workspace_root=self.workspace_root,
            width=1280,
            height=720,
            fps=30,
            session_name="queue-thumbnail",
            parent=self,
        )
        self.session.set_audio_muted(True)
        self.session.errorMessage.connect(self.errorMessage.emit)
        self.session.logMessage.connect(print)
        self.session.frameReady.connect(self._frame_ready)
        self.session.frameCleared.connect(self._invalidate_repaint)
        self.session.queueThumbnailRepaintFence.connect(self._receive_repaint_fence)

        # Queue Video pixels use the shared isolated Qt Multimedia
        # representative-frame decoder. It has no audio sink and never touches
        # Preview or Presentation playback.
        self._video_capture = VideoFrameCapture(self)
        self._video_capture.frameReady.connect(
            self._video_capture_ready
        )
        self._video_capture.invalidMedia.connect(
            self._video_capture_invalid
        )

        self._token = ""
        self._url = ""
        self._pending: list[dict] = []
        self._active: dict | None = None
        self._versions: dict[str, int] = {}
        self._publish_revision = 0
        self._repaint_request_id = 0
        self._frame_serial = 0
        self._last_image = QImage()

        self._ready_timer = QTimer(self)
        self._ready_timer.setInterval(25)
        self._ready_timer.timeout.connect(self._poll_ready)
        self._ready_timer.start()

    def set_server_url(self, url: str) -> None:
        """Restart pending captures against the new address, preserving jobs."""
        jobs = ([self._active] if self._active is not None else []) + list(self._pending)
        self.cancel_all()
        self.server_url = str(url).rstrip("/")
        if self._token and self.output_server is not None:
            self.output_server.close_settings_preview_channel(self._token)
        self._token = ""
        self._url = ""
        for job in jobs:
            self.enqueue(
                job["occurrence_id"], job["state"], job["destination"],
                replace_existing=job["replace_existing"],
            )

    def _ensure_channel(self) -> bool:
        if self._token:
            return True
        if self.output_server is None:
            return False
        self._token = str(
            self.output_server.create_settings_preview_channel() or ""
        ).strip()
        if not self._token:
            return False
        separator = "&" if "?" in self.server_url else "?"
        self._url = (
            f"{self.server_url}{separator}role=settings-preview"
            f"&settings_token={self._token}&queue_thumbnail=1&native_video=1"
        )
        return True

    def enqueue(
        self,
        occurrence_id: str,
        state: dict,
        destination: Path,
        *,
        replace_existing: bool = False,
    ) -> None:
        occurrence_id = str(occurrence_id or "").strip()
        destination = Path(destination)
        if not occurrence_id or not isinstance(state, dict):
            return

        version = int(self._versions.get(occurrence_id, 0)) + 1
        self._versions[occurrence_id] = version

        self._pending = [
            job
            for job in self._pending
            if job.get("occurrence_id") != occurrence_id
        ]
        self._pending.append(
            {
                "occurrence_id": occurrence_id,
                "version": version,
                "state": dict(state),
                "destination": destination,
                "replace_existing": replace_existing,
            }
        )
        QTimer.singleShot(0, self._start_next)

    def cancel(self, occurrence_id: str) -> None:
        occurrence_id = str(occurrence_id or "").strip()
        if not occurrence_id:
            return
        self._versions[occurrence_id] = (
            int(self._versions.get(occurrence_id, 0)) + 1
        )
        self._pending = [
            job
            for job in self._pending
            if job.get("occurrence_id") != occurrence_id
        ]
        if (
            self._active is not None
            and self._active.get("occurrence_id") == occurrence_id
        ):
            self._stop_video_capture()
            self._active = None
            QTimer.singleShot(0, self._start_next)

    def cancel_all(self) -> None:
        ids = {
            str(job.get("occurrence_id", ""))
            for job in self._pending
            if job.get("occurrence_id")
        }
        if self._active is not None and self._active.get("occurrence_id"):
            ids.add(str(self._active["occurrence_id"]))
        for occurrence_id in ids:
            self._versions[occurrence_id] = (
                int(self._versions.get(occurrence_id, 0)) + 1
            )
        self._pending.clear()
        self._stop_video_capture()
        self._active = None
        self._park_if_idle()

    def _start_next(self) -> None:
        if self._active is not None:
            return

        while self._pending:
            job = self._pending.pop(0)
            occurrence_id = str(job.get("occurrence_id", ""))
            if int(job.get("version", -1)) != int(
                self._versions.get(occurrence_id, 0)
            ):
                continue

            destination = Path(job["destination"])
            if destination.is_file() and not job["replace_existing"]:
                continue

            if not self._ensure_channel():
                return

            self._publish_revision += 1
            revision = self._publish_revision
            state = dict(job["state"])
            state["revision"] = revision
            state["content_revision"] = revision
            state["output_transition_kind"] = "none"
            state["output_transition_duration"] = 0
            state["settings_preview_as_presentation"] = False

            video_required = bool(
                str(state.get("content_type", "")).casefold() == "announcement"
                and str(state.get("media_kind", "")).casefold() == "video"
                and str(state.get("video_url", "")).strip()
            )
            job["render_state"] = dict(state)
            job["video_required"] = video_required
            job["video_ready"] = not video_required
            job.pop("video_image", None)

            job["revision"] = revision
            job["started_at"] = time.monotonic()
            job["start_frame_serial"] = self._frame_serial
            self._active = job

            if not self.output_server.set_settings_preview_state(
                self._token, state
            ):
                self._active = None
                continue

            if not self.session.show_url(self._url):
                self._active = None
                continue
            job["helper_generation"] = self.session._generation

            if video_required:
                self._start_video_capture(job)
            else:
                self._stop_video_capture()
            return

        self._park_if_idle()

    def _stop_video_capture(self) -> None:
        self._video_capture.stop()

    def _start_video_capture(self, job: dict) -> None:
        state = job.get("render_state")
        if not isinstance(state, dict):
            return

        source = str(
            state.get("video_url")
            or state.get("media_url")
            or ""
        ).strip()
        if not source:
            return

        # The CRS local HTTP server provides byte-range support for Media
        # Video, so the isolated decoder can consume the same portable URL
        # already present in renderer state.
        base = QUrl(f"{self.server_url}/")
        source_url = base.resolved(
            QUrl(source)
        )

        self._stop_video_capture()

        job["video_source_url"] = (
            source_url.toString()
        )
        job["video_ready"] = False
        job.pop("video_image", None)

        self._video_capture.start(
            source_url
        )

    def _video_capture_invalid(
        self,
        source_url: str,
    ) -> None:
        job = self._active
        if (
            job is None
            or not bool(job.get("video_required"))
        ):
            return

        print(
            "[CRS Queue Preview] Qt Multimedia could not decode "
            f"{source_url}"
        )

    def _video_capture_ready(
        self,
        image: QImage,
    ) -> None:
        job = self._active
        if (
            job is None
            or not bool(job.get("video_required"))
            or bool(job.get("video_ready"))
            or image is None
            or image.isNull()
        ):
            return

        job["video_image"] = image.copy()
        job["video_ready"] = True

    def _frame_ready(self, image: QImage) -> None:
        if image is None or image.isNull():
            return
        self._frame_serial += 1
        self._last_image = image.copy()

    def _invalidate_repaint(self) -> None:
        job = self._active
        if job is not None and "repaint_request" in job:
            # Keep the request record so a parked or restarted job cannot
            # issue another request or fall through to the normal frame gate.
            job["repaint_invalidated"] = True

    def _receive_repaint_fence(self, response: tuple[int, int, int]) -> None:
        generation, request, fence = response
        job = self._active
        if (
            job is None
            or job.get("repaint_request") != (generation, request)
            or job.get("repaint_invalidated")
            or "repaint_fence" in job
            or self.session.queue_thumbnail_repaint_generation != generation
            or self._versions.get(job["occurrence_id"]) != job["version"]
        ):
            return
        job["repaint_fence"] = fence
        print(f"[CRS Queue Preview] repaint_fence request={request} generation={generation} sequence={fence}")

    def _poll_ready(self) -> None:
        job = self._active
        if job is None:
            return

        if time.monotonic() - float(job.get("started_at", 0.0)) > 8.0:
            occurrence_id = str(job.get("occurrence_id", ""))
            repaint = job.get("repaint_request")
            if repaint is not None:
                generation, request = repaint
                print(
                    f"[CRS Queue Preview] repaint_timeout request={request} generation={generation} "
                    f"qt_generation={self.session._generation} qt_sequence={self.session._last_frame_sequence}"
                )
            print(
                f"[CRS Queue Preview] timeout occurrence={occurrence_id}"
            )
            self._finish_active(save=False)
            return

        revision = int(job.get("revision", -1))
        ready_revision = int(
            self.output_server.settings_preview_ready_revision(
                self._token
            )
        )
        if ready_revision < revision:
            return

        # The HTTP ready acknowledgement can reach this Qt timer just before
        # the session's mmap poll has copied Chromium's corresponding final
        # paint. Record that handoff once, then give the frame reader several
        # normal poll intervals to catch up. If a newer frame arrives after
        # the acknowledgement we can use it immediately after the short
        # settle; if the acknowledged final frame was already copied, the
        # existing image remains authoritative.
        ready_seen_at = job.get("ready_seen_at")
        if ready_seen_at is None:
            job["ready_seen_at"] = time.monotonic()
            job["ready_frame_serial"] = self._frame_serial
            return

        ready_elapsed = time.monotonic() - float(ready_seen_at)
        ready_frame_serial = int(
            job.get("ready_frame_serial", self._frame_serial)
        )
        frame_after_ready = self._frame_serial > ready_frame_serial

        # 200 ms is roughly six polls at this renderer's 30 FPS. This is only
        # the browser->mmap handoff window; media readiness itself was already
        # acknowledged by the renderer.
        if ready_elapsed < 0.20:
            return

        if job["video_required"] and not job["video_ready"]:
            return

        occurrence_id = job["occurrence_id"]
        if self._versions.get(occurrence_id) != job["version"]:
            self._finish_active(save=False)
            return

        fresh_frame = self._frame_serial > job["start_frame_serial"]
        repaint = job.get("repaint_request")
        if repaint is not None:
            generation, request = repaint
            fence = job.get("repaint_fence")
            sequence = self.session._last_frame_sequence
            if (
                job.get("repaint_invalidated")
                or self.session.queue_thumbnail_repaint_generation != generation
                or ready_revision != revision
                or fence is None
                or sequence <= fence
                or not fresh_frame
                or self._last_image.isNull()
            ):
                return
            print(
                f"[CRS Queue Preview] repaint_received request={request} generation={generation} "
                f"sequence={sequence}"
            )
        elif not fresh_frame:
            if not job["video_required"] or ready_revision != revision:
                return
            generation = self.session.queue_thumbnail_repaint_generation
            if generation is not None and generation == job["helper_generation"]:
                self._repaint_request_id += 1
                request = self._repaint_request_id
                job["repaint_request"] = (generation, request)
                print(
                    f"[CRS Queue Preview] repaint_request request={request} generation={generation} "
                    f"occurrence={occurrence_id} revision={revision} "
                    f"qt_sequence={self.session._last_frame_sequence}"
                )
                self.session.send_command(f"queue-thumbnail-repaint {request}")
            return
        elif self._last_image.isNull():
            return
        elif not frame_after_ready:
            print(
                f"[CRS Queue Preview] capture settled existing frame "
                f"occurrence={occurrence_id} revision={revision}"
            )

        self._finish_active(save=True)

    def _composite_video_frame(
        self,
        canvas: QImage,
        job: dict,
    ) -> QImage:
        if not bool(job.get("video_required")):
            return canvas

        frame = job.get("video_image")
        state = job.get("render_state")
        if (
            frame is None
            or frame.isNull()
            or not isinstance(state, dict)
            or canvas.isNull()
        ):
            return QImage()

        geometry = media_target_geometry(
            state,
            "preview",
            float(canvas.width()),
            float(canvas.height()),
        )
        if not isinstance(geometry, dict):
            return QImage()

        try:
            target = QRectF(
                float(geometry["x"]),
                float(geometry["y"]),
                float(geometry["width"]),
                float(geometry["height"]),
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            return QImage()

        if target.isEmpty():
            return QImage()

        result = canvas.copy()
        painter = QPainter(result)
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform,
            True,
        )

        # QVideoWidget's surface is black behind Contain letterboxing.
        painter.fillRect(target, QColor("#000000"))

        fit = str(state.get("video_fit", "contain")).casefold()
        target_width = max(1, int(round(target.width())))
        target_height = max(1, int(round(target.height())))

        if fit == "stretch":
            painter.drawImage(target, frame)
        else:
            aspect_mode = (
                Qt.AspectRatioMode.KeepAspectRatioByExpanding
                if fit == "cover"
                else Qt.AspectRatioMode.KeepAspectRatio
            )
            scaled = frame.scaled(
                target_width,
                target_height,
                aspect_mode,
                Qt.TransformationMode.SmoothTransformation,
            )

            if fit == "cover":
                source_x = max(
                    0,
                    (scaled.width() - target_width) // 2,
                )
                source_y = max(
                    0,
                    (scaled.height() - target_height) // 2,
                )
                cropped = scaled.copy(
                    source_x,
                    source_y,
                    target_width,
                    target_height,
                )
                painter.drawImage(target, cropped)
            else:
                x = target.x() + (
                    target.width() - scaled.width()
                ) / 2.0
                y = target.y() + (
                    target.height() - scaled.height()
                ) / 2.0
                painter.drawImage(
                    QRectF(
                        x,
                        y,
                        float(scaled.width()),
                        float(scaled.height()),
                    ),
                    scaled,
                )

        painter.end()
        return result

    def _save_thumbnail(self, job: dict) -> bool:
        destination = Path(job["destination"])
        destination.parent.mkdir(parents=True, exist_ok=True)

        image = self._last_image.copy()
        if bool(job.get("video_required")):
            image = self._composite_video_frame(image, job)
        if image.isNull():
            return False

        image = image.scaled(
            320,
            180,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if image.isNull():
            return False

        temporary = destination.with_name(
            f".{destination.name}.{os.getpid()}.tmp"
        )
        try:
            if not image.save(str(temporary), "PNG"):
                return False
            os.replace(temporary, destination)
            return True
        except OSError:
            return False
        finally:
            try:
                temporary.unlink()
            except OSError:
                pass

    def _finish_active(self, *, save: bool) -> None:
        job = self._active
        self._active = None
        self._stop_video_capture()
        if job is not None and save and self._save_thumbnail(job):
            self.thumbnailReady.emit(str(job.get("occurrence_id", "")))
        QTimer.singleShot(0, self._start_next)

    def _park_if_idle(self) -> None:
        if self._active is not None or self._pending:
            return
        # Stop arbitrary Custom HTML/video/animation while retaining a warm CEF
        # process for the next queue preview.
        self.session.park()

    def is_idle(self) -> bool:
        """Return True only when no queue thumbnail is active or waiting."""
        return self._active is None and not self._pending

    def shutdown(self) -> None:
        self._ready_timer.stop()
        self.cancel_all()
        if self._token and self.output_server is not None:
            self.output_server.close_settings_preview_channel(self._token)
        self._token = ""
        self.session.shutdown()


class CefCustomHtmlManager(QObject):
    """CEF-first local renderer coordinator.

    Preview and Presentation each receive a role-specific standard-renderer CEF
    session. Imported Custom HTML uses one additional shared CEF session whose
    pixels are composited over both standard scene surfaces.
    """

    statusMessage = Signal(str)

    def __init__(
        self,
        state,
        *,
        application_root: Path,
        workspace_root: Path,
        server_url: str,
        output_server=None,
        parent=None,
    ):
        super().__init__(parent)
        self.state = state
        self.application_root = Path(application_root)
        self.workspace_root = Path(workspace_root)
        self.server_url = str(server_url).rstrip("/")
        self.output_server = output_server
        self.session = CefCustomHtmlSession(
            application_root=self.application_root,
            workspace_root=self.workspace_root,
            session_name="custom-html",
            package_only=True,
            parent=self,
        )
        self.session.set_audio_muted(True)
        self.preview_scene_session = CefCustomHtmlSession(
            application_root=self.application_root,
            workspace_root=self.workspace_root,
            session_name="preview-scene",
            parent=self,
        )
        self.preview_scene_session.set_audio_muted(True)
        # Keep one Presentation standard-scene browser warm even while the
        # Presentation window is closed.  It continues following OutputState via
        # the normal role=presentation renderer URL, so opening Presentation can
        # attach to an already-composed card/background instead of visibly
        # assembling a cold CEF scene for ~1 second.
        self.presentation_scene_session = CefCustomHtmlSession(
            application_root=self.application_root,
            workspace_root=self.workspace_root,
            session_name="presentation-scene-warm",
            parent=self,
        )
        self.presentation_scene_session.set_audio_muted(True)
        self.presentation_audio = presentation_audio(state)
        self.presentation_audio.configure_output_device(self.workspace_root)
        self.presentation_audio.errorMessage.connect(self._audio_error)
        self.presentation_audio.capture(self.session, "html")
        self.presentation_audio.capture(self.presentation_scene_session, "scene")
        self.media_preview_audio = PresentationAudio(
            self, thread_name="CRS Media Details Audio"
        )
        self.media_preview_audio.configure_output_device(
            self.workspace_root, filename="preview_audio.ini"
        )
        self.media_preview_audio.errorMessage.connect(self._audio_error)
        self._external_presentations = set()
        self._hosts: list[CefCompositeSceneHost] = []
        self._scene_sessions: dict[CefCompositeSceneHost, CefCustomHtmlSession] = {}
        self._presentation_serial = 0
        self._settings_preview_serial = 0
        self._settings_preview_hosts: list[CefSettingsPreviewHost] = []
        self._retiring_settings_sessions: list[CefCustomHtmlSession] = []
        self._settings_previews_shutting_down = False
        self._live_source = ""
        self._live_content_revision = -1
        self._media_request_serial = 0
        self._media_request = None
        self.session.mediaStateReady.connect(self._receive_media_state)
        self.media_state_timer = QTimer(self)
        self.media_state_timer.setInterval(100)
        self.media_state_timer.timeout.connect(self._request_media_state)
        self.media_state_timer.start()
        self._custom_visible = False
        # When Custom HTML exits, retain each host's last canonical CEF pixels
        # until its actual destination owns ready pixels.  Standard destinations
        # wait for their painted content revision; Video destinations wait until
        # the native-video controller has captured the outgoing composite.
        self._pending_custom_exit: dict[CefCompositeSceneHost, dict] = {}
        # Native Video and the 20 ms CEF coordinator timers are intentionally
        # independent. If Video captures an outgoing HTML composite before this
        # manager observes the state change, remember that revision so the later
        # HTML-exit pass does not wait for a callback that already happened.
        self._video_capture_revisions: dict[CefCompositeSceneHost, int] = {}
        from .html_view_memory import HtmlViewMemory
        self.view_memory = HtmlViewMemory(self)
        self._missing_helper_reported = False

        self.queue_thumbnail_renderer = CefQueueThumbnailRenderer(
            application_root=self.application_root,
            workspace_root=self.workspace_root,
            server_url=self.server_url,
            output_server=self.output_server,
            parent=self,
        )
        self.queue_thumbnail_renderer.errorMessage.connect(
            self._session_error
        )

        self.session.frameReady.connect(self._distribute_custom_frame)
        self.session.frameCleared.connect(self._clear_custom_frames)
        self.session.firstFrameReady.connect(self._custom_first_frame_ready)
        self.session.errorMessage.connect(self._session_error)
        self.session.logMessage.connect(print)
        self.preview_scene_session.errorMessage.connect(self._session_error)
        self.preview_scene_session.logMessage.connect(print)
        self.presentation_scene_session.errorMessage.connect(self._session_error)
        self.presentation_scene_session.logMessage.connect(print)

        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.sync_now)
        self.timer.start()
        QTimer.singleShot(0, self._warm_custom_session)
        QTimer.singleShot(0, self._warm_presentation_scene)

    @staticmethod
    def _html_source(snapshot: dict) -> str:
        live = (
            str(snapshot.get("content_type", "")).casefold() == "announcement"
            and str(snapshot.get("media_kind", "")).casefold() == "html"
            and not bool(snapshot.get("idle", False))
            and not bool(snapshot.get("transparent_blank", False))
        )
        if not live:
            return ""
        return str(snapshot.get("html_url") or snapshot.get("media_url") or "").strip()

    def _scene_url(self, role: str) -> str:
        url = f"{self.server_url}?role={role}&native_video=1"
        if os.name == "nt" and role in {"preview", "presentation"}:
            return f"{url}&native_stage_zoom=1"
        return url

    def set_server_url(self, url: str) -> None:
        """Reconnect local browser surfaces without replacing their Qt hosts."""
        old_url = self.server_url
        self.server_url = str(url).rstrip("/")
        if self.server_url == old_url:
            return
        sessions = {
            self.preview_scene_session: "preview",
            self.presentation_scene_session: "presentation",
        }
        for host, session in self._scene_sessions.items():
            sessions[session] = host.role
        for session, role in sessions.items():
            session.show_url(self._scene_url(role), force_reload=True)
        for host in self._settings_preview_hosts:
            if host._preview_url.startswith(old_url + "?"):
                host._preview_url = self.server_url + host._preview_url[len(old_url):]
                if not host._waiting_for_ready:
                    host.session.show_url(host._preview_url, force_reload=True)
        self.queue_thumbnail_renderer.set_server_url(self.server_url)
        # Authored HTML is a package-local file, so leave its playback intact.
        self.sync_presentation_audio_policy()

    def enqueue_queue_thumbnail(
        self,
        occurrence_id: str,
        state: dict,
        destination: Path,
        *,
        replace_existing: bool = False,
    ) -> None:
        self.queue_thumbnail_renderer.enqueue(
            occurrence_id, state, destination, replace_existing=replace_existing,
        )

    def cancel_queue_thumbnail(self, occurrence_id: str) -> None:
        self.queue_thumbnail_renderer.cancel(occurrence_id)

    def cancel_all_queue_thumbnails(self) -> None:
        self.queue_thumbnail_renderer.cancel_all()

    def queue_thumbnails_idle(self) -> bool:
        return self.queue_thumbnail_renderer.is_idle()

    def create_settings_preview_host(
        self, token: str, parent=None, *, media_audio: bool = False,
        media_pointer_input: bool = False,
    ) -> CefSettingsPreviewHost:
        token = str(token or "").strip()
        if not token:
            raise ValueError("Settings preview token is required")
        self._settings_preview_serial += 1
        separator = "&" if "?" in self.server_url else "?"
        url = (
            f"{self.server_url}{separator}role=settings-preview"
            f"&settings_token={token}&native_video=1"
        )
        host = CefSettingsPreviewHost(
            application_root=self.application_root,
            workspace_root=self.workspace_root,
            url=url,
            session_name=f"settings-preview-{self._settings_preview_serial}",
            audio_output=self.media_preview_audio if media_audio else None,
            media_pointer_input=media_pointer_input,
            parent=parent,
        )
        host.session.errorMessage.connect(self._session_error)
        self._settings_preview_hosts.append(host)
        return host

    def unregister_settings_preview_host(self, host: CefSettingsPreviewHost | None) -> None:
        if host is None or host not in self._settings_preview_hosts:
            return
        self._settings_preview_hosts.remove(host)
        if self._settings_previews_shutting_down:
            host.shutdown()
            return
        session = host.detach_session(self)
        self._retiring_settings_sessions.append(session)
        session.shutdownFinished.connect(self._settings_preview_session_finished)
        session.shutdown_async()

    def _settings_preview_session_finished(self) -> None:
        session = self.sender()
        if session in self._retiring_settings_sessions:
            self._retiring_settings_sessions.remove(session)
            session.deleteLater()

    def presentation_descriptor(self) -> dict:
        """Copy only primitives on the GUI thread; the bridge never reads Qt."""
        return {
            "scene_path": str(self.presentation_scene_session.frame_path),
            "custom_path": str(self.session.frame_path),
            "custom_source": self._live_source,
            "custom_revision": self._live_content_revision,
            "custom_ready": self._custom_visible,
        }

    def attach_external_presentation(self, owner) -> None:
        self._external_presentations.add(owner)
        self._warm_presentation_scene()
        self.sync_presentation_audio_policy()

    def detach_external_presentation(self, owner) -> None:
        self._external_presentations.discard(owner)
        self.sync_presentation_audio_policy()

    def create_host(self, role: str, parent=None) -> CefCompositeSceneHost:
        if role == "preview":
            scene_session = self.preview_scene_session
        elif role == "presentation":
            # The first Presentation window reuses the always-warm scene
            # session.  Additional simultaneous Presentation windows still get
            # independent sessions so their lifecycles cannot interfere.
            warm_in_use = any(
                existing is self.presentation_scene_session
                for existing in self._scene_sessions.values()
            )
            if not warm_in_use:
                scene_session = self.presentation_scene_session
            else:
                self._presentation_serial += 1
                scene_session = CefCustomHtmlSession(
                    application_root=self.application_root,
                    workspace_root=self.workspace_root,
                    session_name=f"presentation-scene-{self._presentation_serial}",
                    parent=self,
                )
                scene_session.set_audio_muted(True)
                scene_session.errorMessage.connect(self._session_error)
                scene_session.logMessage.connect(print)
        else:
            raise ValueError(f"Unsupported local CEF role: {role}")

        host = CefCompositeSceneHost(
            self.state,
            role=role,
            scene_command_sink=scene_session.send_input_command if role == "preview" else None,
            custom_command_sink=self.session.send_input_command if role == "preview" else None,
            parent=parent,
        )
        self._hosts.append(host)
        self._scene_sessions[host] = scene_session
        scene_session.frameReady.connect(host.set_scene_frame)
        if role == "preview":
            scene_session.contextMenuRequested.connect(host.scene_surface.show_context_menu)
            self.session.contextMenuRequested.connect(host.custom_surface.show_context_menu)
        scene_session.frameCleared.connect(host.clear_scene_frame)
        host.sceneFrameCommitted.connect(
            lambda host=host: self._maybe_finish_pending_custom_exit(host)
        )
        if not scene_session.last_image.isNull():
            host.set_scene_frame(scene_session.last_image)
        scene_session.show_url(self._scene_url(role))

        host.set_custom_active(self._custom_visible)
        if self._custom_visible and not self.session.last_image.isNull():
            host.set_custom_frame(self.session.last_image)
        self.sync_presentation_audio_policy()
        return host

    def unregister_host(self, host: CefCompositeSceneHost) -> None:
        if host in self._hosts:
            self._hosts.remove(host)
        self._pending_custom_exit.pop(host, None)
        self._video_capture_revisions.pop(host, None)
        scene_session = self._scene_sessions.pop(host, None)
        if scene_session is not None and scene_session not in {
            self.preview_scene_session,
            self.presentation_scene_session,
        }:
            scene_session.shutdown()
            scene_session.deleteLater()
        self.sync_presentation_audio_policy()
        self._park_custom_when_released()

    def preview_scene_image(self) -> QImage:
        return self.preview_scene_session.last_image

    def scene_image_for_host(self, host: CefCompositeSceneHost) -> QImage:
        session = self._scene_sessions.get(host)
        return session.last_image if session is not None else QImage()

    @staticmethod
    def _presentation_audio_policy(
        snapshot: dict,
    ) -> tuple[int, bool]:
        """Return effective Presentation volume and mute policy.

        A Take loads saved settings into the live output state. Quick
        Volume/Mute edits that same state without a separate mute gate.
        """

        raw_base = snapshot.get("video_output_volume", 100)

        try:
            base_volume = int(raw_base)
        except (TypeError, ValueError):
            base_volume = 100

        base_volume = max(
            0,
            min(100, base_volume),
        )

        effective_volume = base_volume
        muted = bool(snapshot.get("video_muted", False))

        return effective_volume, muted

    def sync_presentation_audio_policy(self) -> None:
        """Immediately synchronize CEF with live OutputState audio."""

        try:
            snapshot = self.state.snapshot()
        except Exception:
            return

        self._sync_presentation_audio_policy(
            snapshot
        )

    def _sync_presentation_audio_policy(
        self,
        snapshot: dict,
    ) -> None:
        volume, muted = (
            self._presentation_audio_policy(
                snapshot
            )
        )

        # Preview is permanently silent.
        self.preview_scene_session.set_audio_muted(
            True
        )

        # Presentation standard-scene CEF sessions follow the same
        # shared live Volume/Mute policy. The always-warm session
        # remains muted whenever no Presentation host owns it.
        warm_attached = False

        for host, scene_session in list(
            self._scene_sessions.items()
        ):
            if host.role != "presentation":
                continue

            if (
                scene_session
                is self.presentation_scene_session
            ):
                warm_attached = True

            scene_session.set_audio_volume(
                volume
            )
            scene_session.set_audio_muted(
                muted or scene_session is not self.presentation_scene_session
            )

        if not warm_attached:
            self.presentation_scene_session.set_audio_volume(
                volume
            )
            self.presentation_scene_session.set_audio_muted(
                True
            )

        # Imported Custom HTML uses one shared canonical CEF browser.
        # It may produce audio only while live and while at least one
        # Presentation host exists.
        presentation_open = any(
            owner.audio_active for owner in self._external_presentations
        ) or any(
            host.role == "presentation"
            for host in self._hosts
        )

        html_audio_allowed = bool(
            snapshot.get(
                "html_audio_allowed",
                False,
            )
        )

        # Only one local source owns PCM. Apply HTML gain once at the sink;
        # native Video follows the same linear live volume policy.
        audio_source = None
        target_html = self._html_source(snapshot)
        if presentation_open:
            if self._video_state(snapshot):
                audio_source = "video"
            elif (target_html and target_html == self._live_source
                  and self._custom_visible and not self.view_memory.hold_frames
                  and html_audio_allowed and not muted):
                audio_source = "html"
            elif not target_html and not self._live_source and not muted:
                audio_source = "scene"
        self.presentation_audio.select(
            audio_source,
            (snapshot.get("content_revision"), target_html,
             snapshot.get("video_url")),
        )
        if audio_source in {"html", "scene"}:
            self.presentation_audio.set_gain(volume / 100.0)

        self.session.set_audio_volume(
            volume
        )
        self.session.set_audio_muted(
            (not self._live_source)
            or (not presentation_open)
            or (not html_audio_allowed)
            or muted
        )

    @staticmethod
    def _video_state(snapshot: dict) -> bool:
        return bool(
            str(snapshot.get("content_type", "")).casefold() == "announcement"
            and str(snapshot.get("media_kind", "")).casefold() == "video"
            and snapshot.get("video_url")
            and not bool(snapshot.get("idle", False))
            and not bool(snapshot.get("transparent_blank", False))
        )

    def _standard_revision_ready(
        self, host: CefCompositeSceneHost, revision: int
    ) -> bool:
        if not host.scene_frame_available():
            return False
        server = self.output_server
        if server is None:
            return False
        try:
            return int(server.local_render_ready_revision(host.role)) >= int(revision)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False

    def local_target_ready(
        self, host: CefCompositeSceneHost, snapshot: dict
    ) -> bool:
        """Return True only when this host owns pixels for the requested state."""

        source = self._html_source(snapshot)
        if source:
            return bool(
                self._live_source == source
                and self._custom_visible
                and host.custom_frame_available()
            )
        revision = int(snapshot.get("content_revision", -1))
        return revision >= 0 and self._standard_revision_ready(host, revision)

    def release_custom_after_video_capture(
        self, host: CefCompositeSceneHost
    ) -> None:
        """Release held HTML pixels after Video captured the outgoing composite."""

        try:
            snapshot = self.state.snapshot()
        except Exception:
            return
        if not self._video_state(snapshot):
            return
        revision = int(snapshot.get("content_revision", -1))
        pending = self._pending_custom_exit.get(host)
        if pending and pending.get("kind") == "video":
            if revision >= int(pending.get("revision", -1)):
                self._release_pending_custom_host(host)
            return
        # The native 50 ms sync can beat the CEF manager's 20 ms state-change
        # observation depending on timer phase. Record an already-completed
        # capture only when this host still visibly owns Custom HTML.
        if host.custom_frame_available():
            self._video_capture_revisions[host] = revision

    def _release_pending_custom_host(self, host: CefCompositeSceneHost) -> None:
        self._pending_custom_exit.pop(host, None)
        try:
            host.set_custom_active(False)
        except RuntimeError:
            self.unregister_host(host)
            return
        self._park_custom_when_released()

    def _maybe_finish_pending_custom_exit(
        self, host: CefCompositeSceneHost
    ) -> None:
        pending = self._pending_custom_exit.get(host)
        if not pending or pending.get("kind") != "scene":
            return
        if self._standard_revision_ready(host, int(pending.get("revision", -1))):
            self._release_pending_custom_host(host)

    def _refresh_pending_custom_exit_targets(self, snapshot: dict) -> None:
        if not self._pending_custom_exit:
            return
        kind = "video" if self._video_state(snapshot) else "scene"
        revision = int(snapshot.get("content_revision", -1))
        for pending in self._pending_custom_exit.values():
            pending["kind"] = kind
            pending["revision"] = revision
        if kind == "scene":
            for host in list(self._pending_custom_exit):
                self._maybe_finish_pending_custom_exit(host)

    def _park_custom_when_released(self) -> None:
        if self._live_source or self._pending_custom_exit:
            return
        self.session.park()

    def _warm_custom_session(self) -> None:
        if not self.session.warm() and not self.session.available():
            self._session_error(
                "CEF Custom HTML helper is not built. " + cef_build_hint()
            )

    def _warm_presentation_scene(self) -> None:
        # Unlike imported Custom HTML, the CRS standard Presentation renderer is
        # trusted application content and should stay alive/current.  Keeping
        # this role-specific scene hot removes the visible cold-start ordering
        # where text/card appeared before the background after Open Presentation.
        if not self.presentation_scene_session.show_url(self._scene_url("presentation")):
            if not self.presentation_scene_session.available():
                self._session_error(
                    "CEF Presentation helper is not built. " + cef_build_hint()
                )

    def _request_media_state(self) -> None:
        if not self._live_source or not self._custom_visible:
            self._media_request = None
            return
        now = time.monotonic()
        if self._media_request and now - self._media_request[3] < 1:
            return
        self._media_request_serial = self._media_request_serial % 1000000000 + 1
        self._media_request = (self._media_request_serial, self._live_source,
                               self._live_content_revision, now)
        self.session.send_command(f"media-state {self._media_request_serial}")

    def _receive_media_state(self, value: dict) -> None:
        pending = self._media_request
        if not pending or value.get("request") != pending[0]:
            return
        self._media_request = None
        if (not self._custom_visible or self._live_source != pending[1]
                or self._live_content_revision != pending[2]
                or time.monotonic() - pending[3] > 1):
            return
        if self.output_server is not None:
            self.output_server.set_custom_html_audio_state(
                source=pending[1], revision=pending[2], media=value.get("media"),
                # Account for request/response transit without extrapolating
                # from the time the sample reaches an OBS client.
                sampled_at=time.time() - (time.monotonic() - pending[3]) / 2,
            )

    def _publish_output_mirror(self, *, ready: bool) -> None:
        if not ready:
            self._media_request = None
        server = self.output_server
        if server is None:
            return
        try:
            server.set_custom_html_mirror(
                source=self._live_source if ready or self._live_source else "",
                frame_path=self.session.frame_path if self._live_source else None,
                ready=bool(ready and self._live_source),
            )
        except (AttributeError, RuntimeError, OSError):
            pass

    def sync_now(self) -> None:
        try:
            snapshot = self.state.snapshot()
            source = self._html_source(snapshot)
            revision = int(snapshot.get("content_revision", -1))
        except Exception:
            return

        if not self.view_memory.before_navigation(snapshot, source, revision):
            return

        self._sync_presentation_audio_policy(
            snapshot
        )

        if source == self._live_source:
            if source and revision != self._live_content_revision:
                # The same published HTML URL may represent a new queue take
                # or a newly written Bake. Keep the outgoing raster visible,
                # but force CEF to reload the document and withhold readiness
                # until its first fresh frame arrives.
                self._live_content_revision = revision
                self._custom_visible = False
                self._publish_output_mirror(ready=False)
                if not self.session.show_url(
                    source,
                    force_reload=True,
                ):
                    self._clear_custom_frames()
                self.sync_presentation_audio_policy()
                return

            if source and self._custom_visible:
                for host in list(self._hosts):
                    host.refresh_geometry()
            elif not source:
                self._refresh_pending_custom_exit_targets(snapshot)
            return

        previous = self._live_source
        held_custom = bool(self._pending_custom_exit)
        self._live_source = source
        self._live_content_revision = revision
        # OBS output must never reveal a stale frame from the previous foreign
        # document. Publish the new identity immediately, but mark it not ready
        # until this navigation's first canonical CEF frame arrives.
        self._publish_output_mirror(ready=False)

        if source:
            self._video_capture_revisions.clear()
            # A rapid return to Custom HTML can reuse the still-held outgoing
            # HTML raster.  Otherwise, entering from a standard scene leaves the
            # standard CEF pixels visible until the new Custom frame is ready.
            self._pending_custom_exit.clear()
            if not previous and not held_custom:
                self._custom_visible = False
                for host in list(self._hosts):
                    try:
                        host.set_custom_active(False)
                    except RuntimeError:
                        self.unregister_host(host)
            if not self.session.show_url(source):
                self._custom_visible = False
                self._clear_custom_frames()
        else:
            # Do not immediately uncover the standard CEF layer. Preserve each
            # host's last Custom HTML pixels until the actual destination owns
            # ready pixels.  Standard destinations use the painted content
            # revision beacon; native Video releases the hold after it captures
            # this exact outgoing composite for its own startup cover.
            self._custom_visible = False
            self._pending_custom_exit.clear()
            kind = "video" if self._video_state(snapshot) else "scene"
            revision = int(snapshot.get("content_revision", -1))
            if kind != "video":
                self._video_capture_revisions.clear()
            for host in list(self._hosts):
                try:
                    if host.custom_frame_available():
                        captured_revision = self._video_capture_revisions.pop(host, -1)
                        if kind == "video" and captured_revision >= revision:
                            host.set_custom_active(False)
                        else:
                            self._pending_custom_exit[host] = {
                                "kind": kind,
                                "revision": revision,
                            }
                    else:
                        self._video_capture_revisions.pop(host, None)
                        host.set_custom_active(False)
                except RuntimeError:
                    self.unregister_host(host)
            if kind == "scene":
                for host in list(self._pending_custom_exit):
                    self._maybe_finish_pending_custom_exit(host)
            self._park_custom_when_released()
        self.sync_presentation_audio_policy()

    def _custom_first_frame_ready(self) -> None:
        if not self._live_source or self.view_memory.hold_frames:
            return
        self._custom_visible = True
        self._publish_output_mirror(ready=True)
        image = self.session.last_image
        for host in list(self._hosts):
            try:
                host.set_custom_active(True)
                if not image.isNull():
                    host.set_custom_frame(image)
            except RuntimeError:
                self.unregister_host(host)

    def _distribute_custom_frame(self, image: QImage) -> None:
        if not self._custom_visible or self.view_memory.hold_frames:
            return
        for host in list(self._hosts):
            try:
                host.set_custom_frame(image)
            except RuntimeError:
                self.unregister_host(host)

    def _clear_custom_frames(self) -> None:
        for host in list(self._hosts):
            if host in self._pending_custom_exit:
                continue
            try:
                host.clear_custom_frame()
            except RuntimeError:
                self.unregister_host(host)

    def _audio_error(self, message: str) -> None:
        # Audio can fail while this manager is still being constructed.
        # Do not consume or depend on the separate CEF helper warning state.
        print(f"[CRS AUDIO] ERROR {message}")
        self.statusMessage.emit(message)

    def _session_error(self, message: str) -> None:
        if not self._missing_helper_reported:
            self._missing_helper_reported = True
            self.statusMessage.emit(message)
        print(f"[CRS CEF] ERROR {message}")

    def shutdown(self) -> None:
        self.timer.stop()
        self.media_state_timer.stop()
        self.view_memory.shutdown()
        self._live_source = ""
        self._live_content_revision = -1
        self._publish_output_mirror(ready=False)
        self.queue_thumbnail_renderer.shutdown()
        self._settings_previews_shutting_down = True
        for host in list(self._settings_preview_hosts):
            self.unregister_settings_preview_host(host)
        self._settings_preview_hosts.clear()
        # The application event loop is about to stop. Drain any detached
        # preview sessions through the existing bounded shutdown policy.
        for session in list(self._retiring_settings_sessions):
            session.shutdown()
        self._custom_visible = False
        self._pending_custom_exit.clear()
        self._video_capture_revisions.clear()
        for host in list(self._hosts):
            try:
                host.set_custom_active(False)
            except RuntimeError:
                pass
        for host, scene_session in list(self._scene_sessions.items()):
            if scene_session not in {
                self.preview_scene_session,
                self.presentation_scene_session,
            }:
                scene_session.shutdown()
        self._hosts.clear()
        self._scene_sessions.clear()
        self.session.shutdown()
        self.preview_scene_session.shutdown()
        self.presentation_scene_session.shutdown()
        self.presentation_audio.close()
        self.media_preview_audio.close()
