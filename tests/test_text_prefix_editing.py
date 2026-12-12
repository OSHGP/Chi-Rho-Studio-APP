"""Formatting prefixes may be added in front of existing text."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor, KIND
from chi_rho_studio.text_items import parse_text


class PrefixEditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_insert_heading_prefix_in_existing_phrase(self):
        for prefix,level in [('# ',1),('## ',2),('### ',3)]:
            e=TextFormatEditor();e.setPlainText('This is my title')
            e.moveCursor(QTextCursor.MoveOperation.Start)
            QTest.keyClicks(e,prefix)
            self.assertEqual(e.displayedText(),'This is my title')
            rows,_=parse_text(e.toPlainText())
            self.assertEqual(rows[0]['kind'],'heading')
            self.assertEqual(rows[0]['level'],level)
            self.assertEqual(rows[0]['tokens'][0]['text'],'This is my title')
            self.assertEqual(e.textCursor().positionInBlock(),0)
            e.close()

    def test_prefix_before_second_paragraph_preserves_neighbor_and_emphasis(self):
        e=TextFormatEditor();e.setPlainText('Previous\nThis **is** my title')
        cursor=QTextCursor(e.document().findBlockByNumber(1));e.setTextCursor(cursor)
        QTest.keyClicks(e,'# ')
        rows,_=parse_text(e.toPlainText())
        self.assertEqual(rows[0]['tokens'][0]['text'],'Previous')
        self.assertEqual(rows[1]['kind'],'heading')
        self.assertEqual(rows[1]['tokens'][1]['style'],'strong')
        self.assertEqual(rows[1]['tokens'][1]['text'],'is')
        e.close()

    def test_list_prefix_before_existing_text_preserves_text(self):
        for prefix in ['* ','- ','1. ']:
            e=TextFormatEditor();e.setPlainText('Existing point')
            e.moveCursor(QTextCursor.MoveOperation.Start)
            QTest.keyClicks(e,prefix)
            rows,_=parse_text(e.toPlainText())
            self.assertEqual(rows[0]['kind'],'list')
            self.assertEqual(rows[0]['tokens'][0]['text'],'Existing point')
            e.close()

    def test_heading_then_bullet_prefix_stays_empty_until_content(self):
        e=TextFormatEditor();QTest.keyClicks(e,'# * ')
        self.assertEqual(e.displayedText(),'')
        self.assertIsNotNone(e.textCursor().currentList())
        self.assertEqual(e.textCursor().blockFormat().property(KIND),'list')
        QTest.keyClicks(e,'Point')
        rows,_=parse_text(e.toPlainText())
        self.assertEqual(rows[0]['kind'],'list')
        self.assertEqual(rows[0]['tokens'][0]['text'],'Point')
        e.close()

    def test_middle_of_phrase_does_not_become_heading(self):
        e=TextFormatEditor();e.setPlainText('Some title')
        c=e.textCursor();c.setPosition(5);e.setTextCursor(c)
        QTest.keyClicks(e,'# ')
        rows,_=parse_text(e.toPlainText())
        self.assertEqual(rows[0]['kind'],'line')
        self.assertEqual(rows[0]['tokens'][0]['text'],'Some # title')
        e.close()

    def test_prefix_conversion_can_be_undone_without_losing_existing_text(self):
        e=TextFormatEditor();e.setPlainText('This is my title')
        e.moveCursor(QTextCursor.MoveOperation.Start)
        QTest.keyClicks(e,'# ')
        e.undo()
        self.assertEqual(e.displayedText(),'#This is my title')
        e.redo()
        self.assertEqual(e.displayedText(),'This is my title')
        self.assertEqual(parse_text(e.toPlainText())[0][0]['kind'],'heading')
        e.close()


if __name__=='__main__':
    unittest.main()
