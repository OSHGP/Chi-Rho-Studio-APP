"""Opt-in Main Window reminders; ordinary controls never open a help popup."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QLabel, QSizePolicy, QStatusBar, QWidget

_REMINDER = "crsControlReminder"
_EVENTS = frozenset((QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.Hide,
    QEvent.Type.Destroy, QEvent.Type.WindowDeactivate, QEvent.Type.DynamicPropertyChange,
    QEvent.Type.ToolTip, QEvent.Type.StatusTip))


def set_control_reminder(widget: QWidget, text: str, *, hover_text: str | None = None) -> None:
    """Route a reviewed control to status, optionally retaining its hover detail."""
    widget.setToolTip("" if hover_text is None else str(hover_text))
    widget.setStatusTip(str(text))
    widget.setProperty(_REMINDER, str(text))


class _ReminderLabel(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self._full_text = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_reminder(self, text):
        self._full_text = str(text)
        self.setAccessibleDescription(self._full_text)
        self._elide()

    def _elide(self):
        self.setText(self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, max(0, self.contentsRect().width())
        ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._elide()


class ReminderStatusBar(QStatusBar):
    """A normal status widget yields automatically to Qt's temporary messages."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.reminder_label = _ReminderLabel(self)
        self.addWidget(self.reminder_label, 1)
        self._idle_message = ""
        self._reminder = ""
        self.messageChanged.connect(self._sync_reminder_visibility)

    def set_idle_message(self, text):
        self._idle_message = str(text)
        self.set_reminder(self._reminder)

    def set_reminder(self, text):
        self._reminder = str(text)
        self.reminder_label.set_reminder(self._reminder or self._idle_message)
        self._sync_reminder_visibility()

    def _sync_reminder_visibility(self, _message=None):
        # QStatusBar's automatic hiding misses a child that is not yet visible
        # when feedback arrives. Set its explicit state before the first show.
        self.reminder_label.setVisible(not bool(self.currentMessage()))

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_reminder_visibility()


class MainWindowReminders(QObject):
    """Route only marked Main Window widgets without replacing status feedback."""
    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._hovered = None
        QApplication.instance().installEventFilter(self)

    def _refresh(self):
        try:
            text = self._hovered.property(_REMINDER) if self._hovered is not None else ""
        except RuntimeError:
            self._hovered = None
            text = ""
        self._window.statusBar().set_reminder(text or "")

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind not in _EVENTS:
            return False
        # QApplication may deliver shutdown events while Python clears the
        # parent/child wrapper cycle, before Qt removes this filter.
        window = getattr(self, "_window", None)
        if window is None:
            return False
        if watched is self._window and kind in (QEvent.Type.Hide, QEvent.Type.WindowDeactivate):
            self._hovered = None
            self._refresh()
        if not isinstance(watched, QWidget) or watched.window() is not self._window:
            return False
        if watched.property(_REMINDER) is None:
            return False
        if kind in (QEvent.Type.ToolTip, QEvent.Type.StatusTip):
            # Native StatusTip forwarding uses showMessage(), which would erase
            # an active action/error message. Allow only explicitly retained
            # hover detail, while our normal label yields to feedback.
            return kind == QEvent.Type.StatusTip or not bool(watched.toolTip())
        if kind == QEvent.Type.Enter:
            self._hovered = watched
            self._refresh()
        elif kind in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.Destroy):
            if self._hovered is watched:
                self._hovered = None
                self._refresh()
        elif kind == QEvent.Type.DynamicPropertyChange and self._hovered is watched:
            if bytes(event.propertyName()) == _REMINDER.encode():
                self._refresh()
        return False
