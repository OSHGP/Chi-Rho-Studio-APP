"""Palette-aware layout glyphs for the Service Queue."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap, QPolygonF

from .media_bake_indicator import QUEUE_INDICATOR_SIZE


def queue_row_decoration(layout, color, statuses, scale, *, live=False, rtl=False):
    """Paint the live arrow, Bible layout and status icons in reading order."""
    size = QUEUE_INDICATOR_SIZE
    stride = size + 4
    count = int(bool(live)) + int(bool(layout)) + len(statuses)
    width = count * stride - 4
    image = QPixmap(round(width * scale), round(size * scale))
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if rtl:
        painter.translate(width - size, 0)
        stride = -stride
    if live:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([QPointF(2, 1), QPointF(size - 1, size / 2), QPointF(2, size - 1)]))
        painter.translate(stride, 0)
    if layout:
        painter.setPen(QPen(color, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(1.5, 2.5, size - 3, size - 5), 1.5, 1.5)
        if layout == "stacked":
            painter.drawLine(2, size // 2, size - 2, size // 2)
        elif layout == "side_by_side":
            painter.drawLine(size // 2, 3, size // 2, size - 3)
        painter.translate(stride, 0)
    for status in statuses:
        status.paint(painter, 0, 0, size, size)
        painter.translate(stride, 0)
    painter.end()
    icon = QIcon(image)
    icon.addPixmap(image, QIcon.Mode.Selected)
    return icon, QSize(width, size)
