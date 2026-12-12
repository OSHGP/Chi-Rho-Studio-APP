"""Explain physical keys without changing Qt key names or saved shortcuts."""
from PySide6.QtCore import Qt


KEY_HELP = {
    Qt.Key.Key_PageUp: ('page_up', 'Page Up (PgUp): the page-up key.'),
    Qt.Key.Key_PageDown: ('page_down', 'Page Down (PgDown): the page-down key.'),
    Qt.Key.Key_Home: ('home', 'Home: the key for the beginning.'),
    Qt.Key.Key_End: ('end', 'End: the key for the end.'),
    Qt.Key.Key_Insert: ('insert', 'Insert (Ins): the insert key.'),
    Qt.Key.Key_Delete: ('delete', 'Delete (Del): the delete key.'),
    Qt.Key.Key_Backspace: ('backspace', 'Backspace: the backward-delete key.'),
    Qt.Key.Key_Escape: ('escape', 'Escape (Esc): the escape key.'),
    Qt.Key.Key_Return: ('enter', 'Enter / Return: the enter key.'),
    Qt.Key.Key_Enter: ('enter', 'Enter / Return: the enter key.'),
    Qt.Key.Key_Space: ('space', 'Space: the space bar.'),
    Qt.Key.Key_Tab: ('tab', 'Tab: the tab key.'),
    Qt.Key.Key_Backtab: ('backtab', 'Backtab: Shift+Tab.'),
    Qt.Key.Key_Up: ('up', 'Up: the up-arrow key.'),
    Qt.Key.Key_Down: ('down', 'Down: the down-arrow key.'),
    Qt.Key.Key_Left: ('left', 'Left: the left-arrow key.'),
    Qt.Key.Key_Right: ('right', 'Right: the right-arrow key.'),
}

MODIFIER_HELP = (
    (Qt.KeyboardModifier.ControlModifier, 'ctrl', 'Ctrl: hold the Control key.'),
    (Qt.KeyboardModifier.ShiftModifier, 'shift', 'Shift: hold the Shift key.'),
    (Qt.KeyboardModifier.AltModifier, 'alt', 'Alt: hold the Alt key.'),
    (Qt.KeyboardModifier.MetaModifier, 'meta', 'Meta: the Command or Windows/Super key, depending on the keyboard.'),
)


def shortcut_key_help(translator, sequence):
    """Describe the actual assigned keys, including after edits or resets."""
    lines = []
    seen = set()

    def add(key, default):
        if key not in seen:
            seen.add(key)
            lines.append(translator.tr('settings.shortcuts.key_help.' + key, default))

    for index in range(sequence.count()):
        combination = sequence[index]
        for flag, key, default in MODIFIER_HELP:
            if combination.keyboardModifiers() & flag:
                add(key, default)
        definition = KEY_HELP.get(combination.key())
        if definition:
            add(definition[0], definition[1])
        elif Qt.Key.Key_F1 <= combination.key() <= Qt.Key.Key_F12:
            add('function', 'F1–F12: function keys; some keyboards also require Fn.')
    return '\n'.join(lines)
