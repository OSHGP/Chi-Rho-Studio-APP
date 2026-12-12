"""Require intentional focus before a dropdown or numeric field consumes wheel input."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QSpinBox


class ComboWheelGuard(QObject):
    def eventFilter(self, watched, event):
        if not isinstance(watched, (QComboBox, QSpinBox, QDoubleSpinBox)):
            return False
        if event.type() in (QEvent.Type.Polish, QEvent.Type.Show):
            # WheelFocus would focus the combo before the wheel handler runs.
            # Preserve its existing click/tab policy, including explicit NoFocus.
            policy = watched.focusPolicy()
            wheel_bit = int(Qt.FocusPolicy.WheelFocus) & ~int(Qt.FocusPolicy.StrongFocus)
            watched.setFocusPolicy(Qt.FocusPolicy(int(policy) & ~wheel_bit))
        elif event.type() == QEvent.Type.Wheel:
            popup_open = isinstance(watched, QComboBox) and watched.view().isVisible()
            if not watched.hasFocus() and not popup_open:
                # Qt propagates an ignored wheel event to the parent widgets.
                event.ignore()
                return True
        return False


def install_combo_wheel_guard(app: QApplication) -> ComboWheelGuard:
    """Install once, retaining the filter for the application's lifetime."""
    guard = getattr(app, "_crs_combo_wheel_guard", None)
    if guard is None:
        guard = ComboWheelGuard(app)
        app._crs_combo_wheel_guard = guard
        app.installEventFilter(guard)
        for widget in app.allWidgets():
            if isinstance(widget, (QComboBox, QSpinBox, QDoubleSpinBox)):
                # Also support installation after controls have been polished.
                guard.eventFilter(widget, QEvent(QEvent.Type.Polish))
    return guard
