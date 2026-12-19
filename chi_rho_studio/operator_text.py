"""Width-bound, display-only text for the CRS operator's compact panes."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFontMetrics, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QApplication, QLabel, QListView, QSizePolicy, QStyle,
    QStyledItemDelegate, QToolTip,
)

from .text_safety import plain_text_tooltip


def configure_compact_list(widget):
    """Keep single-row lists inside their viewport as the pane is resized."""
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    widget.setTextElideMode(Qt.TextElideMode.ElideRight)
    widget.setResizeMode(QListView.ResizeMode.Adjust)
    widget.setWordWrap(False)


def elide_with_suffix(metrics, text, suffix, width):
    """Reserve the localized status suffix before eliding the main label."""
    width = max(0, width)
    if not suffix or not text.endswith(suffix):
        return metrics.elidedText(text, Qt.TextElideMode.ElideRight, width)
    if metrics.horizontalAdvance(text) <= width:
        return text
    suffix_width = metrics.horizontalAdvance(suffix)
    if suffix_width >= width:
        return metrics.elidedText(suffix.lstrip(" —"), Qt.TextElideMode.ElideRight, width)
    return metrics.elidedText(
        text[:-len(suffix)], Qt.TextElideMode.ElideRight, width - suffix_width,
    ) + suffix

def _popup_lines(font, paragraph, width):
    """Use Qt's word-boundary-or-anywhere wrapping, including unbroken names."""
    if not paragraph:
        return [""]
    layout = QTextLayout(paragraph, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    # QTextLine offsets are UTF-16 code units, not Python character indices.
    encoded = paragraph.encode("utf-16-le")
    lines = []
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1, width))
        start = line.textStart() * 2
        end = start + line.textLength() * 2
        lines.append(encoded[start:end].decode("utf-16-le"))
    layout.endLayout()
    return lines


def wrap_popup_warning(font, text, width):
    """Wrap the complete warning without a line limit or ellipsis."""
    paragraphs = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(
        line.rstrip() for paragraph in paragraphs
        for line in _popup_lines(font, paragraph, width)
    )


def wrap_popup_caption(font, text, width, *, suffix="", max_lines=3):
    """Bound the title to three lines while preserving the queue status."""
    suffix = suffix if suffix and text.endswith(suffix) else ""
    title = " ".join((text[:-len(suffix)] if suffix else text).split())
    lines = _popup_lines(font, title, width)
    metrics = QFontMetrics(font)
    max_lines = max(1, max_lines)
    # An unusually wide translated status may require its own wrapped lines.
    # Never sacrifice status text merely to stay within the title's line cap.
    if suffix and metrics.horizontalAdvance(suffix) > width:
        return "\n".join((
            wrap_popup_caption(font, title, width, max_lines=max_lines),
            wrap_popup_warning(font, suffix.strip(), width),
        )).strip("\n")
    if len(lines) <= max_lines:
        visible = [line.rstrip() for line in lines]
        if not suffix:
            return "\n".join(visible)
        if metrics.horizontalAdvance(visible[-1] + suffix) <= width:
            visible[-1] = (visible[-1] + suffix).strip()
            return "\n".join(visible)
        if len(visible) < max_lines:
            return "\n".join(visible + [suffix.strip()])
    # Use the complete remainder, not simply the already-wrapped last line,
    # so Qt adds an ellipsis whenever text is actually omitted.
    visible = [line.rstrip() for line in lines[:max_lines - 1]]
    remainder = "".join(lines[max_lines - 1:]).rstrip()
    visible.append(elide_with_suffix(metrics, remainder + suffix, suffix, width))
    return "\n".join(visible)


def elide_item_option(option, *, suffix="", reserve=0):
    """Measure the native text rectangle, excluding actual row decorations."""
    style = option.widget.style() if option.widget else QApplication.style()
    rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, option, option.widget)
    # Native item-view styles inset the text within the text rectangle.
    margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, option, option.widget) + 1
    option.text = elide_with_suffix(
        option.fontMetrics, option.text, suffix, rect.width() - 2 * margin - reserve,
    )


class CompactListDelegate(QStyledItemDelegate):
    """Bound item geometry as well as the painted text, preserving model data."""

    def __init__(self, parent, *, full_tooltip=False):
        super().__init__(parent)
        self.full_tooltip = full_tooltip

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        view = self.parent()
        if isinstance(view, QListView):
            hint.setWidth(max(1, view.viewport().width() - 2 * view.spacing()))
        return hint

    def helpEvent(self, event, view, option, index):
        if self.full_tooltip and index.isValid() and event.type() == QEvent.Type.ToolTip:
            # The existing tooltip role contains warnings, not the elided name.
            title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            warning = str(index.data(Qt.ItemDataRole.ToolTipRole) or "")
            if title or warning:
                QToolTip.showText(event.globalPos(), plain_text_tooltip(
                    "\n".join(part for part in (title, warning) if part)
                ), view)
                return True
        return super().helpEvent(event, view, option, index)


class ElidingLabel(QLabel):
    """Compact, literal label with a complete tooltip and resize-aware text."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full_text = str(text)
        self.setToolTip(plain_text_tooltip(self._full_text))
        self.setAccessibleName(self._full_text)
        self._update_elision()

    def clear(self):
        self.setText("")

    def _update_elision(self):
        if not hasattr(self, "_full_text"):
            return
        width = max(0, self.contentsRect().width() - 2 * self.margin() - 2)
        visible = self._full_text if self.wordWrap() else "\n".join(
            self.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, width)
            for line in self._full_text.split("\n")
        )
        if super().text() != visible:
            super().setText(visible)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elision()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange,
                            QEvent.Type.LayoutDirectionChange):
            self._update_elision()
