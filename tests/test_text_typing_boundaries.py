"""Typing formatting shortcuts must never remove preceding paragraph breaks."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from PySide6.QtCore import Qt, QMimeData
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor
from chi_rho_studio.text_items import parse_text


class TypingBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_reported_rule_shift_enter_bullet_sequence(self):
        for modifier in [Qt.KeyboardModifier.ShiftModifier,Qt.KeyboardModifier.NoModifier]:
            with self.subTest(modifier=modifier):
                e=TextFormatEditor()
                QTest.keyClicks(e,'---')
                QTest.keyClick(e,Qt.Key.Key_Return,modifier)
                QTest.keyClicks(e,'* Point')
                rows,_=parse_text(e.toPlainText())
                self.assertEqual([row['kind'] for row in rows],['rule','list'])
                self.assertEqual(rows[1]['tokens'][0]['text'],'Point')
                self.assertIsNone(e.document().begin().textList())
                e.close()

    def test_heading_and_list_shortcuts_preserve_previous_content(self):
        for shortcut,kind in [('# ','heading'),('## ','heading'),('* ','list'),('- ','list'),('1. ','list')]:
            with self.subTest(shortcut=shortcut):
                e=TextFormatEditor();e.setPlainText('Previous\n')
                e.moveCursor(QTextCursor.MoveOperation.End)
                QTest.keyClicks(e,shortcut+'Next')
                rows,_=parse_text(e.toPlainText())
                self.assertEqual(rows[0]['tokens'][0]['text'],'Previous')
                self.assertEqual(rows[0]['kind'],'line')
                self.assertEqual(rows[1]['kind'],kind)
                self.assertEqual(rows[1]['tokens'][0]['text'],'Next')
                e.close()

    def test_typed_rule_after_body_preserves_paragraph(self):
        e=TextFormatEditor();QTest.keyClicks(e,'Previous')
        QTest.keyClick(e,Qt.Key.Key_Return)
        QTest.keyClicks(e,'---')
        QTest.keyClick(e,Qt.Key.Key_Return)
        rows,_=parse_text(e.toPlainText())
        self.assertEqual(rows[0]['tokens'][0]['text'],'Previous')
        self.assertEqual(rows[1]['kind'],'rule')
        e.close()

    def test_shift_enter_plain_text_and_unicode_paste_keep_lines(self):
        e=TextFormatEditor();QTest.keyClicks(e,'First')
        QTest.keyClick(e,Qt.Key.Key_Return,Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClicks(e,'Second')
        self.assertEqual(e.toPlainText(),'First\nSecond')
        e.clear();mime=QMimeData();mime.setText('First\u2028Second\u2029Third')
        e.insertFromMimeData(mime)
        self.assertEqual(e.toPlainText(),'First\nSecond\nThird')
        self.assertEqual(len(parse_text('First\u2028Second')[0]),2)
        e.close()

    def test_loaded_and_pasted_escaped_rules_remain_literal_on_enter(self):
        e=TextFormatEditor();e.setPlainText('\\---')
        e.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(e,Qt.Key.Key_Return,Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(parse_text(e.toPlainText())[0][0]['kind'],'line')
        e.clear();mime=QMimeData();mime.setText(r'\---');e.insertFromMimeData(mime)
        QTest.keyClick(e,Qt.Key.Key_Return)
        self.assertEqual(parse_text(e.toPlainText())[0][0]['kind'],'line')
        e.close()

    def test_undo_rule_shortcut_does_not_join_previous_paragraph(self):
        e=TextFormatEditor();e.setPlainText('Previous\n---')
        # Load with literal dashes, then exercise the typed conversion path.
        e.setPlainText('Previous\n\\---');e.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(e,Qt.Key.Key_Return)
        e.undo()
        self.assertEqual(e.displayedText(),'Previous\n---')
        e.close()


if __name__=='__main__':
    unittest.main()
