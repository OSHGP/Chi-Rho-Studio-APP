"""Tooltips follow the operator interface Light/Dark appearance."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QLabel, QStyle, QToolTip


def _tooltip_style(mode):
    foreground = "#FFFFFF" if mode == "dark" else "#000000"
    background = "#363636" if mode == "dark" else "#D0D0D0"
    border = "#7F7F7F" if mode == "dark" else "#262626"
    return f"""QToolTip {{
    background-color: {background};
    color: {foreground};
    border: 1px solid {border};
    padding: 6px 8px;
    opacity: 255;
}}"""


def _refresh_tooltip_palette(widget):
    palette = QToolTip.palette()
    roles = (QPalette.ColorRole.ToolTipBase, QPalette.ColorRole.ToolTipText)
    if any(widget.palette().color(role) != palette.color(role) for role in roles):
        # Explicitly resolve these two roles on the reused label. An entirely
        # unresolved palette can leave its previous stylesheet colors cached.
        for role in roles:
            palette.setColor(role, palette.color(role))
        widget.setPalette(palette)


class _TooltipLayout(QObject):
    def eventFilter(self, widget, event):
        if (event.type() in (QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.PaletteChange)
                and isinstance(widget, QLabel)
                and widget.isWindow() and widget.windowType() == Qt.WindowType.ToolTip):
            _refresh_tooltip_palette(widget)
            if event.type() == QEvent.Type.PaletteChange:
                return False
            screen = widget.screen()
            width = min(520, max(1, screen.availableGeometry().width() - 24)) if screen else 520
            # Qt reuses its tooltip label and resets wrapping for plain text.
            # Resize catches that reuse as well as the first Show event.
            changed = widget.maximumWidth() != width or not widget.wordWrap()
            widget.setMaximumWidth(width)
            widget.setWordWrap(True)
            if changed or event.type() == QEvent.Type.Show:
                widget.adjustSize()
        return False


def configure_tooltips(app, mode=None, *, timing=None, stylesheet=None):
    # Appearance switching supplies the stylesheet captured before clearing its
    # palette caches. Merge tooltip rules before restoring it, avoiding a second
    # application-wide stylesheet update. Other callers use the current sheet.
    mode = mode or app.property("crsApplicationAppearance") or "dark"
    mode = mode if mode in {"light", "dark"} else "dark"
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#363636" if mode == "dark" else "#D0D0D0"))
    palette.setColor(QPalette.ColorRole.ToolTipText,
                     QColor("#FFFFFF" if mode == "dark" else "#000000"))
    if timing is not None:
        timing.mark("tooltip_build_palette")
    QToolTip.setPalette(palette)
    if timing is not None:
        timing.mark("tooltip_apply_palette")
    existing = (app.styleSheet() if stylesheet is None else stylesheet).strip()
    previous = getattr(app, "_crs_tooltip_stylesheet", "")
    if previous:
        existing = existing.replace(previous, "").strip()
    style = _tooltip_style(mode)
    app._crs_tooltip_stylesheet = style
    stylesheet = f"{existing}\n{style}".strip()
    if timing is not None:
        timing.mark("tooltip_build_stylesheet")
    app.setStyleSheet(stylesheet)
    if timing is not None:
        timing.mark("tooltip_apply_stylesheet")
    # Qt can retain the tooltip label across controls and appearance changes.
    # Refresh that existing window too, after switching modes.
    for widget in app.topLevelWidgets():
        if isinstance(widget, QLabel) and widget.windowType() == Qt.WindowType.ToolTip:
            _refresh_tooltip_palette(widget)
            opacity = widget.style().styleHint(QStyle.StyleHint.SH_ToolTipLabel_Opacity, None, widget)
            widget.setWindowOpacity(opacity / 255.0)
    if timing is not None:
        timing.mark("tooltip_refresh_windows")
    if not hasattr(app, "_crs_tooltip_layout"):
        app._crs_tooltip_layout = _TooltipLayout(app)
        app.installEventFilter(app._crs_tooltip_layout)
    if timing is not None:
        timing.mark("tooltip_install_filter")
