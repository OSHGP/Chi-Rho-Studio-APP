"""A deliberately restricted visual editor backed by portable CRS text."""
from __future__ import annotations

import re
from PySide6.QtCore import Qt, QMimeData, QEvent
from PySide6.QtGui import QFont, QTextCursor, QTextCharFormat, QTextBlockFormat, QTextFormat, QTextListFormat, QKeyEvent, QKeySequence
from PySide6.QtWidgets import QTextEdit

from .text_items import parse_text, inline_tokens, HORIZONTAL_RULE_PLACEHOLDER

KIND = int(QTextFormat.Property.UserProperty) + 81
LEVEL = KIND + 1
ESCAPED = KIND + 2
BOLD_EXPLICIT = KIND + 3
RULE_TEXT = HORIZONTAL_RULE_PLACEHOLDER


def escape_literal(value):
    return re.sub(r'([\\*#.+()!\[\]_-])', r'\\\1', value)


class TextFormatEditor(QTextEdit):
    """No HTML, URL objects, external resources or pasted rich formatting.

    toPlainText/setPlainText keep the existing Text-tab source-text interface;
    displayedText exposes the visually formatted document for accessibility/tests.
    """
    def __init__(self, parent=None, *, translate=None):
        super().__init__(parent)
        self._tr = translate or (lambda key, fallback: fallback)
        self._source_cache = None
        self._placeholder_hint = ""
        self.setAcceptRichText(False)
        self.setAutoFormatting(QTextEdit.AutoFormattingFlag.AutoNone)
        self.document().contentsChanged.connect(self._changed)
        self.cursorPositionChanged.connect(self._refresh_placeholder)
        self.currentCharFormatChanged.connect(self._refresh_placeholder)

    def _changed(self):
        self._source_cache = None
        self._refresh_placeholder()

    def setPlaceholderText(self, text):
        self._placeholder_hint = str(text)
        self._refresh_placeholder()

    def _refresh_placeholder(self, *_):
        # Qt considers an empty formatted block empty even when it draws a
        # bullet/number or uses heading formatting. Keep the hint out of it.
        formatted = False
        block = self.document().begin()
        while block.isValid():
            kind = block.blockFormat().property(KIND)
            if block.textList() or kind in {'heading', 'list', 'rule'}:
                formatted = True
                break
            block = block.next()
        super().setPlaceholderText("" if formatted else self._placeholder_hint)

    def displayedText(self):
        return super().toPlainText()

    def insertFromMimeData(self, source):
        # Read text/plain only. Never import clipboard HTML or its resources.
        if self.isReadOnly() or not source.hasText() or not source.text():
            return
        rows, _ = parse_text(source.text())
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        for index, row in enumerate(rows):
            kind, level = row['kind'], row.get('level', 0)
            if index:
                cursor.insertBlock()
            elif kind in {'heading', 'list', 'rule'} and cursor.positionInBlock():
                # A block marker pasted mid-paragraph starts its own paragraph.
                cursor.insertBlock()
            if index or kind in {'heading', 'list', 'rule'} or not cursor.block().text():
                self._apply_block_style(cursor, kind, level, row.get('marker', '•'))
            else:
                # Ordinary inline paste keeps the surrounding paragraph style.
                kind = cursor.blockFormat().property(KIND) or 'line'
                level = int(cursor.blockFormat().property(LEVEL) or 0)
            if row['kind'] == 'rule':
                cursor.insertText(RULE_TEXT, self._char_format())
            else:
                for token in row.get('tokens', []):
                    fmt = self._char_format(kind, level, token['style'])
                    fmt.setProperty(ESCAPED, True)
                    cursor.insertText(token['text'], fmt)
            cursor.setCharFormat(self._char_format(kind, level))
        if rows[-1]['kind'] == 'rule' and not cursor.atBlockEnd():
            # Keep a rule separate from text following the insertion point.
            cursor.insertBlock()
            self._apply_block_style(cursor, 'line')
            cursor.setCharFormat(self._char_format())
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def canInsertFromMimeData(self, source):
        return source.hasText()

    def createMimeDataFromSelection(self):
        data = QMimeData()
        data.setText(self.textCursor().selectedText().replace('\u2029', '\n'))
        return data

    def loadResource(self, resource_type, url):
        return None

    def setHtml(self, text):
        # Even programmatic use of this entry point must never import markup.
        self.setPlainText(escape_literal(str(text)))

    def _block_format(self, cursor, kind='line', level=0, marker='•'):
        old_list = cursor.currentList()
        if old_list:
            old_list.remove(cursor.block())
        fmt = QTextBlockFormat()
        fmt.setProperty(KIND, kind)
        fmt.setProperty(LEVEL, level)
        cursor.setBlockFormat(fmt)
        # Qt paints list markers from the block's character format, separately
        # from its text fragments. Do not inherit a preceding heading's font.
        cursor.setBlockCharFormat(self._char_format(kind, level))
        if kind == 'list':
            lf = QTextListFormat()
            lf.setStyle(QTextListFormat.Style.ListDisc if marker == '•' else QTextListFormat.Style.ListDecimal)
            lf.setIndent(level + 1)
            if marker != '•':
                try:
                    lf.setStart(int(re.match(r'\d+', marker)[0]))
                except (TypeError, ValueError):
                    pass
            cursor.createList(lf)

    def _char_format(self, kind='line', level=0, style='plain'):
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Weight.Bold if kind == 'heading' or style in {'strong', 'strong_em'} else QFont.Weight.Normal)
        fmt.setFontItalic(style in {'em', 'strong_em'})
        fmt.setProperty(BOLD_EXPLICIT, style in {'strong', 'strong_em'})
        if kind == 'heading':
            point = self.font().pointSizeF()
            if point > 0:
                fmt.setFontPointSize(point * {1:1.5, 2:1.3, 3:1.15}.get(level, 1))
        return fmt

    def setPlainText(self, text):
        text = str(text)
        rows, _ = parse_text(text)
        self.document().clear()
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        for index, row in enumerate(rows):
            if index:
                cursor.insertBlock()
            kind, level = row['kind'], row.get('level', 0)
            self._block_format(cursor, kind, level, row.get('marker', '•'))
            if kind == 'rule':
                cursor.insertText(RULE_TEXT, self._char_format())
            else:
                for token in row.get('tokens', []):
                    fmt = self._char_format(kind, level, token['style'])
                    # Loaded literal punctuation has already been parsed; do not
                    # reinterpret escaped markers when editing/resuming a line.
                    fmt.setProperty(ESCAPED, True)
                    cursor.insertText(token['text'], fmt)
            cursor.setCharFormat(self._char_format(kind, level))
        cursor.endEditBlock()
        # Reserialize recovered placeholders as real --- rules on next save.
        self._source_cache = None if RULE_TEXT in text else text
        self.document().clearUndoRedoStacks()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.setTextCursor(cursor)

    def toPlainText(self):
        if self._source_cache is not None:
            return self._source_cache
        lines = []
        block = self.document().begin()
        while block.isValid():
            bf = block.blockFormat()
            kind = bf.property(KIND) or 'line'
            if kind == 'rule' and block.text() == RULE_TEXT:
                lines.append('---')
                block = block.next()
                continue
            pieces = []
            # Merge adjacent fragments sharing emphasis before adding markers.
            groups = []
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    cf = frag.charFormat()
                    bold = bool(cf.property(BOLD_EXPLICIT)) or (cf.fontWeight() >= QFont.Weight.Bold and kind != 'heading')
                    style = ('**' if bold else '') + ('*' if cf.fontItalic() else '')
                    if groups and groups[-1][0] == style:
                        groups[-1][1] += frag.text()
                    else:
                        groups.append([style, frag.text()])
                it += 1
            for style, value in groups:
                literal = escape_literal(value)
                # Leave surrounding whitespace outside paired emphasis.
                match = re.fullmatch(r'(\s*)(.*?)(\s*)', literal)
                left, middle, right = match.groups()
                pieces.append(left + (style + middle + style if middle else '') + right)
            value = ''.join(pieces)
            if kind == 'heading':
                value = '#' * max(1, min(3, int(bf.property(LEVEL) or 1))) + ' ' + value
            elif block.textList():
                lst = block.textList()
                indent = max(0, lst.format().indent() - 1)
                marker = '* ' if lst.format().style() == QTextListFormat.Style.ListDisc else f'{lst.format().start() + lst.itemNumber(block)}. '
                value = '  ' * indent + marker + value
            lines.append(value)
            block = block.next()
        return '\n'.join(lines)

    def _selected_blocks(self):
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return []
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        block = self.document().findBlock(start)
        blocks = []
        while block.isValid() and block.position() < end:
            blocks.append(block)
            block = block.next()
        return blocks

    def _apply_block_style(self, cursor, kind, level=0, marker='•'):
        """Restyle one paragraph without deleting content or inline emphasis."""
        block = cursor.block()
        styles = []
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid():
                cf = frag.charFormat()
                bold = bool(cf.property(BOLD_EXPLICIT))
                style = 'strong_em' if bold and cf.fontItalic() else 'strong' if bold else 'em' if cf.fontItalic() else 'plain'
                styles.append((frag.position(), frag.length(), style, cf.property(ESCAPED)))
            it += 1
        self._block_format(cursor, kind, level, marker)
        for start, length, style, escaped in styles:
            fc = QTextCursor(self.document())
            fc.setPosition(start)
            fc.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            fmt = self._char_format(kind, level, style)
            fmt.setProperty(ESCAPED, escaped)
            fc.setCharFormat(fmt)

    def _rejoin_list_siblings(self, block):
        """Keep siblings in one Qt list so later markers renumber together."""
        first = block
        previous = first.previous()
        while previous.isValid() and (previous.textList() or not previous.text().strip()):
            first = previous
            previous = first.previous()
        siblings = {}
        current = first
        while current.isValid():
            current_list = current.textList()
            if not current_list:
                if current.text().strip():
                    break
            else:
                fmt = current_list.format()
                level = fmt.indent()
                # A new parent starts a new set of children.
                for deeper in [depth for depth in siblings if depth > level]:
                    del siblings[deeper]
                sibling = siblings.get(level)
                if sibling is not None and sibling.format().style() == fmt.style():
                    if sibling != current_list:
                        sibling.add(current)
                else:
                    siblings[level] = current_list
            current = current.next()

    def _indent_list_items(self, delta):
        """Tab/Shift+Tab change list nesting without inserting literal tabs."""
        if self.isReadOnly():
            return False
        cursor = self.textCursor()
        blocks = self._selected_blocks() if cursor.hasSelection() else [cursor.block()]
        blocks = [block for block in blocks if block.textList()]
        if not blocks:
            return False
        cursor.beginEditBlock()
        for block in blocks:
            old_list = block.textList()
            old_level = max(0, old_list.format().indent() - 1)
            level = max(0, min(8, old_level + delta))
            if old_level == level:
                continue
            disc = old_list.format().style() == QTextListFormat.Style.ListDisc
            # New nested numbered lists begin at 1. Continue a preceding sibling
            # of the same level/type when one exists in this list region.
            marker = '•' if disc else '1.'
            previous = block.previous()
            while previous.isValid():
                previous_list = previous.textList()
                if not previous_list:
                    if previous.text().strip():
                        break
                    previous = previous.previous()
                    continue
                previous_level = max(0, previous_list.format().indent() - 1)
                if previous_level < level:
                    break
                if previous_level == level:
                    if not disc and previous_list.format().style() == QTextListFormat.Style.ListDecimal:
                        marker = f'{previous_list.format().start() + previous_list.itemNumber(previous) + 1}.'
                    break
                previous = previous.previous()
            self._apply_block_style(QTextCursor(block), 'list', level, marker)
        for block in blocks:
            self._rejoin_list_siblings(block)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        return True

    def format_selection(self, command):
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return
        cursor.beginEditBlock()
        if command in {'indent', 'outdent'}:
            cursor.endEditBlock()
            self._indent_list_items(1 if command == 'indent' else -1)
            return
        if command in {'bold', 'italic'}:
            fmt = QTextCharFormat()
            if command == 'bold':
                bold = not bool(cursor.charFormat().property(BOLD_EXPLICIT))
                fmt.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
                fmt.setProperty(BOLD_EXPLICIT, bold)
            else:
                fmt.setFontItalic(not cursor.charFormat().fontItalic())
            cursor.mergeCharFormat(fmt)
        else:
            blocks = self._selected_blocks()
            number = 0
            for block in blocks:
                if block.blockFormat().property(KIND) == 'rule' and block.text() == RULE_TEXT:
                    continue
                number += 1
                bc = QTextCursor(block)
                if command.startswith('heading'):
                    kind, level = 'heading', int(command[-1])
                elif command in {'bullets', 'numbers'}:
                    kind, level = 'list', 0
                else:
                    kind, level = 'line', 0
                self._apply_block_style(bc, kind, level, '•' if command == 'bullets' else f'{number}.')
            if command == 'clear':
                cursor.setCharFormat(self._char_format())
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def insert_rule(self):
        cursor = self.textCursor()
        # A selection is never silently discarded by an insertion action.
        cursor.setPosition(cursor.selectionEnd())
        cursor.beginEditBlock()
        if cursor.block().text():
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            cursor.insertBlock()
        self._block_format(cursor, 'rule')
        cursor.insertText(RULE_TEXT, self._char_format())
        cursor.insertBlock()
        self._block_format(cursor)
        cursor.setCharFormat(self._char_format())
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def _format_menu_hint(self, key):
        shortcuts = {'indent': 'Tab', 'outdent': 'Shift+Tab', 'bold': 'Ctrl+B', 'italic': 'Ctrl+I'}
        if key in shortcuts:
            return QKeySequence(shortcuts[key]).toString(QKeySequence.SequenceFormat.NativeText)
        markers = {'heading1': '#', 'heading2': '##', 'heading3': '###',
                   'bullets': '- / *', 'numbers': '1.', 'rule': '---'}
        if key in markers:
            next_key = 'Enter' if key == 'rule' else 'Space'
            native = QKeySequence(next_key).toString(QKeySequence.SequenceFormat.NativeText)
            return self._tr('text.format_hint_then', '{marker}, then {key}').format(
                marker=markers[key], key=native)
        return ''

    def createStandardContextMenu(self, *args):
        menu = super().createStandardContextMenu(*args)
        menu.addSeparator()
        selected = self.textCursor().hasSelection() and not self.isReadOnly()
        for key, label in [('heading1','Heading 1'),('heading2','Heading 2'),('heading3','Heading 3'),
                           ('normal','Normal text'),('bullets','Bulleted list'),('numbers','Numbered list'),
                           ('indent','Increase list indent'),('outdent','Decrease list indent'),
                           ('bold','Bold'),('italic','Italic'),('clear','Clear formatting')]:
            text = self._tr('text.format_' + key, label)
            hint = self._format_menu_hint(key)
            # Display typing hints in the menu's right column, without
            # registering marker strings as executable QAction shortcuts.
            action = menu.addAction(text + ('\t' + hint if hint else ''))
            action.setData(key)
            action.setEnabled(selected)
            action.triggered.connect(lambda checked=False, key=key: self.format_selection(key))
        action = menu.addAction(self._tr('text.format_rule', 'Horizontal line') + '\t' + self._format_menu_hint('rule'))
        action.setData('rule')
        action.setEnabled(not self.isReadOnly())
        action.triggered.connect(self.insert_rule)
        return menu

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        menu.exec(event.globalPos())
        menu.deleteLater()

    def keyPressEvent(self, event):
        # CRS source has one paragraph per authored line. Normalize Shift+Enter
        # too, so list/heading commands cannot affect a preceding soft line.
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() == Qt.KeyboardModifier.ShiftModifier):
            event = QKeyEvent(QEvent.Type.KeyPress, event.key(),
                              Qt.KeyboardModifier.NoModifier, event.text())
        # Native QTextEdit otherwise enables these even without a selection.
        control = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if control and event.key() in (Qt.Key.Key_B, Qt.Key.Key_I):
            self.format_selection('bold' if event.key() == Qt.Key.Key_B else 'italic')
            return
        cursor = self.textCursor()
        if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and not control and not (event.modifiers() & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)):
            delta = -1 if event.key() == Qt.Key.Key_Backtab or event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            if self._indent_list_items(delta):
                return
        escaped_number_start = (
            event.text() in '0123456789' and bool(event.text())
            and cursor.positionInBlock() == 1
            and cursor.block().text().startswith('\\')
        )
        if event.text() and (event.text() in '\\*#.+()![]_-' or escaped_number_start) and not cursor.hasSelection() and cursor.positionInBlock() > 0:
            probe = QTextCursor(cursor)
            probe.movePosition(QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor)
            if probe.selectedText() == '\\' and not probe.charFormat().property(ESCAPED):
                cursor.beginEditBlock()
                cursor.movePosition(QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor)
                fmt = self._char_format()
                fmt.setProperty(ESCAPED, True)
                cursor.insertText(event.text(), fmt)
                cursor.setCharFormat(self._char_format())
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                return
        if event.text() == ' ' and not cursor.hasSelection():
            prefix_cursor = QTextCursor(cursor)
            prefix_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
            prefix = prefix_cursor.selectedText()
            match = re.fullmatch(r'(#{1,3}|\*|-|\+|\d+[.)])', prefix)
            first = QTextCursor(cursor.block())
            first.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
            if match and not first.charFormat().property(ESCAPED):
                cursor.beginEditBlock()
                # BlockUnderCursor includes the preceding paragraph separator
                # on non-first blocks. Select only this block's characters.
                prefix_end = cursor.position()
                cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                cursor.setPosition(prefix_end, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                kind = 'heading' if prefix.startswith('#') else 'list'
                level = len(prefix) if kind == 'heading' else 0
                self._apply_block_style(cursor, kind, level, '•' if prefix in '*-+' else prefix)
                cursor.setCharFormat(self._char_format(kind, level))
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                return
        # Enter leaves headings/rules and ends empty lists; native list Enter
        # otherwise continues numbering while source serialization stays bounded.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not cursor.hasSelection():
            kind = cursor.blockFormat().property(KIND)
            first = QTextCursor(cursor.block())
            first.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
            if cursor.block().text() == '---' and not cursor.currentList() and not first.charFormat().property(ESCAPED):
                cursor.beginEditBlock()
                cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(RULE_TEXT, self._char_format())
                self._block_format(cursor, 'rule')
                cursor.insertBlock()
                self._block_format(cursor)
                cursor.setCharFormat(self._char_format())
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                return
            if kind in {'heading', 'rule'} or (cursor.currentList() and not cursor.block().text()):
                cursor.beginEditBlock()
                if cursor.block().text():
                    cursor.insertBlock()
                self._block_format(cursor)
                cursor.setCharFormat(self._char_format())
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                return
        if event.text() and not cursor.hasSelection():
            # Literal markers already in the document keep their flag; newly
            # typed characters may still start fresh formatting shortcuts.
            insertion = QTextCharFormat(self.currentCharFormat())
            insertion.clearProperty(ESCAPED)
            self.setCurrentCharFormat(insertion)
        super().keyPressEvent(event)
        cursor = self.textCursor()
        if event.text() == '*' and cursor.atBlockEnd() and not cursor.hasSelection():
            raw = cursor.block().text()
            match = re.search(r'(?<![\\*])(\*\*\*[^*\n]+\*\*\*|\*\*[^*\n]+\*\*|\*[^*\n]+\*)$', raw)
            if match:
                # Do not consume an escaped opening marker or half of a bold
                # opener. UTF-16 offsets match Qt even after emoji characters.
                value = inline_tokens(match[0])
                if len(value) == 1 and value[0]['style'] != 'plain':
                    start = cursor.block().position() + len(raw[:match.start()].encode('utf-16-le')) // 2
                    opening = QTextCursor(self.document())
                    opening.setPosition(start)
                    opening.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
                    if opening.charFormat().property(ESCAPED):
                        return
                    cursor.beginEditBlock()
                    cursor.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
                    kind = cursor.blockFormat().property(KIND) or 'line'
                    level = int(cursor.blockFormat().property(LEVEL) or 0)
                    cursor.insertText(value[0]['text'], self._char_format(kind, level, value[0]['style']))
                    cursor.setCharFormat(self._char_format(kind, level))
                    cursor.endEditBlock()
                    self.setTextCursor(cursor)
