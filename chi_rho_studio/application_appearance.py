"""Workspace-local widget appearance, independent of scene/output Themes."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

from .tooltip_style import configure_tooltips
from .appearance_timing import AppearanceTiming


class _ReadableWidgetStyle(QProxyStyle):
    """Palette-based indicators shared by widgets and item-view delegates."""

    def __init__(self, base_style="Fusion") -> None:
        super().__init__(base_style)

    def drawPrimitive(self, element, option, painter, widget=None):
        indicators = {QStyle.PrimitiveElement.PE_IndicatorCheckBox,
                      QStyle.PrimitiveElement.PE_IndicatorItemViewItemCheck,
                      QStyle.PrimitiveElement.PE_IndicatorRadioButton}
        if element not in indicators:
            return super().drawPrimitive(element, option, painter, widget)
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        group = QPalette.ColorGroup.Active if enabled else QPalette.ColorGroup.Disabled
        palette = option.palette
        ink = palette.color(group, QPalette.ColorRole.Text)
        background = palette.color(group, QPalette.ColorRole.Base)
        # Disabled controls keep an outline and state mark, with softer ink.
        rect = QRectF(option.rect).adjusted(1.5, 1.5, -1.5, -1.5)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(ink, 1.5))
        painter.setBrush(background)
        radio = element == QStyle.PrimitiveElement.PE_IndicatorRadioButton
        if radio:
            painter.drawEllipse(rect)
        else:
            painter.drawRoundedRect(rect, 2, 2)
        if option.state & QStyle.StateFlag.State_NoChange:
            painter.fillRect(rect.adjusted(3, 4, -3, -4), ink)
        elif option.state & QStyle.StateFlag.State_On:
            if radio:
                painter.setBrush(ink)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(rect.adjusted(3, 3, -3, -3))
            else:
                mark = QPainterPath()
                mark.moveTo(rect.left() + rect.width() * .18, rect.top() + rect.height() * .52)
                mark.lineTo(rect.left() + rect.width() * .42, rect.top() + rect.height() * .76)
                mark.lineTo(rect.left() + rect.width() * .84, rect.top() + rect.height() * .22)
                painter.setPen(QPen(ink, 2, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(mark)
        painter.restore()

    def standardIcon(self, standard_icon, option=None, widget=None):
        symbols = {
            QStyle.StandardPixmap.SP_ArrowBack: "back",
            QStyle.StandardPixmap.SP_ArrowForward: "forward",
            QStyle.StandardPixmap.SP_FileDialogBack: "back",
            QStyle.StandardPixmap.SP_FileDialogToParent: "up",
            QStyle.StandardPixmap.SP_FileDialogNewFolder: "folder",
            QStyle.StandardPixmap.SP_FileDialogListView: "list",
            QStyle.StandardPixmap.SP_FileDialogDetailedView: "details",
        }
        symbol = symbols.get(standard_icon)
        if symbol is None:
            return super().standardIcon(standard_icon, option, widget)
        palette = widget.palette() if widget is not None else QApplication.palette()
        icon = QIcon()
        for mode, group in ((QIcon.Mode.Normal, QPalette.ColorGroup.Active),
                            (QIcon.Mode.Disabled, QPalette.ColorGroup.Disabled)):
            for size in (16, 24, 32, 48, 64):
                pixmap = QPixmap(size, size)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.scale(size / 24, size / 24)
                painter.setPen(QPen(palette.color(group, QPalette.ColorRole.ButtonText),
                                    1.8, Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                if symbol in {"back", "forward"}:
                    tip, tail = (6, 17) if symbol == "back" else (18, 7)
                    painter.drawLine(tip, 12, tail, 12)
                    offset = 5 if symbol == "back" else -5
                    painter.drawLine(tip, 12, tip + offset, 7)
                    painter.drawLine(tip, 12, tip + offset, 17)
                elif symbol == "up":
                    painter.drawLine(12, 18, 12, 6)
                    painter.drawLine(12, 6, 7, 11)
                    painter.drawLine(12, 6, 17, 11)
                elif symbol == "folder":
                    for x1, y1, x2, y2 in ((3, 19, 21, 19), (3, 19, 3, 6),
                                         (3, 6, 9, 6), (9, 6, 12, 9),
                                         (12, 9, 21, 9), (21, 9, 21, 19),
                                         (14, 14, 19, 14), (17, 11, 17, 17)):
                        painter.drawLine(x1, y1, x2, y2)
                else:
                    for y in (6, 12, 18):
                        painter.drawRect(3, y - 1, 2, 2)
                        painter.drawLine(9, y, 20 if symbol == "list" else 14, y)
                        if symbol == "details":
                            painter.drawLine(18, y, 21, y)
                painter.end()
                icon.addPixmap(pixmap, mode)
        return icon


def normalize_application_appearance(value: object) -> str:
    return value if isinstance(value, str) and value in {"light", "dark"} else "dark"


def load_application_appearance(workspace_root: Path) -> str:
    try:
        data = json.loads((Path(workspace_root) / "application_appearance.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "dark"
    value = data.get("mode") if isinstance(data, dict) else None
    if value == "system":
        # Persist the legacy selection when the workspace is writable. Even a
        # read-only workspace must render in Dark without blocking startup.
        try:
            save_application_appearance(workspace_root, "dark")
        except OSError:
            pass
    return normalize_application_appearance(value)


def save_application_appearance(workspace_root: Path, mode: str) -> str:
    with AppearanceTiming("save", normalize_application_appearance(mode)):
        mode = normalize_application_appearance(mode)
        target = Path(workspace_root) / "application_appearance.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps({"mode": mode}, indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)
        return mode


def apply_application_appearance(app: QApplication, mode: str) -> None:
    with AppearanceTiming("apply", normalize_application_appearance(mode), queued=True) as timing:
        mode = normalize_application_appearance(mode)
        if app.property("crsApplicationAppearance") == mode:
            return
        # CRS has a global combo-popup stylesheet. Remove its palette caches before
        # changing the underlying style/palette, then rebuild it with the new colors.
        stylesheet = app.styleSheet()
        app.setStyleSheet("")
        timing.mark("clear_stylesheet")
        app.setStyle(_ReadableWidgetStyle())
        timing.mark("replace_style")
        palette = app.style().standardPalette()
        dark = mode == "dark"
        colors = {
            "Window": "#292C30" if dark else "#F2F3F5",
            "WindowText": "#F0F0F0" if dark else "#202124",
            "Base": "#1D1F22" if dark else "#FFFFFF",
            "AlternateBase": "#32353A" if dark else "#E8EBEF",
            "Text": "#F0F0F0" if dark else "#202124",
            "Button": "#35383D" if dark else "#E6E9ED",
            "ButtonText": "#F0F0F0" if dark else "#202124",
            "ToolTipBase": "#35383D" if dark else "#FFFFDC",
            "ToolTipText": "#F0F0F0" if dark else "#202124",
            "Highlight": "#287BB5" if dark else "#1769AA",
            "HighlightedText": "#FFFFFF",
            "Link": "#70BFFF" if dark else "#005CAB",
            "LinkVisited": "#C19AFF" if dark else "#7040A0",
            "Light": "#50545B" if dark else "#FFFFFF",
            "Midlight": "#B4B8BF" if dark else "#646970",
            "Mid": "#646970" if dark else "#A3A8AF",
            "Dark": "#17191C" if dark else "#7B8189",
            "Shadow": "#000000" if dark else "#555B63",
            "PlaceholderText": "#A6ABB3" if dark else "#6A7078",
        }
        for role, color in colors.items():
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
        for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
            palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#858A92" if dark else "#797F87"))
        timing.mark("build_palette")
        app.setPalette(palette)
        timing.mark("apply_palette")
        app.setProperty("crsApplicationAppearance", mode)
        configure_tooltips(app, mode, timing=timing, stylesheet=stylesheet)
