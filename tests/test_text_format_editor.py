"""Restricted editor contract, round trips, selection scope and paste safety."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QTextCursor, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor, KIND
from chi_rho_studio.text_items import parse_text, inline_tokens, normalize_text_item, text_display_fields, text_content_key


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = TextFormatEditor()

    def tearDown(self):
        self.editor.close()

    def select(self, start, end):
        c = self.editor.textCursor()
        c.setPosition(start)
        c.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(c)

    def test_initial_visual_document_and_unchanged_source(self):
        source = '# Header\n\n* Bullet\n1. Number\n---\n**Bold** *Italic*\n\\*literal\\*\n\\---\n'
        self.editor.setPlainText(source)
        self.assertEqual(self.editor.toPlainText(), source)
        self.assertNotIn('# Header', self.editor.displayedText())
        self.assertIn('Bold Italic\n*literal*\n---', self.editor.displayedText())
        self.assertEqual(self.editor.document().blockCount(), 9)

    def test_bold_italic_selected_only_roundtrip_and_undo(self):
        self.editor.setPlainText('One two three')
        self.select(4, 7)
        self.editor.format_selection('bold')
        self.assertEqual(self.editor.toPlainText(), 'One **two** three')
        self.editor.format_selection('italic')
        self.assertEqual(self.editor.toPlainText(), 'One ***two*** three')
        self.editor.undo()
        self.assertEqual(self.editor.toPlainText(), 'One **two** three')
        self.editor.undo()
        self.assertEqual(self.editor.displayedText(), 'One two three')
        self.editor.redo()
        self.assertEqual(self.editor.toPlainText(), 'One **two** three')

    def test_no_selection_does_not_set_future_formatting(self):
        self.editor.setPlainText('Hello')
        self.editor.moveCursor(QTextCursor.MoveOperation.End)
        before = self.editor.toPlainText()
        self.editor.format_selection('bold')
        self.assertEqual(before, self.editor.toPlainText())
        actions = {a.text().split('\t', 1)[0]: a.isEnabled() for a in self.editor.createStandardContextMenu().actions()}
        self.assertFalse(actions['Bold'])
        self.assertFalse(actions['Heading 1'])
        self.assertTrue(actions['Horizontal line'])

    def test_block_commands_touch_only_selected_paragraphs(self):
        self.editor.setPlainText('First\nSecond\nThird')
        self.select(6, 12) # end excludes the following paragraph
        self.editor.format_selection('bullets')
        rows, _ = parse_text(self.editor.toPlainText())
        self.assertEqual([r['kind'] for r in rows], ['line', 'list', 'line'])
        self.editor.format_selection('heading2')
        self.assertEqual(parse_text(self.editor.toPlainText())[0][1]['level'], 2)

    def test_paste_html_and_urls_are_literal_no_font_or_link(self):
        mime = QMimeData()
        mime.setHtml('<a href="https://example.com"><b style="color:red">Click</b></a>')
        mime.setText('<script>x</script>\n[link](https://example.com)\n*literal*')
        self.editor.insertFromMimeData(mime)
        rows, _ = parse_text(self.editor.toPlainText())
        self.assertEqual(rows[0]['tokens'][0]['text'], '<script>x</script>')
        self.assertEqual(rows[2]['tokens'], [{'text':'literal', 'style':'em'}])
        block = self.editor.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                self.assertFalse(it.fragment().charFormat().isAnchor())
                it += 1
            block = block.next()
        self.assertEqual(self.editor.createMimeDataFromSelection().formats(), ['text/plain'])
        self.assertIsNone(self.editor.loadResource(2, 'https://example.com'))

    def test_edit_preserves_escapes_blank_lines_nested_points_and_literals(self):
        source = '# Header\n1. Point\n  * Child\n\n\n\\---\n\\*literal\\*'
        self.editor.setPlainText(source)
        before, _ = parse_text(source)
        self.editor.moveCursor(QTextCursor.MoveOperation.End)
        self.editor.insertPlainText('!')
        rows, _ = parse_text(self.editor.toPlainText())
        self.assertEqual(rows[:-1], before[:-1])
        self.assertEqual(rows[-1]['tokens'][0]['text'], '*literal*!')

    def test_rule_insert_keeps_selected_text_and_adds_no_cue(self):
        self.editor.setPlainText('First\nSecond')
        self.select(0, 5)
        self.editor.insert_rule()
        rows, steps = parse_text(self.editor.toPlainText())
        self.assertEqual(steps, 0)
        self.assertEqual(rows[0]['tokens'][0]['text'], 'First')
        self.assertEqual(rows[1]['kind'], 'rule')
        self.assertEqual(rows[1]['step'], 0)
        self.assertEqual(rows[-1]['tokens'][0]['text'], 'Second')

    def test_typing_shortcuts_heading_inline_and_literal_escape(self):
        QTest.keyClicks(self.editor, '# ')
        self.assertEqual(self.editor.textCursor().blockFormat().property(KIND), 'heading')
        QTest.keyClicks(self.editor, 'Header')
        QTest.keyClick(self.editor, Qt.Key.Key_Return)
        QTest.keyClicks(self.editor, '**Bold**')
        self.assertEqual(self.editor.displayedText(), 'Header\nBold')
        QTest.keyClicks(self.editor, ' plain')
        self.assertEqual(parse_text(self.editor.toPlainText())[0][1]['tokens'], [dict(text='Bold',style='strong'),dict(text=' plain',style='plain')])
        QTest.keyClick(self.editor, Qt.Key.Key_Return)
        QTest.keyClicks(self.editor, '\\*literal*')
        self.assertEqual(parse_text(self.editor.toPlainText())[0][-1]['tokens'], [dict(text='*literal*',style='plain')])
        QTest.keyClick(self.editor, Qt.Key.Key_Return)
        QTest.keyClicks(self.editor, '\\---')
        QTest.keyClick(self.editor, Qt.Key.Key_Return)
        self.assertEqual(parse_text(self.editor.toPlainText())[0][-2]['kind'], 'line')

    def test_direction_and_literal_unicode_survive_an_edit(self):
        self.editor.setPlainText('### שלום\n1. Luke 10:25\n\U0001F600 text')
        self.editor.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClicks(self.editor, ' *yes*')
        self.assertEqual(self.editor.displayedText().splitlines()[-1], '\U0001F600 text yes')
        self.assertEqual(text_display_fields(dict(text_body=self.editor.toPlainText()))['direction'],'rtl')


    def test_heading_normal_and_lists_keep_inline_emphasis(self):
        self.editor.setPlainText('One **two** three\nOther')
        self.select(0, 13)
        self.editor.format_selection('heading2')
        self.assertEqual(parse_text(self.editor.toPlainText())[0][0]['tokens'][1]['style'],'strong')
        self.editor.format_selection('normal')
        rows, _ = parse_text(self.editor.toPlainText())
        self.assertEqual(rows[0]['tokens'],[dict(text='One ',style='plain'),dict(text='two',style='strong'),dict(text=' three',style='plain')])

    def test_clear_only_selected_inline_text(self):
        self.editor.setPlainText('**One two three**')
        self.select(4, 7)
        self.editor.format_selection('clear')
        self.assertEqual(parse_text(self.editor.toPlainText())[0][0]['tokens'], [dict(text='One',style='strong'), dict(text=' two ',style='plain'), dict(text='three',style='strong')])


class ModelTests(unittest.TestCase):
    def test_escapes_and_rules_do_not_change_reveal_step_count(self):
        rows, steps = parse_text('# Header\n---\n* Point\n  * Child\n---\nNext\n---\n\\---')
        self.assertEqual(steps, 2)
        self.assertEqual([r['step'] for r in rows if r['kind']=='rule'], [1,2,2])
        self.assertEqual(rows[-1]['kind'],'line')
        self.assertEqual(rows[-1]['tokens'][0]['text'],'---')
        self.assertEqual(inline_tokens(r'\*literal\* **bold**'),[dict(text='*literal* ',style='plain'),dict(text='bold',style='strong')])
        self.assertEqual(inline_tokens('\\*\U000f0000\\*')[0]['text'], '*\U000f0000*')

    def test_title_defaults_and_independent_alignment_and_content_key(self):
        old = normalize_text_item(dict(text_title='Queue name', text_body='Body'))
        self.assertFalse(old['text_show_title'])
        updated = dict(old,text_show_title=True,text_title_alignment='right',text_alignment='left')
        fields = text_display_fields(updated)
        self.assertEqual(fields['text_title'],'Queue name')
        self.assertEqual(fields['text_title_alignment'],'right')
        self.assertEqual(fields['text_alignment'],'left')
        self.assertNotEqual(text_content_key(old),text_content_key(updated))
        self.assertEqual(fields['text_step_count'],0)


if __name__ == '__main__':
    unittest.main()
