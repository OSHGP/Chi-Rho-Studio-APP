"""Apply interface direction without changing Scripture or output geometry."""
from PySide6.QtCore import QLocale, Qt


def locale_layout_direction(translator):
    """Use optional locale metadata, or Qt's language/script direction."""
    explicit = translator.interface_direction()
    if explicit:
        return (Qt.LayoutDirection.RightToLeft if explicit == 'rtl'
                else Qt.LayoutDirection.LeftToRight)
    return QLocale(translator.locale.replace('-', '_')).textDirection()


def apply_interface_direction(application, translator):
    direction = locale_layout_direction(translator)
    if application is not None:
        application.setLayoutDirection(direction)
    return direction


def set_technical_text_direction(widget):
    """Keep URLs, paths, IDs, and hex colors in their written order."""
    widget.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    widget.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute)


def navigation_label(translator, key, fallback):
    """Mirror spatial navigation arrows, leaving playback symbols alone."""
    text = translator.tr(key, fallback)
    if locale_layout_direction(translator) == Qt.LayoutDirection.RightToLeft:
        return text.translate(str.maketrans({'◀': '▶', '▶': '◀'}))
    return text
