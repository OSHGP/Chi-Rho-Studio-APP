import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor
app = QApplication.instance() or QApplication([])
class PlaceholderTests(unittest.TestCase):
    def test_empty_heading_and_lists_hide_hint_and_undo_restores(self):
        for prefix in ['# ', '## ', '### ', '* ', '- ', '1. ', '12) ']:
            with self.subTest(prefix=prefix):
                e=TextFormatEditor()
                e.setPlaceholderText('### Heading')
                self.assertEqual(e.placeholderText(), '### Heading')
                QTest.keyClicks(e,prefix)
                self.assertEqual(e.displayedText(),'')
                self.assertEqual(e.placeholderText(),'')
                e.undo()
                self.assertEqual(e.placeholderText(),'### Heading')
                e.redo()
                self.assertEqual(e.placeholderText(),'')
                e.setPlainText('')
                self.assertEqual(e.placeholderText(),'### Heading')
                e.close()
    def test_leaving_empty_format_and_clear_restore_hint(self):
        for prefix in ['# ', '* ', '1. ']:
            e=TextFormatEditor(); e.setPlaceholderText('Hint')
            QTest.keyClicks(e,prefix)
            QTest.keyClick(e,Qt.Key_Return)
            self.assertEqual(e.placeholderText(),'Hint')
            QTest.keyClicks(e,'* ')
            e.clear()
            self.assertEqual(e.placeholderText(),'Hint')
            e.close()
    def test_changed_hint_respects_active_format(self):
        e=TextFormatEditor();e.setPlaceholderText('Old')
        QTest.keyClicks(e,'## ')
        e.setPlaceholderText('New')
        self.assertEqual(e.placeholderText(),'')
        e.setPlainText('')
        self.assertEqual(e.placeholderText(),'New')
        e.close()
if __name__=='__main__':
    unittest.main()
