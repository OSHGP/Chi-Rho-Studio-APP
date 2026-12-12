"""Keep the operator workspace direct and preserve usable layout dimensions."""
from PySide6.QtCore import QRect, QSize


def main_window_screen_area(available):
    """Reserve logical-pixel space for native borders/title bar."""
    if available is None:
        return None
    return QRect(available.x() + 8, available.y() + 32,
                 max(1, available.width() - 16),
                 max(1, available.height() - 40))


def configure_main_window_minimum(window, area):
    """Respect the layout even when the available screen is smaller.

    The existing client-area floor is provisional. It is not a declaration of
    minimum display resolution; scaling, decorations and layout still matter.
    ``area`` remains in the API for existing startup callers, but must not
    reduce the minimum required by the controls.
    """
    minimum = window.minimumSizeHint().expandedTo(QSize(1240, 760))
    window.setMinimumSize(minimum)


def install_main_window_scroll(window, content):
    """Install the workspace directly, without an outer scrolling viewport.

    Retain this entry-point name for the existing main_window startup call.
    Its former scroll handle is now None; the caller only stores that handle.
    Lists, Settings and Details retain their own internal scrolling.
    """
    window.setCentralWidget(content)
    return None
