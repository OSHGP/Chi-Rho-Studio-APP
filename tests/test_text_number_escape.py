import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor
from chi_rho_studio.text_items import parse_text
app = QApplication.instance() or QApplication([])
class NumberEscapeTests(unittest.TestCase):
    def test_typing_paste_and_load_round_trip(self):
        for source in [r'\1. Point', r'\12) Point', r'\1.']:
            for method in ['type', 'paste', 'load']:
                with self.subTest(source=source, method=method):
                    e=TextFormatEditor()
                    if method=='type':
                        QTest.keyClicks(e, source)
                    elif method=='paste':
                        m=QMimeData();m.setText(source);e.insertFromMimeData(m)
                    else:
                        e.setPlainText(source)
                    self.assertEqual(e.displayedText(),source[1:])
                    self.assertIsNone(e.document().begin().textList())
                    saved=e.toPlainText()
                    rows,_=parse_text(saved)
                    self.assertEqual(rows[0]['kind'],'line')
                    self.assertEqual(rows[0]['tokens'][0]['text'],source[1:])
                    e.setPlainText(saved)
                    self.assertEqual(e.displayedText(),source[1:])
                    e.close()
    def test_unescaped_number_still_creates_list(self):
        e=TextFormatEditor()
        QTest.keyClicks(e,'1. Point')
        self.assertIsNotNone(e.document().begin().textList())
        e.close()
    def test_unrelated_backslashes_are_preserved(self):
        for text in [r'\123', r'C:\123\file', r'\\1. Point']:
            rows,_=parse_text(text)
            expected=r'\1. Point' if text==r'\\1. Point' else text
            self.assertEqual(rows[0]['tokens'][0]['text'],expected)
if __name__=='__main__':
    unittest.main()
