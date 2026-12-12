"""Exercise wheel delivery through Qt's window system, including scroll parents."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QScrollArea, QVBoxLayout, QWidget, QSpinBox, QDoubleSpinBox
from chi_rho_studio.combo_wheel_guard import install_combo_wheel_guard


class WheelGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.guard = install_combo_wheel_guard(cls.app)

    def setUp(self):
        self.window = QWidget()
        layout = QVBoxLayout(self.window)
        self.focus = QLineEdit()
        layout.addWidget(self.focus)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        self.combo = QComboBox()
        self.combo.addItems([str(n) for n in range(40)])
        self.combo.setCurrentIndex(10)
        content_layout.addWidget(self.combo)
        spacer = QWidget()
        spacer.setMinimumHeight(1200)
        content_layout.addWidget(spacer)
        self.scroll.setWidget(content)
        self.window.resize(400, 300)
        self.window.show()
        self.window.activateWindow()
        self.focus.setFocus()
        self.app.processEvents()

    def tearDown(self):
        self.combo.hidePopup()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def wheel(self, widget, delta=-120):
        top = widget.window()
        pos = widget.mapTo(top, widget.rect().center())
        QTest.wheelEvent(top.windowHandle(), pos, QPoint(0, delta))
        self.app.processEvents()

    def test_unfocused_combo_scrolls_page_without_changing_value_or_focus(self):
        before = self.scroll.verticalScrollBar().value()
        self.assertFalse(self.combo.hasFocus())
        self.wheel(self.combo)
        self.assertEqual(self.combo.currentIndex(), 10)
        self.assertGreater(self.scroll.verticalScrollBar().value(), before)
        self.assertTrue(self.focus.hasFocus())

    def test_focused_combo_changes_selection_and_keeps_page_position(self):
        self.combo.setFocus(Qt.FocusReason.TabFocusReason)
        self.app.processEvents()
        self.assertTrue(self.combo.hasFocus())
        before = self.scroll.verticalScrollBar().value()
        self.wheel(self.combo)
        self.assertEqual(self.combo.currentIndex(), 11)
        self.assertEqual(self.scroll.verticalScrollBar().value(), before)

    def test_mouse_click_focus_allows_wheel_after_popup_closes(self):
        pos = self.combo.mapTo(self.window, self.combo.rect().center())
        QTest.mouseClick(self.window.windowHandle(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, pos)
        self.combo.hidePopup()
        self.app.processEvents()
        self.assertTrue(self.combo.hasFocus())
        self.wheel(self.combo)
        self.assertEqual(self.combo.currentIndex(), 11)
        self.assertEqual(self.scroll.verticalScrollBar().value(), 0)

    def test_leaving_focus_restores_page_scrolling(self):
        self.combo.setFocus(Qt.FocusReason.MouseFocusReason)
        self.focus.setFocus(Qt.FocusReason.MouseFocusReason)
        self.wheel(self.combo)
        self.assertEqual(self.combo.currentIndex(), 10)
        self.assertGreater(self.scroll.verticalScrollBar().value(), 0)

    def test_editable_combo_and_keyboard_navigation(self):
        self.combo.setEditable(True)
        self.focus.setFocus()
        self.wheel(self.combo.lineEdit())
        self.assertEqual(self.combo.currentIndex(), 10)
        self.assertGreater(self.scroll.verticalScrollBar().value(), 0)
        self.scroll.verticalScrollBar().setValue(0)
        self.combo.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.keyClick(self.combo, Qt.Key.Key_Down)
        self.assertEqual(self.combo.currentIndex(), 11)
        self.wheel(self.combo)
        self.assertEqual(self.combo.currentIndex(), 12)

    def test_open_popup_scrolls_its_list(self):
        self.combo.setMaxVisibleItems(6)
        self.combo.setStyleSheet('QComboBox { combobox-popup: 0; }')
        self.combo.showPopup()
        self.app.processEvents()
        view = self.combo.view()
        self.assertTrue(view.isVisible())
        before = view.verticalScrollBar().value()
        self.wheel(view.viewport())
        self.assertGreater(view.verticalScrollBar().value(), before)
        self.assertEqual(self.scroll.verticalScrollBar().value(), 0)

    def test_numeric_fields_pass_unfocused_wheel_and_adjust_when_focused(self):
        for field_type in (QSpinBox, QDoubleSpinBox):
            with self.subTest(field=field_type.__name__):
                field = field_type()
                field.setRange(0, 100)
                field.setValue(50)
                self.scroll.widget().layout().insertWidget(0, field)
                self.app.processEvents()
                self.focus.setFocus()
                self.scroll.verticalScrollBar().setValue(0)
                self.wheel(field)
                self.assertEqual(field.value(), 50)
                self.assertGreater(self.scroll.verticalScrollBar().value(), 0)
                self.assertTrue(self.focus.hasFocus())
                self.scroll.verticalScrollBar().setValue(0)
                field.setFocus(Qt.FocusReason.TabFocusReason)
                self.wheel(field)
                self.assertEqual(field.value(), 49)
                self.assertEqual(self.scroll.verticalScrollBar().value(), 0)
                QTest.keyClick(field, Qt.Key.Key_Up)
                self.assertEqual(field.value(), 50)
                self.focus.setFocus()
                self.wheel(field.lineEdit())
                self.assertEqual(field.value(), 50)
                self.assertGreater(self.scroll.verticalScrollBar().value(), 0)
                field.hide()
                field.deleteLater()
                self.app.processEvents()

    def test_install_is_idempotent_and_preserves_explicit_no_focus(self):
        self.assertIs(install_combo_wheel_guard(self.app), self.guard)
        other = QComboBox(self.window)
        other.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        other.show()
        self.app.processEvents()
        self.assertEqual(other.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertEqual(self.combo.focusPolicy(), Qt.FocusPolicy.StrongFocus)


if __name__ == '__main__':
    unittest.main()
