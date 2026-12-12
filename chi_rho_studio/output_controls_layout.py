"""Wrap Output control groups using the actual panel width, without reparenting."""
from math import ceil

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QLabel, QLayout, QSlider


class OutputControlLabel(QLabel):
    """Prefer a single line, while permitting wrapping in genuinely narrow rows."""

    def sizeHint(self):
        if not self.wordWrap():
            return super().sizeHint()
        margins = self.contentsMargins()
        metrics = self.fontMetrics()
        # Round fractional text width up so a natural-width heading does not
        # wrap because integer font metrics rounded down by part of a pixel.
        text_width = ceil(QFontMetricsF(self.font(), self).horizontalAdvance(self.text()))
        return QSize(text_width + margins.left() + margins.right(),
                     metrics.height() + margins.top() + margins.bottom())


class OutputControlsLayout(QLayout):
    """Heading, volume, Presentation, navigation and transport control groups.

    Keep the wide two-row arrangement; split groups into rows when their
    natural widths no longer fit. Widgets and signal connections never change.
    """

    def __init__(self, groups, parent=None):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(6)
        for widget in groups:
            self.addWidget(widget)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < self.count() else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < self.count() else None

    def expandingDirections(self):
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self):
        return True

    def _rows(self, width):
        preferred = [item.sizeHint().width() for item in self._items]
        gap = self.spacing() * 2
        rows = []
        if sum(preferred[:3]) + 2 * gap <= width:
            rows.append((0, 1, 2))
        else:
            # Presentation buttons stay with the heading when possible;
            # Quick Volume receives its own row in narrow panels.
            rows.extend([(0, 2)] if preferred[0] + preferred[2] + gap <= width
                        else [(0,), (2,)])
            rows.append((1,))
        rows.extend([(3, 4)] if preferred[3] + preferred[4] + gap <= width
                    else [(3,), (4,)])
        return rows

    def _slider_growth(self, index):
        sliders = self._items[index].widget().findChildren(QSlider)
        return sum(max(0, slider.maximumWidth() - slider.sizeHint().width())
                   for slider in sliders)

    def _arrange(self, rect, apply=False):
        left, top, right, bottom = self.getContentsMargins()
        area = rect.adjusted(left, top, -right, -bottom)
        y = area.y()
        rows = self._rows(area.width())
        gap = self.spacing() * 2
        for row in rows:
            widths = [self._items[i].sizeHint().width() for i in row]
            extra = area.width() - sum(widths) - gap * (len(row) - 1)
            if extra < 0:
                widths[0] = max(0, widths[0] + extra)
                extra = 0
            else:
                # A heading on its own row owns the whole available width.
                # Qt's wrapping label size hint can otherwise keep it narrow
                # even after the Presentation buttons move to the next row.
                if row == (0,):
                    widths[0] += extra
                    extra = 0
                # Only sliders grow, up to their existing maximum widths.
                # Never distribute surplus space between buttons or labels.
                for n, index in enumerate(row):
                    if index in (1, 4):
                        growth = min(extra, self._slider_growth(index))
                        widths[n] += growth
                        extra -= growth
                if 0 in row:
                    # Use the spare space for the heading, including when
                    # Presentation shares its row. Leaving it as a gap before
                    # the buttons can wrap the text despite ample room.
                    widths[row.index(0)] += extra
                    extra = 0
            heights = [self._items[i].heightForWidth(w) if self._items[i].hasHeightForWidth()
                       else self._items[i].sizeHint().height() for i, w in zip(row, widths)]
            height = max(heights)
            x = area.x()
            for i, width in zip(row, widths):
                if i == 2 and len(row) > 1:
                    x += extra  # Spare space before the Presentation group.
                if apply:
                    logical = QRect(x, y, width, height)
                    # Honor RTL without changing the semantic group order.
                    parent = self.parentWidget()
                    if parent and parent.isRightToLeft():
                        logical.moveLeft(area.right() - (x - area.x()) - width + 1)
                    self._items[i].setGeometry(logical)
                x += width + gap
            y += height + self.spacing()
        return y - rect.y() - self.spacing() + bottom

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0))

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def minimumSize(self):
        width = max((item.minimumSize().width() for item in self._items), default=0)
        # Do not force the narrow layout's height on wide panels. Qt uses
        # heightForWidth for the current width; this is only the global floor.
        height = sum(max(self._items[i].minimumSize().height() for i in row)
                     for row in ((0, 1, 2), (3, 4))) + self.spacing()
        return QSize(width, height)

    def sizeHint(self):
        width = max(sum(self._items[i].sizeHint().width() for i in row)
                    + self.spacing() * 2 * (len(row) - 1) for row in ((0, 1, 2), (3, 4)))
        return QSize(width, self.heightForWidth(width))
