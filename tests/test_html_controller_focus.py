"""Real Qt focus handoff from Controller v2 to Bible/Hymn/Text shortcuts.

Uses production window/shortcut methods with recorded output callbacks. No CEF,
OBS, user workspace, native desktop or actual media playback is started.
"""
import copy
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPlainTextEdit
from chi_rho_studio.html_operator_contract import normalize_controller
import test_html_operator_shortcuts as keyboard
from test_html_controller import MENU

APP = keyboard.APP


class ControllerFocusTests(unittest.TestCase):
    def setUp(self):
        self.host = keyboard.Host()
        self.host.show()
        self.snapshot = {'content_type': 'html'}
        self.host.state = SimpleNamespace(snapshot=lambda: copy.deepcopy(self.snapshot))
        self.controller = self.host._html_operator_controller
        self.controller.manager = SimpleNamespace(state=self.host.state)
        self.controller.menu = normalize_controller(copy.deepcopy(MENU))
        self.host._open_html_operator_controls()
        self.remote = self.host._html_operator_window
        self.focus(self.remote._rich_body.trees['places'].tree)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        APP.focusChanged.disconnect(self.host._refresh_operator_shortcuts)
        self.remote.close()
        self.host.close()
        self.host.deleteLater()
        APP.processEvents()

    def focus(self, widget):
        widget.window().activateWindow()
        widget.setFocus()
        APP.processEvents()
        self.assertIs(APP.focusWidget(), widget)

    def key(self, key):
        QTest.keyClick(APP.focusWidget(), key)
        APP.processEvents()

    def show_tree(self):
        self.snapshot['content_type'] = 'html'
        self.controller.menu = normalize_controller(copy.deepcopy(MENU))
        self.controller.status = 'ready'
        self.controller.changed.emit()
        control = self.remote._rich_body.trees['places']
        control.enter(control.items['regions'])
        control.enter(control.items['north'])
        control.tree.setCurrentItem(control.items['stop-a'])
        self.focus(control.tree)
        return control

    def leave_html(self, content):
        self.snapshot['content_type'] = content
        self.controller.menu = None
        self.controller.status = 'unavailable'
        self.controller.changed.emit()
        APP.processEvents()

    def test_unavailable_menu_removes_old_widgets_even_when_the_new_key_is_none(self):
        old = self.remote._rich_body
        self.leave_html('bible')
        self.assertIsNone(self.remote._rich_body)
        self.assertEqual(self.remote.actions.count(), 0)
        self.assertEqual(self.remote.buttons, {})
        self.assertFalse(old.active)
        self.assertFalse(self.host._is_item_navigation_widget(APP.focusWidget()))
        self.assertEqual(self.remote.feedback.text(),
                         'No operator controls for the active content.')
        before = list(self.controller.activations)
        old.send('stop-a')
        self.assertEqual(self.controller.activations, before)

    def test_arrows_change_tree_selection_then_resume_bible_hymn_and_text_output(self):
        for content in ('bible', 'hymn', 'text'):
            with self.subTest(content=content):
                self.host.events.clear()
                control = self.show_tree()
                self.key(Qt.Key.Key_Down)
                self.assertIs(control.tree.currentItem(), control.items['stop-b'])
                self.key(Qt.Key.Key_Up)
                self.assertIs(control.tree.currentItem(), control.items['stop-a'])
                self.assertEqual(self.host.events, [])
                self.assertEqual(self.controller.activations, [])
                self.leave_html(content)
                self.key(Qt.Key.Key_Down)
                self.key(Qt.Key.Key_Up)
                self.assertEqual(self.host.events, [('output', 1), ('output', -1)])
                self.host.events.clear()
                self.focus(self.host.preview_stack)
                self.key(Qt.Key.Key_Down)
                self.key(Qt.Key.Key_Up)
                self.assertEqual(self.host.events, [('output', 1), ('output', -1)])

    def test_f4_while_tree_has_focus_returns_arrows_to_each_text_output_type(self):
        def recall(index):
            self.host.events.append(('slot', index))
            self.leave_html(self.target_type)
        self.host._activate_quick_output_slot = recall
        for content in ('bible', 'hymn', 'text'):
            with self.subTest(content=content):
                self.host.events.clear()
                self.target_type = content
                self.show_tree()
                self.key(Qt.Key.Key_F4)
                self.assertEqual(self.host.events, [('slot', 3)])
                self.assertEqual(self.remote.actions.count(), 0)
                self.key(Qt.Key.Key_Down)
                self.assertEqual(self.host.events, [('slot', 3), ('output', 1)])

    def test_typing_guards_remain_after_the_tree_is_retired(self):
        self.leave_html('text')
        self.host.events.clear()
        self.host.reference_search.setText('abc')
        self.host.reference_search.setCursorPosition(2)
        self.focus(self.host.reference_search)
        self.key(Qt.Key.Key_Left)
        self.assertEqual(self.host.reference_search.cursorPosition(), 1)
        editor = QPlainTextEdit('First line\nSecond line', self.host.preview_stack)
        self.host.preview_stack.layout().addWidget(editor)
        self.focus(editor)
        self.key(Qt.Key.Key_Down)
        self.assertEqual(editor.textCursor().blockNumber(), 1)
        self.assertEqual(self.host.events, [])

    def test_browsing_state_survives_a_temporary_unavailable_menu_and_reopen(self):
        self.snapshot.update(html_view_key='a' * 64, html_remember_last_view=True)
        # Start this take with the remembered scope before browsing into North.
        self.leave_html('hymn')
        control = self.show_tree()
        control.tree.setCurrentItem(control.items['stop-b'])
        self.leave_html('hymn')
        self.snapshot['content_type'] = 'html'
        self.controller.menu = normalize_controller(copy.deepcopy(MENU))
        self.controller.status = 'ready'
        self.controller.changed.emit()
        control = self.remote._rich_body.trees['places']
        self.assertIs(control.root_item, control.items['north'])
        self.assertIs(control.tree.currentItem(), control.items['stop-b'])
        self.remote.close()
        self.remote.show()
        APP.processEvents()
        self.assertIs(control.root_item, control.items['north'])
        self.assertEqual(self.controller.activations, [])


if __name__ == '__main__':
    unittest.main()
