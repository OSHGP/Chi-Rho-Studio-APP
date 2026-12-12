import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor, KIND, RULE_TEXT
from chi_rho_studio.text_items import parse_text

app = QApplication.instance() or QApplication([])

class PasteTests(unittest.TestCase):
    def setUp(self):
        self.e = TextFormatEditor()
        self.addCleanup(self.e.close)

    def paste(self, text):
        data = QMimeData()
        data.setText(text)
        self.e.insertFromMimeData(data)

    def select(self, start, end=None):
        c = self.e.textCursor()
        c.setPosition(start)
        if end is not None:
            c.setPosition(end, QTextCursor.KeepAnchor)
        self.e.setTextCursor(c)

    def test_supported_document_round_trip_and_single_undo(self):
        text = '# Title\n\n## Topic\n* Point\n  * Child\n2. Next\n---\n**Bold** *Italic* ***Both***\n'
        self.paste(text)
        self.assertEqual(parse_text(self.e.toPlainText()), parse_text(text))
        self.assertNotIn('##', self.e.displayedText())
        self.e.undo()
        self.assertEqual(self.e.displayedText(), '')
        self.e.redo()
        self.assertEqual(parse_text(self.e.toPlainText()), parse_text(text))

    def test_replace_selection_and_preserve_neighbors_and_undo(self):
        self.e.setPlainText('Before old after')
        self.select(7, 10)
        self.paste('**new**')
        self.assertEqual(self.e.displayedText(), 'Before new after')
        self.assertEqual(parse_text(self.e.toPlainText())[0][0]['tokens'][1],
                         {'text': 'new', 'style': 'strong'})
        self.e.undo()
        self.assertEqual(self.e.displayedText(), 'Before old after')

    def test_inline_paste_keeps_heading(self):
        self.e.setPlainText('## Hello world')
        self.select(6)
        self.paste('*dear* ')
        rows, _ = parse_text(self.e.toPlainText())
        self.assertEqual(rows[0]['kind'], 'heading')
        self.assertEqual(self.e.displayedText(), 'Hello dear world')

    def test_midparagraph_heading_preserves_prefix_and_suffix(self):
        self.e.setPlainText('Before after')
        self.select(7)
        self.paste('## Topic\n')
        self.assertEqual(self.e.displayedText(), 'Before \nTopic\nafter')
        self.assertEqual([r['kind'] for r in parse_text(self.e.toPlainText())[0]],
                         ['line', 'heading', 'line'])

    def test_rule_before_suffix_stays_rule(self):
        self.e.setPlainText('Tail')
        self.paste('---')
        self.assertEqual(self.e.displayedText(), RULE_TEXT + '\nTail')
        self.assertEqual(parse_text(self.e.toPlainText())[0][0]['kind'], 'rule')

    def test_escapes_and_incomplete_markers_remain_literal(self):
        self.paste('\\# Title\n\\---\n\\*literal\\*\n#\n##')
        self.assertEqual(self.e.displayedText(), '# Title\n---\n*literal*\n#\n##')
        self.assertTrue(all(r['kind']=='line' for r in parse_text(self.e.toPlainText())[0]))

    def test_html_only_empty_and_readonly_do_not_delete_selection(self):
        self.e.setPlainText('Keep me')
        self.select(0, 7)
        data = QMimeData()
        data.setHtml('<img src="https://example.com/image">')
        self.e.insertFromMimeData(data)
        self.paste('')
        self.e.setReadOnly(True)
        self.paste('# Replace')
        self.assertEqual(self.e.displayedText(), 'Keep me')

    def test_rich_clipboard_uses_only_plain_text(self):
        data = QMimeData()
        data.setHtml('<h1 style="color:red;font-family:Fantasy">Wrong</h1>')
        data.setText('## Right')
        self.e.insertFromMimeData(data)
        self.assertEqual(self.e.displayedText(), 'Right')
        fmt = self.e.document().begin().begin().fragment().charFormat()
        self.assertFalse(fmt.hasProperty(fmt.Property.ForegroundBrush))
        self.assertFalse(fmt.isAnchor())

if __name__ == '__main__':
    unittest.main()
