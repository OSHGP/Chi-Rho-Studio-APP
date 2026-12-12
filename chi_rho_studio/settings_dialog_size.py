"""Keep Settings usable while fitting the screen on which it opens."""


def settings_dialog_dimensions(dialog):
    width, height = 1180, 760
    screen = dialog.screen()
    if screen is not None:
        available = screen.availableGeometry()
        # Leave room for window decorations and compositor placement. Qt screen
        # geometry and widget sizes both use logical pixels, including HiDPI.
        width = min(width, max(1, available.width() - 40))
        height = min(height, max(1, available.height() - 80))
    return width, height


def configure_settings_dialog_size(dialog):
    width, height = settings_dialog_dimensions(dialog)
    dialog.setMinimumSize(width, height)
    dialog.resize(width, height)
