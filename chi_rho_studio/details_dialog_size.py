"""Bound library Details windows to the current logical screen area."""


def configure_details_dialog_size(dialog, width, height):
    screen = dialog.screen()
    if screen is not None:
        available = screen.availableGeometry()
        width = min(width, max(1, available.width() - 40))
        height = min(height, max(1, available.height() - 80))
    # Leave room to resize, while the body scroll areas absorb overflow.
    dialog.setMinimumSize(min(540, width), min(320, height))
    dialog.resize(width, height)
