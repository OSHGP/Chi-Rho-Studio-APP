"""Qt list marker font isolation and keyboard nesting round trips."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor,QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from chi_rho_studio.text_format_editor import TextFormatEditor,KIND
from chi_rho_studio.text_items import parse_text

@pytest.fixture
def editor():
    app=QApplication.instance() or QApplication([])
    e=TextFormatEditor();yield e;e.close()

@pytest.mark.parametrize('marker',['-','1.'])
def test_loaded_marker_has_normal_font_after_heading(editor,marker):
    editor.setPlainText(f'## Heading\n{marker} **First**\n{marker} Second')
    heading=editor.document().firstBlock();block=heading.next()
    assert heading.charFormat().fontWeight()==QFont.Weight.Bold
    assert block.charFormat().fontWeight()==QFont.Weight.Normal
    assert block.charFormat().fontPointSize()==0
    assert block.next().charFormat().fontWeight()==QFont.Weight.Normal
    fragment=block.begin().fragment()
    assert fragment.charFormat().fontWeight()==QFont.Weight.Bold

@pytest.mark.parametrize('marker',['-','1.'])
def test_heading_to_list_marker_is_not_heading_sized(editor,marker):
    QTest.keyClicks(editor,'## Heading');QTest.keyClick(editor,Qt.Key.Key_Return)
    QTest.keyClicks(editor,marker+' First')
    assert editor.textCursor().block().charFormat().fontWeight()==QFont.Weight.Normal
    assert editor.textCursor().block().charFormat().fontPointSize()==0

@pytest.mark.parametrize('marker',['-','1.'])
def test_multiple_indent_levels_and_outdent_keep_text_and_emphasis(editor,marker):
    editor.setPlainText(f'{marker} Parent\n{marker} **Child**')
    c=QTextCursor(editor.document().findBlockByNumber(1));editor.setTextCursor(c)
    for level in [1,2,3]:
        QTest.keyClick(editor,Qt.Key.Key_Tab)
        rows,_=parse_text(editor.toPlainText());assert rows[1]['level']==level
        assert rows[1]['tokens']==[dict(text='Child',style='strong')]
        assert '\t' not in editor.displayedText()
    source=editor.toPlainText();other=TextFormatEditor();other.setPlainText(source)
    assert other.textCursor().block().next().textList().format().indent()==4
    other.close()
    for level in [2,1,0]:
        QTest.keyClick(editor,Qt.Key.Key_Backtab)
        rows,_=parse_text(editor.toPlainText());assert rows[1]['level']==level
    before=editor.toPlainText();QTest.keyClick(editor,Qt.Key.Key_Backtab)
    assert editor.toPlainText()==before


def test_numbered_child_restarts_one_and_enter_continues(editor):
    QTest.keyClicks(editor,'1. Item 1');QTest.keyClick(editor,Qt.Key.Key_Return)
    QTest.keyClicks(editor,'Item 2');QTest.keyClick(editor,Qt.Key.Key_Return)
    QTest.keyClick(editor,Qt.Key.Key_Tab);QTest.keyClicks(editor,'Sub Item 1')
    rows,steps=parse_text(editor.toPlainText())
    assert [r['marker'] for r in rows]==['1.','2.','1.']
    assert [r['level'] for r in rows]==[0,0,1]
    assert [r['step'] for r in rows]==[1,2,2]
    QTest.keyClick(editor,Qt.Key.Key_Return);QTest.keyClicks(editor,'Sub Item 2')
    rows,_=parse_text(editor.toPlainText());assert rows[-1]['marker']=='2.' and rows[-1]['level']==1
    QTest.keyClick(editor,Qt.Key.Key_Return);QTest.keyClick(editor,Qt.Key.Key_Backtab);QTest.keyClicks(editor,'Item 3')
    rows,_=parse_text(editor.toPlainText());assert rows[-1]['marker']=='3.' and rows[-1]['level']==0


def test_multi_selection_indent_undo_redo_and_readonly(editor):
    editor.setPlainText('- Parent\n- One\n- Two')
    c=QTextCursor(editor.document().findBlockByNumber(1));c.movePosition(QTextCursor.MoveOperation.End,QTextCursor.MoveMode.KeepAnchor);editor.setTextCursor(c)
    QTest.keyClick(editor,Qt.Key.Key_Tab)
    rows,_=parse_text(editor.toPlainText());assert [r['level'] for r in rows]==[0,1,1]
    editor.undo();assert [r['level'] for r in parse_text(editor.toPlainText())[0]]==[0,0,0]
    editor.redo();assert [r['level'] for r in parse_text(editor.toPlainText())[0]]==[0,1,1]
    before=editor.toPlainText();editor.setReadOnly(True);QTest.keyClick(editor,Qt.Key.Key_Tab);assert editor.toPlainText()==before


@pytest.mark.parametrize('typed', [False, True])
def test_middle_item_indent_outdent_renumbers_following_sibling(editor, typed):
    if typed:
        QTest.keyClicks(editor, '## Header')
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClicks(editor, '1. TEST')
        for text in ['TEST 2', 'TEST 3']:
            QTest.keyClick(editor, Qt.Key.Key_Return)
            QTest.keyClicks(editor, text)
    else:
        editor.setPlainText('## Header\n1. TEST\n2. TEST 2\n3. TEST 3')
    editor.setTextCursor(QTextCursor(editor.document().findBlockByNumber(2)))
    original = editor.toPlainText()
    QTest.keyClick(editor, Qt.Key.Key_Tab)
    rows, _ = parse_text(editor.toPlainText())
    assert [row['marker'] for row in rows[1:]] == ['1.', '1.', '2.']
    assert [row['level'] for row in rows[1:]] == [0, 1, 0]
    nested = editor.toPlainText()
    QTest.keyClick(editor, Qt.Key.Key_Backtab)
    rows, _ = parse_text(editor.toPlainText())
    assert rows[0]['kind'] == 'heading' and rows[0]['level'] == 2
    assert [row['marker'] for row in rows[1:]] == ['1.', '2.', '3.']
    assert editor.toPlainText() == original
    editor.undo()
    assert editor.toPlainText() == nested
    editor.redo()
    assert editor.toPlainText() == original
