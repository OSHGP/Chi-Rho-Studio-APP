from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from chi_rho_studio.main_window import (
    DEFAULT_KEYBOARD_SHORTCUTS,
    MainWindow,
    normalize_keyboard_shortcuts,
)


app = QApplication.instance() or QApplication([])
assert DEFAULT_KEYBOARD_SHORTCUTS["focus_bible_quick_add"] == "Ctrl+F"
assert normalize_keyboard_shortcuts({})["focus_bible_quick_add"] == "Ctrl+F"


class ShortcutHarness(SimpleNamespace):
    def __getattr__(self, _name):
        return lambda *_args: None


window = QWidget()
layout = QVBoxLayout(window)
other = QLineEdit(window)
tabs = QTabWidget(window)
bible = QWidget(tabs)
bible_layout = QVBoxLayout(bible)
reference = QLineEdit(bible)
bible_layout.addWidget(reference)
tabs.addTab(bible, "Bible")
tabs.addTab(QWidget(tabs), "Media")
layout.addWidget(other)
layout.addWidget(tabs)
tabs.setCurrentIndex(1)

harness = ShortcutHarness(
    selection_tabs=tabs,
    reference_search=reference,
    activateWindow=window.activateWindow,
    _html_operator_shortcuts=[],
    _is_text_entry_widget=MainWindow._is_text_entry_widget,
    _is_item_navigation_widget=MainWindow._is_item_navigation_widget,
    _bible_reference_has_focus=lambda _widget: False,
    _service_queue_has_focus=lambda _widget: False,
    _refresh_output_navigation_indicator=lambda _widget: None,
)
harness._focus_bible_quick_add = lambda: MainWindow._focus_bible_quick_add(harness)
shortcut = QShortcut(QKeySequence("Ctrl+F"), window)
shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
shortcut.activated.connect(
    MainWindow._operator_shortcut_callback(harness, "focus_bible_quick_add")
)
harness._operator_shortcuts = [("focus_bible_quick_add", shortcut)]

window.show()
app.processEvents()
other.setFocus()
app.processEvents()
assert other.hasFocus()
MainWindow._refresh_operator_shortcuts(harness, None, other)
assert shortcut.isEnabled()
reference.setText("John 3:16")
QTest.keyClick(other, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
app.processEvents()
assert tabs.currentIndex() == 0
assert reference.hasFocus()
assert reference.selectedText() == "John 3:16"

window.close()
print("Bible Quick Add focus shortcut contract tests passed.")
