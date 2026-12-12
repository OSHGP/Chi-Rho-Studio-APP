"""Rules are structural separators, never bullet/heading editor placeholders."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QTextCursor
from chi_rho_studio.text_format_editor import TextFormatEditor, RULE_TEXT
from chi_rho_studio.text_items import parse_text


class RuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_paragraph_commands_do_not_turn_rules_into_list_or_heading(self):
        e = TextFormatEditor()
        for command in ['bullets','numbers','heading1','normal','clear']:
            e.setPlainText('Before\n---\nAfter')
            e.selectAll()
            e.format_selection(command)
            rows, _ = parse_text(e.toPlainText())
            self.assertEqual(rows[1]['kind'],'rule',command)
            self.assertEqual(e.document().findBlockByNumber(1).textList(),None,command)
        e.close()

    def test_insert_rule_from_list_and_undo(self):
        e = TextFormatEditor();e.setPlainText('* Before')
        e.moveCursor(QTextCursor.MoveOperation.End)
        e.insert_rule()
        self.assertEqual(parse_text(e.toPlainText())[0][1]['kind'],'rule')
        self.assertIsNone(e.document().findBlockByNumber(1).textList())
        e.undo()
        self.assertEqual(e.displayedText(),'Before')
        e.close()

    def test_existing_broken_rule_repairs_in_editor_and_model(self):
        for prefix in ['* ', '1. ', '## ', '']:
            source=prefix+RULE_TEXT
            rows, steps = parse_text(source)
            self.assertEqual(rows[0]['kind'],'rule')
            self.assertEqual(steps,0)
            e=TextFormatEditor();e.setPlainText(source)
            self.assertEqual(e.toPlainText(),'---')
            self.assertIsNone(e.document().begin().textList())
            e.close()

    def test_rules_share_next_content_cue_and_literal_escape_remains_text(self):
        rows,steps=parse_text('* First\n* '+RULE_TEXT+'\n* Second\n\\---')
        self.assertEqual(steps,3)
        self.assertEqual(rows[1]['step'],rows[2]['step'])
        self.assertEqual(rows[3]['kind'],'line')
        self.assertEqual(rows[3]['tokens'][0]['text'],'---')


if __name__ == '__main__':
    unittest.main()
