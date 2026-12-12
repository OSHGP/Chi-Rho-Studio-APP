from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QIcon, QIconEngine, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .interface_direction import navigation_label
from .control_reminders import set_control_reminder


class PaletteIconLabel(QLabel):
    """Refresh legend pixmaps when the workspace palette changes."""

    def __init__(self, kind, color=None, parent=None):
        super().__init__(parent)
        self._kind, self._color = kind, color
        self._refresh_icon()

    def _refresh_icon(self):
        color = self._color or self.palette().color(QPalette.ColorRole.Text).name()
        self.setPixmap(_operator_icon(self._kind, color).pixmap(QSize(16, 16)))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange,
                            QEvent.Type.StyleChange):
            self._refresh_icon()



def localized_obs_status_message(translator, message: str) -> str:
    """Translate standard status messages while retaining diagnostic details."""
    text = str(message or "").strip()
    key, fallback = {
        "connection refused": ("obs.connection_refused", "Connection refused"),
        "connecting to obs…": ("obs.connecting_to_obs", "Connecting to OBS…"),
        "authenticating with obs…": ("obs.authenticating", "Authenticating with OBS…"),
        "obs disconnected": ("obs.disconnected", "Disconnected"),
        "obs connection error": ("obs.connection_error", "Connection Error"),
        "qt websockets is not available in this build.": (
            "obs.websockets_unavailable", "Qt WebSockets is not available in this build."
        ),
        "connected": ("obs.connected", "Connected"),
        "disconnected": ("obs.disconnected", "Disconnected"),
        "connecting": ("obs.connecting", "Connecting…"),
        "connecting...": ("obs.connecting", "Connecting…"),
        "connecting…": ("obs.connecting", "Connecting…"),
        "obs integration disabled": ("obs.integration_disabled", "OBS integration disabled"),
        "obs not connected": ("obs.not_connected", "OBS not connected"),
    }.get(text.casefold(), ("", ""))
    return translator.tr(key, fallback) if key else text


ICON_SIZE = 24
MIN_OBS_SCENE_SLOTS = 0
MAX_OBS_SCENE_SLOTS = 8
DEFAULT_OBS_SCENE_SLOT_COUNT = 4
DEFAULT_OBS_SCENE_ICON = "scene"
DEFAULT_OBS_SCENE_ICON_COLOR = "#D7DCE1"
OBS_SCENE_ICON_OPTIONS: tuple[tuple[str, str], ...] = (
    ("scene", "Monitor"),
    ("camera", "Camera"),
    ("announcements", "Announcements"),
    ("person", "Person / Pastor"),
    ("baptism", "Baptism"),
    ("choir", "Choir"),
    ("piano", "Piano"),
    ("standby", "Please Stand By"),
    ("ending", "Ending"),
)
_OBS_SCENE_ICON_IDS = {item[0] for item in OBS_SCENE_ICON_OPTIONS}

MIN_QUICK_OUTPUT_SLOTS = 0
MAX_QUICK_OUTPUT_SLOTS = 12
MAX_FUNCTION_BUTTONS_PER_GROUP = 11
DEFAULT_QUICK_OUTPUT_SLOT_COUNT = 12
DEFAULT_QUICK_OUTPUT_ICON = "transparent"
DEFAULT_QUICK_OUTPUT_ICON_COLOR = "#D7DCE1"
# F1-F12 creation defaults follow the classic resistor color sequence.  These
# are only defaults: once assigned, an icon color belongs to the complete
# Function Button assignment and may duplicate any other button color.
FUNCTION_BUTTON_DEFAULT_ICON_COLORS: tuple[str, ...] = (
    "#8B4513",  # F1  Brown
    "#FF0000",  # F2  Red
    "#FFA500",  # F3  Orange
    "#FFFF00",  # F4  Yellow
    "#008000",  # F5  Green
    "#0000FF",  # F6  Blue
    "#8F00FF",  # F7  Violet
    "#808080",  # F8  Gray
    "#FFFFFF",  # F9  White
    "#000000",  # F10 Black
    "#D4AF37",  # F11 Gold
    "#C0C0C0",  # F12 Silver
)
QUICK_OUTPUT_ICON_OPTIONS: tuple[tuple[str, str], ...] = (
    ("transparent", "Transparent Blank"),
    ("idle", "Idle / Logo"),
    ("scripture", "Scripture"),
    ("play", "Play"),
    ("map", "Map"),
    ("media", "Media"),
    *OBS_SCENE_ICON_OPTIONS,
)
_QUICK_OUTPUT_ICON_IDS = {item[0] for item in QUICK_OUTPUT_ICON_OPTIONS}


def normalize_quick_output_icon(value) -> str:
    icon = str(value or "").strip().casefold()
    return icon if icon in _QUICK_OUTPUT_ICON_IDS else DEFAULT_QUICK_OUTPUT_ICON


def normalize_quick_output_icon_color(value) -> str:
    color = QColor(str(value or "").strip())
    if not color.isValid():
        color = QColor(DEFAULT_QUICK_OUTPUT_ICON_COLOR)
    return color.name(QColor.NameFormat.HexRgb).upper()


def function_button_default_icon_color(index: int) -> str:
    """Return the resistor-code creation color for fixed F1-F12 slot *index*."""
    try:
        slot = int(index)
    except (TypeError, ValueError):
        slot = 0
    slot = max(0, min(MAX_QUICK_OUTPUT_SLOTS - 1, slot))
    return FUNCTION_BUTTON_DEFAULT_ICON_COLORS[slot]


def normalize_obs_scene_icon(value) -> str:
    icon = str(value or "").strip().casefold()
    return icon if icon in _OBS_SCENE_ICON_IDS else DEFAULT_OBS_SCENE_ICON


def normalize_obs_scene_icon_color(value) -> str:
    color = QColor(str(value or "").strip())
    if not color.isValid():
        color = QColor(DEFAULT_OBS_SCENE_ICON_COLOR)
    return color.name(QColor.NameFormat.HexRgb).upper()


def normalize_function_button_group_sizes(value) -> list[int]:
    """Return up to four explicit Function Button group sizes.

    Groups are structural F-key ranges, not properties of an assignment.  A
    group may exist while empty; any slots left after the explicit groups form
    the contiguous ``No Group`` range.
    """
    if not isinstance(value, (list, tuple)):
        return []
    sizes: list[int] = []
    remaining = MAX_QUICK_OUTPUT_SLOTS
    for raw in list(value)[:4]:
        try:
            size = int(raw)
        except (TypeError, ValueError):
            size = 0
        size = max(0, min(MAX_FUNCTION_BUTTONS_PER_GROUP, size, remaining))
        sizes.append(size)
        remaining -= size
    return sizes


def function_button_groups_from_sizes(group_sizes) -> list[int]:
    """Map F1-F12 positions to explicit groups; 0 means ``No Group``."""
    sizes = normalize_function_button_group_sizes(group_sizes)
    groups: list[int] = []
    for group_number, size in enumerate(sizes, start=1):
        groups.extend([group_number] * size)
    groups.extend([0] * (MAX_QUICK_OUTPUT_SLOTS - len(groups)))
    return groups[:MAX_QUICK_OUTPUT_SLOTS]


def normalize_function_button_groups(slots: list[dict]) -> list[int]:
    """Sanitize already-structural Function Button group numbers.

    The old automatic six-button grouping rule is intentionally gone. Group
    boundaries are managed explicitly by ``function_button_group_sizes``.
    """
    source = slots if isinstance(slots, list) else []
    groups: list[int] = []
    for index in range(MAX_QUICK_OUTPUT_SLOTS):
        slot = source[index] if index < len(source) and isinstance(source[index], dict) else {}
        try:
            group = max(0, min(4, int(slot.get("group", 0))))
        except (TypeError, ValueError):
            group = 0
        groups.append(group)
    return groups


class _PaletteOperatorIconEngine(QIconEngine):
    """Resolve default glyph contrast when painted, including palette changes."""
    def __init__(self, kind: str):
        super().__init__()
        self.kind = kind
        self._cached_key = None
        self._cached_icon = None

    def clone(self):
        return _PaletteOperatorIconEngine(self.kind)

    def _icon(self):
        color = QGuiApplication.palette().color(QPalette.ColorRole.ButtonText).name()
        key = (color, QGuiApplication.layoutDirection())
        if key != self._cached_key:
            self._cached_icon = _operator_icon(self.kind, color)
            self._cached_key = key
        return self._cached_icon

    def paint(self, painter, rect, mode, state):
        self._icon().paint(painter, rect, Qt.AlignmentFlag.AlignCenter, mode, state)

    def pixmap(self, size, mode, state):
        return self._icon().pixmap(size, mode, state)

    def scaledPixmap(self, size, mode, state, scale):
        return self._icon().pixmap(size, scale, mode, state)

    def actualSize(self, size, mode, state):
        return self._icon().actualSize(size, mode, state)


def _operator_icon(kind: str, color: str | None = None) -> QIcon:
    # Explicit Function Button/status colors keep their existing renderer.
    if color is None:
        return QIcon(_PaletteOperatorIconEngine(kind))
    if QGuiApplication.layoutDirection() == Qt.LayoutDirection.RightToLeft:
        kind = {'previous': 'next', 'next': 'previous',
                'collapse': 'expand', 'expand': 'collapse'}.get(kind, kind)
    obs_plug = kind in {
        "obs_plug_connected", "obs_plug_disconnected", "obs_plug_error"
    }
    pixmap = QPixmap(32, 26) if obs_plug else QPixmap(ICON_SIZE, ICON_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if obs_plug:
        painter.scale(32 / ICON_SIZE, 26 / ICON_SIZE)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind in {"previous", "next"}:
        left = kind == "previous"
        x_tip = 6 if left else 18
        x_back = 14 if left else 10
        path = QPainterPath(QPointF(x_back, 5))
        path.lineTo(QPointF(x_tip, 12))
        path.lineTo(QPointF(x_back, 19))
        painter.drawPath(path)
        painter.drawLine(
            QPointF(x_tip, 12), QPointF(19 if left else 5, 12)
        )
    elif kind in {"collapse", "expand"}:
        # The panel sits on the right side: collapse points toward the right
        # edge, while expand points back toward the Preview on the left.
        left = kind == "expand"
        x_tip = 8 if left else 16
        x_back = 15 if left else 9
        path = QPainterPath(QPointF(x_back, 6))
        path.lineTo(QPointF(x_tip, 12))
        path.lineTo(QPointF(x_back, 18))
        painter.drawPath(path)
    elif kind == "transparent":
        size = 5
        origin = 5
        for row in range(3):
            for column in range(3):
                rect = QRectF(origin + column * size, origin + row * size, size, size)
                if (row + column) % 2 == 0:
                    painter.fillRect(rect, QColor(color))
                else:
                    painter.drawRect(rect)
    elif kind in {"idle", "scene"}:
        painter.drawRoundedRect(QRectF(4, 5, 16, 11), 1.5, 1.5)
        painter.drawLine(QPointF(12, 16), QPointF(12, 19))
        painter.drawLine(QPointF(8, 20), QPointF(16, 20))
        if kind == "scene":
            painter.drawRect(QRectF(7, 8, 10, 5))
    elif kind == "play":
        painter.drawRoundedRect(QRectF(5, 4, 14, 16), 2, 2)
        path = QPainterPath(QPointF(10, 8))
        path.lineTo(QPointF(16, 12))
        path.lineTo(QPointF(10, 16))
        path.closeSubpath()
        painter.setBrush(QColor(color))
        painter.drawPath(path)
        painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "remote":
        # A compact handheld remote: screen above three pairs of buttons.
        painter.drawRoundedRect(QRectF(5, 2, 14, 20), 2, 2)
        painter.drawRoundedRect(QRectF(8, 5, 8, 5), 0.75, 0.75)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        for y in (12.5, 15.5, 18.5):
            for x in (9.5, 14.5):
                painter.drawEllipse(QRectF(x - 1, y - 1, 2, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "pin":
        path = QPainterPath(QPointF(12, 22))
        path.cubicTo(QPointF(9, 17), QPointF(5, 13), QPointF(5, 9))
        path.cubicTo(QPointF(5, 0), QPointF(19, 0), QPointF(19, 9))
        path.cubicTo(QPointF(19, 13), QPointF(15, 17), QPointF(12, 22))
        painter.drawPath(path)
        painter.drawEllipse(QRectF(9.5, 6, 5, 5))
    elif kind == "map":
        # Three folded panels, kept distinct from the Scripture book glyph.
        path = QPainterPath(QPointF(3, 6))
        for x, y in ((9, 3), (15, 6), (21, 3), (21, 18),
                     (15, 21), (9, 18), (3, 21)):
            path.lineTo(QPointF(x, y))
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(9, 3), QPointF(9, 18))
        painter.drawLine(QPointF(15, 6), QPointF(15, 21))
    elif kind in {"visual_animated", "media"}:
        # Film strip: motion classification, independent of playback state.
        painter.drawRoundedRect(QRectF(3, 4, 18, 16), 1, 1)
        painter.drawLine(QPointF(7, 4), QPointF(7, 20))
        painter.drawLine(QPointF(17, 4), QPointF(17, 20))
        for y in (8, 12, 16):
            painter.drawLine(QPointF(3, y), QPointF(7, y))
            painter.drawLine(QPointF(17, y), QPointF(21, y))
        if kind == "visual_animated":
            triangle = QPainterPath(QPointF(10, 8))
            triangle.lineTo(QPointF(15, 12))
            triangle.lineTo(QPointF(10, 16))
            triangle.closeSubpath()
            painter.setBrush(QColor(color))
            painter.drawPath(triangle)
            painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "visual_static":
        # Framed landscape: a still visual, including static HTML packages.
        painter.drawRoundedRect(QRectF(3, 4, 18, 16), 1, 1)
        painter.drawEllipse(QRectF(15, 7, 3, 3))
        landscape = QPainterPath(QPointF(4, 18))
        landscape.lineTo(QPointF(9, 11))
        landscape.lineTo(QPointF(13, 16))
        landscape.lineTo(QPointF(16, 13))
        landscape.lineTo(QPointF(20, 18))
        painter.drawPath(landscape)
    elif kind == "builtin":
        # Built-in/protected marker.  The gold fill echoes the Chi Rho Studio
        # logo while the blue outline keeps the small glyph readable on both
        # light and dark application palettes.
        star_pen = QPen(QColor("#173A5E"), 1.5)
        star_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        star_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(star_pen)
        painter.setBrush(QColor(color))

        center_x = 12.0
        center_y = 12.0
        outer_radius = 8.0
        inner_radius = 3.55
        star_points: list[QPointF] = []
        for index in range(10):
            angle = math.radians(-90.0 + (index * 36.0))
            radius = outer_radius if index % 2 == 0 else inner_radius
            star_points.append(
                QPointF(
                    center_x + math.cos(angle) * radius,
                    center_y + math.sin(angle) * radius,
                )
            )
        star = QPainterPath(star_points[0])
        for point in star_points[1:]:
            star.lineTo(point)
        star.closeSubpath()
        painter.drawPath(star)
        painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "scripture":
        # Open-book / Scripture glyph with a small pen stroke.
        painter.drawLine(QPointF(4, 6), QPointF(11, 8))
        painter.drawLine(QPointF(4, 6), QPointF(4, 18))
        painter.drawLine(QPointF(4, 18), QPointF(11, 20))
        painter.drawLine(QPointF(11, 8), QPointF(11, 20))
        painter.drawLine(QPointF(20, 6), QPointF(13, 8))
        painter.drawLine(QPointF(20, 6), QPointF(20, 18))
        painter.drawLine(QPointF(20, 18), QPointF(13, 20))
        painter.drawLine(QPointF(13, 8), QPointF(13, 20))
        painter.drawLine(QPointF(15, 5), QPointF(19, 9))
    elif kind == "info":
        painter.drawEllipse(QRectF(5, 5, 14, 14))
        painter.drawPoint(QPointF(12, 8.5))
        painter.drawLine(QPointF(12, 11), QPointF(12, 16))
    elif kind in {"camera", "camera_slash"}:
        painter.drawRoundedRect(QRectF(4, 7, 16, 11), 2, 2)
        painter.drawRoundedRect(QRectF(8, 5, 6, 3), 1, 1)
        painter.drawEllipse(QRectF(9, 9, 6, 6))
        if kind == "camera_slash":
            slash_pen = QPen(QColor(color), 2.2)
            slash_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(slash_pen)
            painter.drawLine(QPointF(4, 4), QPointF(20, 20))
    elif kind == "announcements":
        path = QPainterPath(QPointF(4, 10))
        path.lineTo(QPointF(13, 7))
        path.lineTo(QPointF(13, 17))
        path.lineTo(QPointF(4, 14))
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(6, 14), QPointF(8, 19))
        painter.drawLine(QPointF(16, 9), QPointF(20, 7))
        painter.drawLine(QPointF(16, 12), QPointF(21, 12))
        painter.drawLine(QPointF(16, 15), QPointF(20, 17))
    elif kind == "person":
        painter.drawEllipse(QRectF(9, 4, 6, 6))
        painter.drawArc(QRectF(5, 10, 14, 11), 0, 180 * 16)
        painter.drawLine(QPointF(5, 16), QPointF(5, 20))
        painter.drawLine(QPointF(19, 16), QPointF(19, 20))
    elif kind == "baptism":
        path = QPainterPath(QPointF(12, 3))
        path.cubicTo(QPointF(10, 7), QPointF(6, 11), QPointF(6, 15))
        path.cubicTo(QPointF(6, 20), QPointF(9, 22), QPointF(12, 22))
        path.cubicTo(QPointF(15, 22), QPointF(18, 20), QPointF(18, 15))
        path.cubicTo(QPointF(18, 11), QPointF(14, 7), QPointF(12, 3))
        painter.drawPath(path)
    elif kind == "choir":
        painter.drawEllipse(QRectF(4, 5, 5, 5))
        painter.drawEllipse(QRectF(10, 3, 5, 5))
        painter.drawEllipse(QRectF(16, 5, 5, 5))
        painter.drawArc(QRectF(2, 10, 9, 10), 0, 180 * 16)
        painter.drawArc(QRectF(8, 8, 9, 12), 0, 180 * 16)
        painter.drawArc(QRectF(14, 10, 9, 10), 0, 180 * 16)
    elif kind == "piano":
        painter.drawRoundedRect(QRectF(3, 6, 18, 13), 1.5, 1.5)
        for x in (7, 11, 15, 19):
            painter.drawLine(QPointF(x, 6), QPointF(x, 19))
        painter.setBrush(QColor(color))
        for x in (5.5, 9.5, 13.5, 17.5):
            painter.drawRect(QRectF(x, 6, 3, 7))
        painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "standby":
        painter.drawRoundedRect(QRectF(5, 4, 14, 16), 2, 2)
        painter.drawLine(QPointF(9, 8), QPointF(9, 16))
        painter.drawLine(QPointF(15, 8), QPointF(15, 16))
    elif kind == "ending":
        painter.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
        painter.setBrush(QColor(color))
        painter.drawRect(QRectF(9, 9, 6, 6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
    elif kind in {"obs_plug_connected", "obs_plug_disconnected", "obs_plug_error"}:
        # Horizontal plug/socket pair; shape distinguishes the three states.
        joined = kind == "obs_plug_connected"
        error = kind == "obs_plug_error"
        left_face = 12.0 if joined else 8.0
        right_face = 12.0 if joined else 17.0

        left = QPainterPath(QPointF(left_face, 3))
        left.lineTo(QPointF(left_face - 2, 3))
        left.cubicTo(
            QPointF(left_face - 6, 3),
            QPointF(left_face - 6, 21),
            QPointF(left_face - 2, 21),
        )
        left.lineTo(QPointF(left_face, 21))
        left.closeSubpath()
        painter.drawPath(left)

        right = QPainterPath(QPointF(right_face, 3))
        right.lineTo(QPointF(right_face + 2, 3))
        right.cubicTo(
            QPointF(right_face + 6, 3),
            QPointF(right_face + 6, 21),
            QPointF(right_face + 2, 21),
        )
        right.lineTo(QPointF(right_face, 21))
        right.closeSubpath()
        painter.drawPath(right)

        painter.drawLine(QPointF(1, 12), QPointF(left_face - 5, 12))
        painter.drawLine(QPointF(right_face + 5, 12), QPointF(23, 12))

        if not joined:
            prong_end = 10.0 if error else 12.0
            for y in (9.0, 15.0):
                painter.drawLine(
                    QPointF(left_face, y), QPointF(prong_end, y)
                )

        if error:
            # A clean jagged break, without droplets or radiating marks.
            break_pen = QPen(QColor(color), 1.2)
            break_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            break_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(break_pen)
            tear = QPainterPath(QPointF(14, 4))
            tear.lineTo(QPointF(12, 9))
            tear.lineTo(QPointF(14, 12))
            tear.lineTo(QPointF(12, 15))
            tear.lineTo(QPointF(14, 20))
            painter.drawPath(tear)
    elif kind == "connect":
        painter.drawArc(QRectF(3, 6, 10, 10), 45 * 16, 180 * 16)
        painter.drawArc(QRectF(11, 8, 10, 10), 225 * 16, 180 * 16)
        painter.drawLine(QPointF(9, 14), QPointF(15, 10))
    elif kind == "disconnect":
        painter.drawArc(QRectF(2, 5, 9, 9), 45 * 16, 180 * 16)
        painter.drawArc(QRectF(13, 10, 9, 9), 225 * 16, 180 * 16)
        painter.drawLine(QPointF(10, 5), QPointF(12, 2))
        painter.drawLine(QPointF(14, 19), QPointF(12, 22))
    elif kind == "stream":
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(7, 7, 10, 10))
    elif kind == "transition":
        painter.drawLine(QPointF(5, 8), QPointF(17, 8))
        painter.drawLine(QPointF(14, 5), QPointF(18, 8))
        painter.drawLine(QPointF(14, 11), QPointF(18, 8))
        painter.drawLine(QPointF(19, 16), QPointF(7, 16))
        painter.drawLine(QPointF(10, 13), QPointF(6, 16))
        painter.drawLine(QPointF(10, 19), QPointF(6, 16))
    elif kind in {"volume", "muted"}:
        speaker = QPainterPath(QPointF(4, 10))
        speaker.lineTo(QPointF(8, 10))
        speaker.lineTo(QPointF(13, 6))
        speaker.lineTo(QPointF(13, 18))
        speaker.lineTo(QPointF(8, 14))
        speaker.lineTo(QPointF(4, 14))
        speaker.closeSubpath()
        painter.drawPath(speaker)
        if kind == "muted":
            painter.drawLine(QPointF(16, 9), QPointF(21, 15))
            painter.drawLine(QPointF(21, 9), QPointF(16, 15))
        else:
            painter.drawArc(QRectF(13, 8, 6, 8), -55 * 16, 110 * 16)
            painter.drawArc(QRectF(13, 5, 10, 14), -55 * 16, 110 * 16)
    elif kind == "settings":
        painter.drawEllipse(QRectF(9, 9, 6, 6))
        painter.drawEllipse(QRectF(5.5, 5.5, 13, 13))
        for angle in range(0, 360, 45):
            painter.save()
            painter.translate(12, 12)
            painter.rotate(angle)
            painter.drawLine(QPointF(0, -6.5), QPointF(0, -9))
            painter.restore()
    elif kind == "refresh":
        painter.drawArc(QRectF(5, 5, 14, 14), 35 * 16, 285 * 16)
        path = QPainterPath(QPointF(17.5, 5.5))
        path.lineTo(QPointF(19.5, 10))
        path.lineTo(QPointF(15, 9))
        painter.drawPath(path)
    elif kind == "edit":
        painter.drawRoundedRect(QRectF(5, 4, 12, 16), 1.5, 1.5)
        painter.drawLine(QPointF(8, 8), QPointF(14, 8))
        painter.drawLine(QPointF(8, 11), QPointF(13, 11))
        pen_path = QPainterPath(QPointF(12, 17))
        pen_path.lineTo(QPointF(19, 10))
        pen_path.lineTo(QPointF(21, 12))
        pen_path.lineTo(QPointF(14, 19))
        pen_path.closeSubpath()
        painter.drawPath(pen_path)
    elif kind == "status_ok":
        painter.drawEllipse(QRectF(4, 4, 16, 16))
        painter.drawLine(QPointF(8, 12), QPointF(11, 15))
        painter.drawLine(QPointF(11, 15), QPointF(17, 9))
    elif kind == "status_missing":
        path = QPainterPath(QPointF(12, 4))
        path.lineTo(QPointF(21, 20))
        path.lineTo(QPointF(3, 20))
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(12, 9), QPointF(12, 14))
        painter.drawPoint(QPointF(12, 17))
    painter.end()
    return QIcon(pixmap)



class ElidedButton(QPushButton):
    """Fixed-width button that never lets a long scene name expand a layout."""

    fullTextChanged = Signal(str)

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__("", parent)
        self._full_text = ""
        self._display_width = 166
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFullText(text)

    def setFullText(self, text: str) -> None:
        normalized = str(text or "")
        changed = normalized != self._full_text
        self._full_text = normalized
        self.setToolTip(self._full_text)
        self._refresh_elision()
        if changed:
            self.fullTextChanged.emit(self._full_text)

    def fullText(self) -> str:
        return self._full_text

    def setText(self, text: str) -> None:  # noqa: N802 - Qt naming
        self.setFullText(text)

    def setDisplayWidth(self, width: int) -> None:
        self._display_width = max(70, int(width))
        self.setFixedWidth(self._display_width)
        self._refresh_elision()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._refresh_elision()

    def _refresh_elision(self) -> None:
        icon_allowance = 28 if not self.icon().isNull() else 0
        width = max(20, self.width() - 24 - icon_allowance)
        metrics = QFontMetrics(self.font())
        shown = metrics.elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, width
        )
        QPushButton.setText(self, shown)


class StatusDot(QLabel):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(12, 12)
        self.setColor("#747b82")

    def setColor(self, color: str) -> None:  # noqa: N802 - Qt naming
        self.setStyleSheet(
            f"background: {color}; border-radius: 6px; border: 1px solid rgba(255,255,255,55);"
        )


class OperatorControlsPanel(QFrame):
    collapsedChanged = Signal(bool)

    def __init__(self, translator, parent: QWidget | None = None):
        super().__init__(parent)
        self.translator = translator
        self._mode = "side"
        self._collapsed = False
        self._connected = False
        self._connection_state = "disconnected"
        self._scene_slot_count = DEFAULT_OBS_SCENE_SLOT_COUNT
        self._scene_slots: list[dict[str, str]] = [
            {
                "scene": "",
                "label": "",
                "icon": DEFAULT_OBS_SCENE_ICON,
                "icon_color": DEFAULT_OBS_SCENE_ICON_COLOR,
            }
            for _ in range(MAX_OBS_SCENE_SLOTS)
        ]
        self._available_scenes: set[str] = set()
        self._quick_output_slot_count = DEFAULT_QUICK_OUTPUT_SLOT_COUNT
        self._function_shortcuts = [""] * MAX_QUICK_OUTPUT_SLOTS
        self._quick_output_slots: list[dict[str, str]] = []
        for index in range(MAX_QUICK_OUTPUT_SLOTS):
            if index == 0:
                slot = {
                    "label": "", "button_type": "quick_action",
                    "presentation_action": "transparent", "obs_scene": "",
                    "behavior": "toggle_previous", "icon": "transparent",
                    "icon_color": function_button_default_icon_color(index), "group": 1,
                }
            elif index == 1:
                slot = {
                    "label": "", "button_type": "quick_action",
                    "presentation_action": "idle", "obs_scene": "",
                    "behavior": "toggle_previous", "icon": "idle",
                    "icon_color": function_button_default_icon_color(index), "group": 1,
                }
            else:
                slot = {
                    "label": "", "button_type": "not_assigned",
                    "presentation_action": "keep", "obs_scene": "",
                    "behavior": "show_only", "icon": "scene",
                    "icon_color": function_button_default_icon_color(index),
                    "group": 1,
                }
            self._quick_output_slots.append(slot)
        self._active_quick_output_slot = -1
        self._quick_output_idle_live = False
        self._quick_output_transparent_live = False
        self._current_scene = ""
        self._function_group_names: list[str] = ["", "", "", ""]
        self._function_group_sizes: list[int] = []
        self._stream_active = False

        self.setFrameShape(QFrame.Shape.StyledPanel)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget(self)
        root.addWidget(self.stack)

        self.expanded_page = QWidget()
        self.expanded_page.setFixedWidth(190)
        self.expanded_layout = QVBoxLayout(self.expanded_page)
        self.expanded_layout.setContentsMargins(10, 8, 10, 8)
        self.expanded_layout.setSpacing(7)

        heading_row = QHBoxLayout()
        heading = QLabel(self.translator.tr("controls.title", "Controls"))
        heading.setStyleSheet("font-weight: 700;")
        heading_row.addWidget(heading)
        heading_row.addStretch(1)
        self.collapse_button = QToolButton()
        self.collapse_button.setIcon(_operator_icon("collapse"))
        self.collapse_button.setToolTip(
            self.translator.tr("controls.collapse", "Collapse controls")
        )
        self.collapse_button.clicked.connect(lambda: self.setCollapsed(True))
        heading_row.addWidget(self.collapse_button)
        self.expanded_layout.addLayout(heading_row)

        self.previous_button = ElidedButton(
            navigation_label(self.translator, "main.previous_short", "◀ Previous"),
            self.expanded_page,
        )
        self.next_button = ElidedButton(
            navigation_label(self.translator, "main.next_short", "Next ▶"),
            self.expanded_page,
        )
        self.package_controls_button = ElidedButton(
            self.translator.tr("controls.title", "Controls"), self.expanded_page)
        self.next_button.setMinimumHeight(42)
        self.next_button.setStyleSheet("font-size: 15px; font-weight: 700;")
        # Function Buttons are the single operator button surface.  The first
        # four keep their historical Quick Output attribute aliases for source
        # compatibility; F5-F12 replace the old visible Scene Button strip.
        self.quick_output_buttons = [
            ElidedButton(
                self.translator.tr(
                    "controls.function_button_number",
                    "Function Button {number}",
                    number=index,
                ),
                self.expanded_page,
            )
            for index in range(1, MAX_QUICK_OUTPUT_SLOTS + 1)
        ]
        self.transparent_button = self.quick_output_buttons[0]
        self.idle_button = self.quick_output_buttons[1]
        self.quick_output_3_button = self.quick_output_buttons[2]
        self.quick_output_4_button = self.quick_output_buttons[3]
        self.connection_button = ElidedButton(
            self.translator.tr("obs.connect", "Connect"),
            self.expanded_page,
        )
        self.connection_button.hide()

        # Legacy Scene Button widgets remain as hidden compatibility proxies
        # during migration.  They are no longer placed on the Operator Controls.
        self.scene_buttons = [
            ElidedButton(
                self.translator.tr(f"obs.scene_{index}", f"Scene {index}"),
                self.expanded_page,
            )
            for index in range(1, MAX_OBS_SCENE_SLOTS + 1)
        ]
        for button in (*self.quick_output_buttons, *self.scene_buttons):
            button.setIconSize(QSize(20, 20))
        for button in (
            self.previous_button,
            self.next_button,
            self.package_controls_button,
            *self.quick_output_buttons,
            self.connection_button,
            *self.scene_buttons,
        ):
            button.setDisplayWidth(166)

        self._side_navigation = QVBoxLayout()
        self._side_output = QVBoxLayout()
        self._side_obs = QVBoxLayout()  # legacy compatibility; intentionally empty
        self._side_function_group_separators: list[QFrame] = []
        self._side_function_group_headings: list[QLabel] = []
        self._add_section_label(
            self.expanded_layout,
            self.translator.tr("controls.navigation", "Navigation"),
        )
        self.expanded_layout.addLayout(self._side_navigation)
        self._add_separator(self.expanded_layout)
        self._add_section_label(
            self.expanded_layout,
            self.translator.tr("controls.function_buttons", "Function Buttons"),
        )
        self.expanded_layout.addLayout(self._side_output)

        # Connection management lives in the main header beside Output URL.
        # Keep these state widgets for the collapsed rail, but do not make
        # Disconnect resemble a function button.
        self.connection_dot = StatusDot()
        self.connection_status_label = QLabel(
            self.translator.tr("obs.disconnected", "Disconnected")
        )
        self.connection_status_label.setWordWrap(True)
        self._add_separator(self.expanded_layout)
        stream_row = QHBoxLayout()
        self.stream_dot = StatusDot()
        self.stream_status_label = QLabel(
            self.translator.tr("obs.stream_offline", "Stream: Offline")
        )
        stream_row.addWidget(self.stream_dot)
        stream_row.addWidget(self.stream_status_label, 1)
        self.expanded_layout.addLayout(stream_row)

        self.expanded_layout.addStretch(1)

        self.collapsed_page = QWidget()
        self.collapsed_page.setFixedWidth(46)
        collapsed_layout = QVBoxLayout(self.collapsed_page)
        collapsed_layout.setContentsMargins(5, 6, 5, 6)
        collapsed_layout.setSpacing(5)
        self.expand_button = self._icon_button(
            "expand", self.translator.tr("controls.expand", "Expand controls")
        )
        self.expand_button.clicked.connect(lambda: self.setCollapsed(False))
        collapsed_layout.addWidget(self.expand_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._collapsed_separator(collapsed_layout)
        self.previous_icon_button = self._icon_button(
            "previous", self.translator.tr("main.previous_short_tooltip", "Previous")
        )
        self.next_icon_button = self._icon_button(
            "next", self.translator.tr("main.next_short_tooltip", "Next")
        )
        self.previous_icon_button.clicked.connect(self.previous_button.click)
        self.next_icon_button.clicked.connect(self.next_button.click)
        collapsed_layout.addWidget(self.previous_icon_button)
        collapsed_layout.addWidget(self.next_icon_button)
        self.package_controls_icon_button = self._icon_button(
            "remote", self.translator.tr("controls.title", "Controls"))
        self.package_controls_icon_button.clicked.connect(self.package_controls_button.click)
        collapsed_layout.addWidget(self.package_controls_icon_button)
        self._collapsed_separator(collapsed_layout)
        self.quick_output_icon_buttons = [
            self._icon_button(
                "scene",
                self.translator.tr(
                    "controls.function_button_number",
                    "Function Button {number}",
                    number=index,
                ),
                checkable=True,
            )
            for index in range(1, MAX_QUICK_OUTPUT_SLOTS + 1)
        ]
        self.transparent_icon_button = self.quick_output_icon_buttons[0]
        self.idle_icon_button = self.quick_output_icon_buttons[1]
        self.quick_output_3_icon_button = self.quick_output_icon_buttons[2]
        self.quick_output_4_icon_button = self.quick_output_icon_buttons[3]
        for source, proxy in zip(
            self.quick_output_buttons, self.quick_output_icon_buttons
        ):
            proxy.clicked.connect(source.click)
        # Build the icon-only Function Button rail dynamically so its visual
        # grouping matches the expanded Side rail. Group names use only their
        # first character here; the full name remains available as a tooltip.
        self._collapsed_function_layout = QVBoxLayout()
        self._collapsed_function_layout.setContentsMargins(0, 0, 0, 0)
        self._collapsed_function_layout.setSpacing(5)
        self._collapsed_function_group_separators: list[QFrame] = []
        self._collapsed_function_group_markers: list[QLabel] = []
        collapsed_layout.addLayout(self._collapsed_function_layout)
        self._collapsed_separator(collapsed_layout)
        self.connection_icon_button = self._icon_button(
            "connect", self.translator.tr("obs.connect", "Connect to OBS")
        )
        # Status-only in the collapsed rail. Connection actions remain in the
        # header so an operator cannot accidentally disconnect while choosing
        # a function button.
        self.connection_icon_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.connection_icon_button.setCursor(Qt.CursorShape.ArrowCursor)
        self.connection_icon_button.setStyleSheet(
            "QToolButton { border: 1px solid transparent; border-radius: 17px; "
            "background: transparent; }"
        )
        collapsed_layout.addWidget(self.connection_icon_button)
        # Hidden compatibility proxies for the retired visible Scene Button rail.
        self.scene_icon_buttons: list[QToolButton] = []
        for index, button in enumerate(self.scene_buttons, start=1):
            icon_button = self._icon_button(
                "scene", self.translator.tr(f"obs.scene_{index}", f"Scene {index}")
            )
            icon_button.clicked.connect(button.click)
            icon_button.hide()
            self.scene_icon_buttons.append(icon_button)
        collapsed_layout.addStretch(1)
        self._collapsed_separator(collapsed_layout)
        self.stream_icon = self._icon_button(
            "stream", self.translator.tr("obs.stream_offline", "Stream: Offline")
        )
        self.stream_icon.setEnabled(False)
        collapsed_layout.addWidget(self.stream_icon)
        # Keep every collapsed proxy owned by the collapsed page even while the
        # stacked widget displays another page.
        for collapsed_button in (
            self.expand_button,
            self.previous_icon_button,
            self.next_icon_button,
            *self.quick_output_icon_buttons,
            self.connection_icon_button,
            *self.scene_icon_buttons,
            self.stream_icon,
        ):
            collapsed_button.setParent(self.collapsed_page)

        self.stack.addWidget(self.expanded_page)
        self.stack.addWidget(self.collapsed_page)

        for source, proxy in zip(
            self.quick_output_buttons, self.quick_output_icon_buttons
        ):
            source.toggled.connect(proxy.setChecked)
        self._move_text_buttons_to_side()
        for widget, key, default in (
            (self.collapse_button, "controls.collapse", "Collapse controls"),
            (self.expand_button, "controls.expand", "Expand controls"),
            (self.previous_button, "main.previous_queue_reminder", "Take previous queued item"),
            (self.previous_icon_button, "main.previous_queue_reminder", "Take previous queued item"),
            (self.package_controls_button, "controls.open_reminder", "Open operator controls"),
            (self.package_controls_icon_button, "controls.open_reminder", "Open operator controls"),
        ):
            set_control_reminder(widget, self.translator.tr(key, default))
        self.setConnectionState("disconnected", "Disconnected")
        self.setStreamState(False, "")
        self.setMode("side")

    @staticmethod
    def _add_section_label(layout: QVBoxLayout, text: str) -> None:
        label = QLabel(str(text).upper())
        label.setStyleSheet("font-size: 11px; font-weight: 700; color: palette(midlight);")
        layout.addWidget(label)

    @staticmethod
    def _add_separator(layout: QVBoxLayout) -> None:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(line)

    @staticmethod
    def _collapsed_separator(layout: QVBoxLayout) -> None:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(line)

    @staticmethod
    def _icon_button(kind: str, tooltip: str, checkable: bool = False) -> QToolButton:
        button = QToolButton()
        button.setIcon(_operator_icon(kind))
        button.setIconSize(QSize(24, 24))
        button.setFixedSize(34, 34)
        button.setCheckable(checkable)
        button.setToolTip(tooltip)
        button.setStyleSheet(
            "QToolButton { border: 1px solid transparent; border-radius: 17px; background: transparent; }"
            "QToolButton:hover { border-color: palette(mid); background: palette(alternate-base); }"
            "QToolButton:checked { border-color: palette(highlight); background: palette(alternate-base); }"
            "QToolButton:disabled { opacity: 0.45; }"
        )
        return button

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.spacerItem() is not None:
                continue

    def _function_slot_assigned(self, index: int) -> bool:
        if not 0 <= index < min(self._quick_output_slot_count, len(self._quick_output_slots)):
            return False
        return str(self._quick_output_slots[index].get("button_type", "not_assigned")).casefold() != "not_assigned"

    def _visible_function_indices(self) -> list[int]:
        return [
            index
            for index in range(min(self._quick_output_slot_count, len(self._quick_output_slots)))
            if self._function_slot_assigned(index)
        ]

    def _move_text_buttons_to_side(self) -> None:
        self._restore_side_button_heights()
        self._clear_layout(self._side_navigation)
        self._clear_layout(self._side_output)
        self._clear_layout(self._side_obs)
        for separator in getattr(self, "_side_function_group_separators", []):
            separator.deleteLater()
        for heading in getattr(self, "_side_function_group_headings", []):
            heading.deleteLater()
        self._side_function_group_separators = []
        self._side_function_group_headings = []
        self._side_navigation.addWidget(self.previous_button)
        self._side_navigation.addWidget(self.next_button)
        self._side_navigation.addWidget(self.package_controls_button)

        previous_group = None
        for index in self._visible_function_indices():
            slot = self._quick_output_slots[index]
            try:
                group = max(0, min(4, int(slot.get("group", 0))))
            except (TypeError, ValueError):
                group = 0
            if previous_group is not None and group != previous_group:
                # Give Side groups enough breathing room to read as separate
                # operator blocks while retaining the thin divider line.
                self._side_output.addSpacing(6)
                separator = QFrame(self.expanded_page)
                separator.setFrameShape(QFrame.Shape.HLine)
                separator.setFrameShadow(QFrame.Shadow.Sunken)
                self._side_function_group_separators.append(separator)
                self._side_output.addWidget(separator)
                self._side_output.addSpacing(4)
            if previous_group != group and group > 0:
                custom_group_name = self._function_group_names[group - 1].strip()
                group_name = custom_group_name or self.translator.tr(
                    "settings.function_buttons.group_number",
                    "Group {number}",
                    number=group,
                )
                heading = QLabel(group_name, self.expanded_page)
                heading.setToolTip(group_name)
                heading.setStyleSheet(
                    "font-size: 10px; font-weight: 700; color: palette(text); padding: 1px 2px;"
                )
                heading.setMinimumHeight(16)
                heading.setMaximumWidth(166)
                heading.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                heading.setSizePolicy(
                    QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
                )
                self._side_function_group_headings.append(heading)
                self._side_output.addWidget(heading)
            button = self.quick_output_buttons[index]
            self._side_output.addWidget(button)
            button.setVisible(True)
            previous_group = group

        for index, button in enumerate(self.quick_output_buttons):
            if index not in self._visible_function_indices():
                button.hide()
            button.setDisplayWidth(166)
        for button in self.scene_buttons:
            button.hide()
        self._rebuild_collapsed_function_layout()
        self._refresh_quick_output_slot_visibility()

    def _rebuild_collapsed_function_layout(self) -> None:
        """Mirror Function Button groups in the icon-only Side rail."""
        self._clear_layout(self._collapsed_function_layout)
        for separator in getattr(self, "_collapsed_function_group_separators", []):
            separator.deleteLater()
        for marker in getattr(self, "_collapsed_function_group_markers", []):
            marker.deleteLater()
        self._collapsed_function_group_separators = []
        self._collapsed_function_group_markers = []

        previous_group = None
        for index in self._visible_function_indices():
            slot = self._quick_output_slots[index]
            try:
                group = max(0, min(4, int(slot.get("group", 0))))
            except (TypeError, ValueError):
                group = 0

            if previous_group is not None and group != previous_group:
                separator = QFrame(self.collapsed_page)
                separator.setFrameShape(QFrame.Shape.HLine)
                separator.setFrameShadow(QFrame.Shadow.Sunken)
                separator.setFixedWidth(30)
                self._collapsed_function_group_separators.append(separator)
                self._collapsed_function_layout.addWidget(
                    separator, 0, Qt.AlignmentFlag.AlignHCenter
                )

            if previous_group != group and group > 0:
                custom_group_name = self._function_group_names[group - 1].strip()
                marker_tip = custom_group_name or self.translator.tr(
                    "settings.function_buttons.group_number",
                    "Group {number}",
                    number=group,
                )
                # Compact cue: default Group N labels use the group number so
                # Group 1 / Group 2 do not both collapse to "G". Custom group
                # names keep the familiar first-letter cue (Worship -> W).
                marker_text = (
                    custom_group_name[:1].upper()[:1]
                    if custom_group_name
                    else str(group)
                )
                marker = QLabel(marker_text, self.collapsed_page)
                marker.setToolTip(marker_tip)
                marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
                marker.setFixedSize(34, 14)
                marker.setStyleSheet(
                    "font-size: 9px; font-weight: 700; color: palette(text);"
                )
                self._collapsed_function_group_markers.append(marker)
                self._collapsed_function_layout.addWidget(
                    marker, 0, Qt.AlignmentFlag.AlignHCenter
                )

            self._collapsed_function_layout.addWidget(
                self.quick_output_icon_buttons[index],
                0,
                Qt.AlignmentFlag.AlignHCenter,
            )
            previous_group = group

    def _restore_side_button_heights(self) -> None:
        for button in (
            self.previous_button,
            self.next_button,
            self.package_controls_button,
            *self.quick_output_buttons,
            *self.scene_buttons,
        ):
            button.setMinimumHeight(0)
            button.setMaximumHeight(16_777_215)
        self.next_button.setMinimumHeight(42)

    def _refresh_quick_output_slot_visibility(self) -> None:
        for index, (button, icon_button) in enumerate(
            zip(self.quick_output_buttons, self.quick_output_icon_buttons)
        ):
            visible = self._function_slot_assigned(index)
            # The two controls live on separate stacked Side pages, so keep the
            # assigned proxy visible on both pages and let the stack choose
            # whether expanded text or collapsed icons are currently shown.
            icon_button.setVisible(visible)
            button.setVisible(visible)

    def _refresh_scene_slot_visibility(self) -> None:
        # Scene Buttons have been folded into Function Buttons. Keep the legacy
        # compatibility proxies hidden.
        for button in (*self.scene_buttons, *self.scene_icon_buttons):
            button.hide()
        self._refresh_quick_output_slot_visibility()

    def setMode(self, mode: str) -> None:  # noqa: N802 - Qt naming
        # Bottom Operator Controls were retired in 0.15.1eh. Keep this method
        # as a compatibility entry point and normalize every request to Side.
        self._mode = "side"
        self.setMinimumHeight(0)
        self.setMaximumHeight(16_777_215)
        self.stack.setMinimumHeight(0)
        self.stack.setMaximumHeight(16_777_215)
        self._move_text_buttons_to_side()
        self.stack.setCurrentWidget(
            self.collapsed_page if self._collapsed else self.expanded_page
        )
        self._apply_side_width()
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def _apply_side_width(self) -> None:
        if self._mode != "side":
            return
        width = 46 if self._collapsed else 190
        self.setFixedWidth(width)
        self.stack.setFixedWidth(width)

    def mode(self) -> str:
        return self._mode

    def setCollapsed(self, collapsed: bool) -> None:  # noqa: N802 - Qt naming
        collapsed = bool(collapsed)
        changed = collapsed != self._collapsed
        self._collapsed = collapsed
        if self._mode == "side":
            self.stack.setCurrentWidget(
                self.collapsed_page if collapsed else self.expanded_page
            )
            self._apply_side_width()
        if changed:
            self.collapsedChanged.emit(collapsed)

    def isCollapsed(self) -> bool:  # noqa: N802 - Qt naming
        return self._collapsed

    def configureQuickOutputSlots(  # noqa: N802
        self,
        slots: list[dict],
        slot_count: int | None = None,
        available_scenes: list[str] | None = None,
        group_names: list[str] | None = None,
        group_sizes: list[int] | None = None,
    ) -> None:
        source_slots = slots if isinstance(slots, list) else []
        normalized: list[dict[str, str]] = []
        for index in range(MAX_QUICK_OUTPUT_SLOTS):
            source = (
                source_slots[index]
                if index < len(source_slots) and isinstance(source_slots[index], dict)
                else {}
            )
            action = str(source.get("presentation_action", "keep")).strip().casefold()
            if action not in {"keep", "idle", "transparent"}:
                action = "keep"
            behavior = str(source.get("behavior", "show_only")).strip().casefold()
            if behavior not in {"show_only", "toggle_previous"}:
                behavior = "show_only"
            button_type = str(source.get("button_type", "not_assigned")).strip().casefold()
            if button_type not in {"not_assigned", "quick_action", "quick_recall", "obs_scene"}:
                button_type = "not_assigned"
            try:
                group = max(0, min(4, int(source.get("group", 0))))
            except (TypeError, ValueError):
                group = 0
            normalized.append(
                {
                    "label": str(source.get("label", "")).strip(),
                    "button_type": button_type,
                    "recall_target": str(source.get("recall_target", "opening_passage")).strip().casefold(),
                    "recall_media_id": str(source.get("recall_media_id", "")).strip(),
                    "recall_exit": str(source.get("recall_exit", "return_marked")).strip().casefold(),
                    "recall_available": bool(source.get("recall_available", False)),
                    "recall_exit_available": bool(source.get("recall_exit_available", False)),
                    "recall_label": str(source.get("recall_label", "")).strip(),
                    "presentation_action": action,
                    "obs_scene": str(source.get("obs_scene", "")).strip(),
                    "behavior": behavior,
                    "icon": normalize_quick_output_icon(source.get("icon")),
                    "icon_color": normalize_quick_output_icon_color(
                        source.get("icon_color", function_button_default_icon_color(index))
                    ),
                    "group": group,
                    "transition": str(source.get("transition", "Cut")).strip() or "Cut",
                    "duration": int(source.get("duration", 300) or 300),
                }
            )
        if group_sizes is not None:
            self._function_group_sizes = normalize_function_button_group_sizes(group_sizes)
            normalized_groups = function_button_groups_from_sizes(
                self._function_group_sizes
            )
        else:
            normalized_groups = normalize_function_button_groups(normalized)
        for slot, group in zip(normalized, normalized_groups):
            slot["group"] = group
        self._quick_output_slots = normalized
        if slot_count is not None:
            try:
                requested_count = int(slot_count)
            except (TypeError, ValueError):
                requested_count = DEFAULT_QUICK_OUTPUT_SLOT_COUNT
            self._quick_output_slot_count = max(
                MIN_QUICK_OUTPUT_SLOTS,
                min(MAX_QUICK_OUTPUT_SLOTS, requested_count),
            )
        if available_scenes is not None:
            self._available_scenes = {
                str(scene).strip()
                for scene in available_scenes
                if str(scene).strip()
            }
        if group_names is not None:
            names = list(group_names) if isinstance(group_names, list) else []
            self._function_group_names = [
                str(names[index]).strip() if index < len(names) else ""
                for index in range(4)
            ]
        if self._active_quick_output_slot >= self._quick_output_slot_count:
            self._active_quick_output_slot = -1
        self._move_text_buttons_to_side()
        self._refresh_quick_output_slot_visibility()
        self._refresh_quick_output_buttons()

    def quickOutputSlot(self, index: int) -> dict:  # noqa: N802
        slot = int(index)
        if 0 <= slot < min(
            self._quick_output_slot_count, len(self._quick_output_slots)
        ):
            return dict(self._quick_output_slots[slot])
        return {}

    def setQuickOutputActive(self, index: int | None) -> None:  # noqa: N802
        try:
            active = int(index) if index is not None else -1
        except (TypeError, ValueError):
            active = -1
        if not 0 <= active < self._quick_output_slot_count:
            active = -1
        self._active_quick_output_slot = active
        self._refresh_quick_output_buttons()

    def setQuickOutputPresentationState(  # noqa: N802
        self, idle: bool, transparent: bool
    ) -> None:
        self._quick_output_idle_live = bool(idle)
        self._quick_output_transparent_live = bool(transparent)
        self._refresh_quick_output_buttons()

    def _quick_output_slot_is_live(self, slot: dict, scene_available: bool) -> bool:
        """Return True when every output this slot can currently control is live."""
        action = str(slot.get("presentation_action", "keep")).casefold()
        scene = str(slot.get("obs_scene", "")).strip()
        controls_anything = False
        matches = True

        if action == "idle":
            controls_anything = True
            matches = matches and self._quick_output_idle_live
        elif action == "transparent":
            controls_anything = True
            matches = matches and self._quick_output_transparent_live

        # Match the OBS half only when the slot can actually control it now.
        # A combined Presentation + OBS Quick Action remains visibly active for
        # its Presentation state while OBS is disconnected/unavailable.
        if scene and self._connected and scene_available:
            controls_anything = True
            matches = matches and scene == self._current_scene

        return controls_anything and matches

    def _quick_output_default_label(self, index: int, slot: dict) -> str:
        action = str(slot.get("presentation_action", "keep"))
        if action == "transparent":
            return self.translator.tr("main.transparent_blank", "Transparent Blank")
        if action == "idle":
            return self.translator.tr("main.show_idle", "Show Idle")
        scene = str(slot.get("obs_scene", "")).strip()
        return scene or self.translator.tr(
            "controls.function_button_number",
            "Function Button {number}",
            number=index + 1,
        )

    def setFunctionShortcuts(self, shortcuts: list[str]) -> None:  # noqa: N802 - Qt naming
        """Use live Main Window bindings, not default F-key guesses."""
        self._function_shortcuts = list(shortcuts[:MAX_QUICK_OUTPUT_SLOTS])
        self._function_shortcuts.extend(
            [""] * (MAX_QUICK_OUTPUT_SLOTS - len(self._function_shortcuts))
        )
        self._refresh_quick_output_buttons()

    def _refresh_quick_output_buttons(self) -> None:
        for index, (button, icon_button, slot) in enumerate(
            zip(
                self.quick_output_buttons,
                self.quick_output_icon_buttons,
                self._quick_output_slots,
            )
        ):
            button_type = str(slot.get("button_type", "not_assigned")).casefold()
            label = str(slot.get("label", "")).strip() or self._quick_output_default_label(
                index, slot
            )
            if not str(slot.get("label", "")).strip() and button_type == "quick_recall":
                label = str(slot.get("recall_label", "")).strip() or self.translator.tr(
                    "controls.quick_recall", "Quick Recall"
                )
            action = str(slot.get("presentation_action", "keep"))
            scene = str(slot.get("obs_scene", "")).strip()
            behavior = str(slot.get("behavior", "show_only"))
            is_recall = button_type == "quick_recall"
            is_obs_scene = button_type == "obs_scene"
            assigned = button_type != "not_assigned"
            toggle = is_recall or (button_type == "quick_action" and behavior == "toggle_previous")
            scene_available = bool(scene) and scene in self._available_scenes
            presentation_changes = action in {"idle", "transparent"}
            if is_recall:
                enabled = slot["recall_available"] or (
                    slot["recall_exit_available"] and index == self._active_quick_output_slot
                )
            elif is_obs_scene:
                enabled = self._connected and scene_available
            elif button_type == "quick_action":
                enabled = presentation_changes or (self._connected and scene_available)
            else:
                enabled = False

            color = str(slot.get("icon_color", DEFAULT_QUICK_OUTPUT_ICON_COLOR))
            display_color = color if enabled else "#747B82"
            icon_kind = normalize_quick_output_icon(slot.get("icon"))
            icon = _operator_icon(icon_kind, display_color)
            action_label = {
                "transparent": self.translator.tr(
                    "main.transparent_blank", "Transparent Blank"
                ),
                "idle": self.translator.tr("main.show_idle", "Show Idle"),
                "keep": self.translator.tr(
                    "controls.keep_current_presentation",
                    "Keep current Presentation",
                ),
            }.get(action, action)
            scene_label = scene or self.translator.tr(
                "settings.obs.no_scene_change", "No scene change"
            )
            behavior_label = (
                self.translator.tr(
                    "controls.toggle_previous", "Toggle with previous"
                )
                if toggle
                else self.translator.tr("controls.show_only", "Show only")
            )
            if is_recall:
                recall_label = str(slot.get("recall_label", "")).strip() or self.translator.tr(
                    "controls.quick_recall_target", "Quick Recall target"
                )
                exit_label = (
                    self.translator.tr("controls.take_next_item", "Take Next Item")
                    if str(slot.get("recall_exit", "return_marked")) == "take_next"
                    else self.translator.tr("controls.return_marked", "Return to Queue")
                )
                tooltip = self.translator.tr(
                    "controls.quick_recall_tooltip",
                    "{label}\nQuick Recall: {target}\nOn Exit: {exit}",
                    label=label, target=recall_label, exit=exit_label,
                )
            elif is_obs_scene:
                press_again = str(slot.get("press_again", "none")).casefold()
                if press_again == "queue":
                    press_again = "current"
                elif press_again == "previous":
                    press_again = "none"
                press_again_label = {
                    "current": self.translator.tr(
                        "settings.function_buttons.press_again_current", "Return to Queue"
                    ),
                    "next": self.translator.tr(
                        "settings.function_buttons.press_again_next", "Take Next Item"
                    ),
                }.get(
                    press_again,
                    self.translator.tr(
                        "settings.function_buttons.press_again_none", "None"
                    ),
                )
                tooltip = self.translator.tr(
                    "controls.obs_scene_tooltip",
                    "{label}\nOBS Scene: {scene}\n{press_again}: {behavior}",
                    label=label, scene=scene_label,
                    press_again=self.translator.tr(
                        "settings.function_buttons.press_again", "Press Again"
                    ),
                    behavior=press_again_label,
                )
            elif button_type == "quick_action":
                tooltip = self.translator.tr(
                    "controls.quick_action_tooltip",
                    "{label}\nPresentation: {action}\nOBS: {scene}\n{behavior}",
                    label=label, action=action_label, scene=scene_label,
                    behavior=behavior_label,
                )
            else:
                tooltip = self.translator.tr(
                    "controls.function_button_not_assigned", "Function Button not assigned"
                )
            if assigned and not is_recall and scene and not scene_available:
                tooltip += "\n" + self.translator.tr(
                    "obs.scene_not_available",
                    "Mapped OBS scene is not currently available.",
                )

            missing_reason = ""
            if is_recall and not enabled:
                missing_reason = self.translator.tr(
                    "controls.function_button_missing_target", "Missing target"
                )
            elif button_type in {"quick_action", "obs_scene"}:
                if not scene and (is_obs_scene or not presentation_changes):
                    missing_reason = self.translator.tr(
                        "controls.function_button_missing_action", "No action assigned"
                    )
                elif scene and self._connected and not scene_available:
                    missing_reason = self.translator.tr(
                        "controls.function_button_missing_target", "Missing target"
                    )
            if missing_reason:
                # A temporary display state: leave the configured icon/color and
                # assignment intact. Keep the warning amber on disabled buttons.
                icon = _operator_icon("status_missing", "#E3B64B")
                warning_pixmap = icon.pixmap(ICON_SIZE, ICON_SIZE)
                for state in (QIcon.State.Off, QIcon.State.On):
                    icon.addPixmap(warning_pixmap, QIcon.Mode.Disabled, state)
                tooltip = self.translator.tr(
                    "controls.function_button_warning",
                    "{label}\n{reason}\nPlease check Function Button {number}.",
                    label=label, reason=missing_reason, number=index + 1,
                )

            button.setFullText(label)
            button.setIcon(icon)
            button.setIconSize(QSize(20, 20))
            button.setToolTip(tooltip)
            button.setCheckable(toggle)
            button.setEnabled(enabled)
            button.blockSignals(True)
            button.setChecked(toggle and index == self._active_quick_output_slot)
            button.blockSignals(False)
            icon_button.setIcon(icon)
            icon_button.setToolTip(tooltip)
            icon_button.setCheckable(toggle)
            icon_button.setEnabled(enabled)
            icon_button.blockSignals(True)
            icon_button.setChecked(toggle and index == self._active_quick_output_slot)
            icon_button.blockSignals(False)

            if is_obs_scene:
                live = enabled and scene == self._current_scene
            else:
                live = enabled and (
                    index == self._active_quick_output_slot
                    if toggle
                    else self._quick_output_slot_is_live(slot, scene_available)
                )
            if is_obs_scene and live:
                tooltip += "\n" + self.translator.tr(
                    "controls.obs_scene_active", "Active OBS scene"
                )
                button.setToolTip(tooltip)
                icon_button.setToolTip(tooltip)
            reminder = self.translator.tr(
                "controls.function_button_number",
                "Function Button {number}", number=index + 1,
            )
            shortcut = self._function_shortcuts[index]
            if shortcut:
                reminder = f"{reminder} ({shortcut})"
            set_control_reminder(button, reminder, hover_text=tooltip)
            set_control_reminder(icon_button, reminder, hover_text=tooltip)
            active_border = normalize_quick_output_icon_color(color)
            button.setStyleSheet(
                f"QPushButton {{ border: 2px solid {active_border}; }}"
                if live
                else ""
            )
            icon_button.setStyleSheet(
                (
                    f"QToolButton {{ border: 2px solid {active_border}; "
                    "border-radius: 17px; background: transparent; }"
                    "QToolButton:hover { background: palette(alternate-base); }"
                )
                if live
                else (
                    "QToolButton { border: 1px solid transparent; border-radius: 17px; background: transparent; }"
                    "QToolButton:hover { border-color: palette(mid); background: palette(alternate-base); }"
                )
            )

    def setConnectionState(self, state: str, message: str = "") -> None:  # noqa: N802
        state = str(state or "disconnected")
        self._connection_state = state
        self._connected = state == "connected"
        if state == "connected":
            color = "#62d45f"
            label = self.translator.tr("obs.connected", "Connected")
            action = self.translator.tr("obs.disconnect", "Disconnect")
        elif state == "connecting":
            color = "#e3b64b"
            label = self.translator.tr("obs.connecting", "Connecting…")
            action = self.translator.tr("obs.connecting", "Connecting…")
        elif state == "disabled":
            color = "#747b82"
            label = self.translator.tr("obs.disabled", "Disabled")
            action = self.translator.tr("obs.connect", "Connect")
        elif state == "error":
            color = "#e15759"
            label = self.translator.tr("obs.connection_error", "Connection Error")
            action = self.translator.tr("obs.connect", "Connect")
        else:
            color = "#747b82"
            label = self.translator.tr("obs.disconnected", "Disconnected")
            action = self.translator.tr("obs.connect", "Connect")
        message = localized_obs_status_message(self.translator, message)
        self.connection_dot.setColor(color)
        self.connection_status_label.setText(label)
        self.connection_status_label.setToolTip(str(message or label))
        self.connection_button.setFullText(action)
        self.connection_button.setEnabled(state not in {"connecting", "disabled"})
        self.connection_icon_button.setEnabled(state not in {"connecting", "disabled"})
        self.connection_icon_button.setIcon(_operator_icon("connect", color))
        self.connection_icon_button.setToolTip(str(message or label))
        self._refresh_scene_buttons()
        self._refresh_quick_output_buttons()

    def setStreamState(self, active: bool, state: str = "") -> None:  # noqa: N802
        active = bool(active)
        self._stream_active = active
        state = localized_obs_status_message(self.translator, state)
        color = "#62d45f" if active else "#e15759"
        label = self.translator.tr(
            "obs.stream_live" if active else "obs.stream_offline",
            "Stream: Live" if active else "Stream: Offline",
        )
        self.stream_dot.setColor(color)
        self.stream_status_label.setText(label)
        self.stream_status_label.setToolTip(str(state or label))
        self.stream_icon.setIcon(_operator_icon("stream", color))
        self.stream_icon.setToolTip(str(state or label))

    def configureSceneSlots(  # noqa: N802
        self,
        slots: list[dict],
        available_scenes: list[str] | None = None,
        slot_count: int | None = None,
    ) -> None:
        normalized: list[dict[str, str]] = []
        for index in range(MAX_OBS_SCENE_SLOTS):
            source = (
                slots[index]
                if index < len(slots) and isinstance(slots[index], dict)
                else {}
            )
            normalized.append(
                {
                    "scene": str(source.get("scene", "")).strip(),
                    "label": str(source.get("label", "")).strip(),
                    "icon": normalize_obs_scene_icon(source.get("icon")),
                    "icon_color": normalize_obs_scene_icon_color(
                        source.get("icon_color")
                    ),
                }
            )
        self._scene_slots = normalized
        if slot_count is not None:
            try:
                requested_count = int(slot_count)
            except (TypeError, ValueError):
                requested_count = DEFAULT_OBS_SCENE_SLOT_COUNT
            self._scene_slot_count = max(
                MIN_OBS_SCENE_SLOTS,
                min(MAX_OBS_SCENE_SLOTS, requested_count),
            )
        if available_scenes is not None:
            self._available_scenes = {
                str(scene).strip()
                for scene in available_scenes
                if str(scene).strip()
            }
        self._refresh_scene_slot_visibility()
        self._refresh_scene_buttons()
        self._refresh_quick_output_buttons()

    def sceneNameForSlot(self, index: int) -> str:  # noqa: N802
        slot = int(index)
        if 0 <= slot < min(self._scene_slot_count, len(self._scene_slots)):
            return self._scene_slots[slot]["scene"]
        return ""

    def setCurrentScene(self, scene_name: str) -> None:  # noqa: N802
        self._current_scene = str(scene_name or "")
        self._refresh_scene_buttons()
        self._refresh_quick_output_buttons()

    def _refresh_scene_buttons(self) -> None:
        for index, (button, icon_button, slot) in enumerate(
            zip(
                self.scene_buttons,
                self.scene_icon_buttons,
                self._scene_slots,
            ),
            start=1,
        ):
            scene = slot["scene"]
            full_label = slot["label"] or scene or self.translator.tr(
                f"obs.scene_{index}", f"Scene {index}"
            )
            tooltip = (
                self.translator.tr(
                    "obs.switch_scene_tooltip",
                    "Switch OBS to: {scene}",
                    scene=scene,
                )
                if scene
                else self.translator.tr(
                    "obs.scene_not_configured", "No OBS scene configured for this slot."
                )
            )
            button.setToolTip(tooltip)
            icon_button.setToolTip(f"{full_label}\n{tooltip}")
            mapped = bool(scene) and scene in self._available_scenes
            enabled = self._connected and mapped and index <= self._scene_slot_count
            display_color = slot["icon_color"] if enabled else "#747B82"
            scene_icon = _operator_icon(slot["icon"], display_color)
            button.setIcon(scene_icon)
            button.setFullText(full_label)
            icon_button.setIcon(scene_icon)
            button.setEnabled(enabled)
            icon_button.setEnabled(enabled)
            active = enabled and scene == self._current_scene
            active_style = "border: 2px solid #62d45f;" if active else ""
            button.setStyleSheet(active_style)
            icon_button.setStyleSheet(
                "QToolButton { border: 2px solid #62d45f; border-radius: 17px; background: transparent; }"
                "QToolButton:hover { background: palette(alternate-base); }"
                if active
                else (
                    "QToolButton { border: 1px solid transparent; border-radius: 17px; background: transparent; }"
                    "QToolButton:hover { border-color: palette(mid); background: palette(alternate-base); }"
                )
            )
        self._refresh_scene_slot_visibility()
