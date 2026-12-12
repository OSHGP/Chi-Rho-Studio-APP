"""Retain the operator window's normal size across compositor transitions."""
from PySide6.QtCore import QEvent, QObject, QTimer


class MainWindowSize(QObject):
    def __init__(self, window, width, height, maximized=False):
        super().__init__(window)
        self.window = window
        self.normal_size = (int(width), int(height))
        self.maximized = bool(maximized)
        self._shown = False
        self._restoring = False
        self._commit_timer = QTimer(self)
        self._commit_timer.setSingleShot(True)
        self._commit_timer.timeout.connect(self._remember_normal_size)
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.timeout.connect(self._restore_normal_size)
        window.installEventFilter(self)

    def _is_normal(self):
        window = self.window
        return (window.isVisible() and not window.isMaximized()
                and not window.isMinimized() and not window.isFullScreen())

    def _remember_normal_size(self):
        if self._is_normal() and not self._restoring:
            self.normal_size = (self.window.width(), self.window.height())
            self.maximized = False

    def _restore_normal_size(self):
        try:
            if self._is_normal():
                # Qt can overwrite normalGeometry before reporting maximization.
                # Restore the independently retained size when leaving that state.
                if (self.window.width(), self.window.height()) != self.normal_size:
                    self.window.resize(*self.normal_size)
        finally:
            self._restoring = False

    def snapshot(self):
        # Before the first Show, retain the loaded maximized intent. Hidden and
        # minimized windows likewise keep their last known normal size/state.
        if self._shown and self.window.isVisible() and not self.window.isMinimized():
            if self._is_normal() and not self._restoring:
                self._remember_normal_size()
            self.maximized = self.window.isMaximized()
        return (*self.normal_size, self.maximized)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.Show:
            self._shown = True
        elif kind == QEvent.Type.Resize:
            if self._is_normal() and not self._restoring:
                # A compositor may deliver the maximized Resize while Qt still
                # reports a normal window. Commit only after its state events.
                self._commit_timer.start(0)
        elif kind == QEvent.Type.WindowStateChange:
            self._commit_timer.stop()
            if watched.isMaximized() or watched.isMinimized() or watched.isFullScreen():
                self._restore_timer.stop()
                self._restoring = False
                if not watched.isMinimized():
                    self.maximized = watched.isMaximized()
            elif self._shown:
                self.maximized = False
                self._restoring = True
                self._restore_timer.start(0)
        return False
