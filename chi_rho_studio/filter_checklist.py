"""Bounded filter menus whose checkboxes stay open between selections."""
from PySide6.QtCore import Qt, QSignalBlocker, QTimer, QPoint
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QLabel, QMenu, QPushButton, QScrollArea, QToolButton,
    QVBoxLayout, QWidget, QWidgetAction,
)


class FilterChecklistMenu(QMenu):
    """Keep QAction callbacks while displaying a single scrollable checklist."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._checklist_action = None
        self._rows = []
        self._source_actions = []

    def _remove_checklist(self):
        for action, callback in self._rows:
            action.changed.disconnect(callback)
        self._rows.clear()
        if self._checklist_action is not None:
            self.removeAction(self._checklist_action)
            self._checklist_action.deleteLater()
            self._checklist_action = None
        for action in self._source_actions:
            super().addAction(action)
        self._source_actions = []

    def actions(self):
        return list(self._source_actions) if self._checklist_action is not None else super().actions()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._remove_checklist()

    def _trigger(self, action):
        action.trigger()
        # Filter callbacks can update All/other options with blocked signals.
        for _action, callback in self._rows:
            callback()

    def _position_at_button(self):
        if not self.isVisible():
            return
        button = self.parentWidget()
        if not isinstance(button, QToolButton):
            return
        top = button.mapToGlobal(QPoint(0, 0))
        screen = QApplication.screenAt(top) or self.screen()
        bounds = screen.availableGeometry()
        below = top.y() + button.height()
        x = top.x()
        if button.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            x += button.width() - self.width()
        y = below
        if below + self.height() > bounds.bottom() + 1:
            y = top.y() - self.height()
        self.move(
            max(bounds.left(), min(x, bounds.right() - self.width() + 1)),
            max(bounds.top(), min(y, bounds.bottom() - self.height() + 1)),
        )

    def clear(self):
        self._remove_checklist()
        super().clear()

    def showEvent(self, event):
        # aboutToShow has finished populating dynamic keyword/hymnal actions.
        self._remove_checklist()
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(3)
        self._source_actions = super().actions()
        for action in self._source_actions:
            if not action.isVisible():
                super().removeAction(action)
                continue
            if action.isSeparator():
                if action.text():
                    row = QLabel(action.text())
                else:
                    row = QFrame()
                    row.setFrameShape(QFrame.Shape.HLine)
            elif action.isCheckable():
                row = QCheckBox(action.text())
                row.clicked.connect(lambda _checked=False, a=action: self._trigger(a))
                def sync(a=action, checkbox=row):
                    with QSignalBlocker(checkbox):
                        checkbox.setChecked(a.isChecked())
                    checkbox.setEnabled(a.isEnabled())
                sync()
                action.changed.connect(sync)
                self._rows.append((action, sync))
            else:
                row = QPushButton(action.text())
                row.clicked.connect(lambda _checked=False, a=action: self._trigger(a))
                row.setEnabled(action.isEnabled())
            row.setToolTip(action.toolTip() or action.text())
            layout.addWidget(row)
            super().removeAction(action)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        screen = self.screen().availableGeometry()
        width = min(max(220, body.sizeHint().width() + 24), 420, screen.width() - 24)
        height = min(body.sizeHint().height() + 4, 360, screen.height() - 48)
        scroll.setFixedSize(width, max(40, height))
        widget_action = QWidgetAction(self)
        widget_action.setDefaultWidget(scroll)
        self._checklist_action = widget_action
        super().addAction(widget_action)
        super().showEvent(event)
        self.adjustSize()
        self.move(
            max(screen.left(), min(self.x(), screen.right() - self.width() + 1)),
            max(screen.top(), min(self.y(), screen.bottom() - self.height() + 1)),
        )
        # Qt may reposition a menu after showEvent as its final size changes.
        # Anchor again once that layout is complete, using the actual button.
        self._position_at_button()
        QTimer.singleShot(0, self._position_at_button)
