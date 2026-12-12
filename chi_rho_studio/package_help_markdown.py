"""Native Markdown formatting with no document resources or actionable links."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextDocument, QTextFormat
from PySide6.QtWidgets import QTextEdit


class _NoResourceDocument(QTextDocument):
    def loadResource(self, resource_type, url):
        # Never delegate to Qt's disk/resource/parent loading implementation.
        return None


def _plain_link_format(source: QTextCharFormat) -> QTextCharFormat:
    result = QTextCharFormat(source)
    result.setAnchor(False)
    result.setAnchorHref("")
    result.setAnchorNames([])
    result.setFontUnderline(False)
    result.clearForeground()
    return result


def _make_resources_and_links_text(document: QTextDocument) -> None:
    """Keep Markdown text formatting; replace images and expose link destinations."""
    edits = []
    formats = []
    block = document.begin()
    while block.isValid():
        iterator = block.begin()
        link_start = link_end = None
        link_href = link_text = ""

        def finish_link():
            if link_start is not None and link_href and link_text != link_href:
                edits.append((link_end, link_end, f" ({link_href})"))

        while not iterator.atEnd():
            fragment = iterator.fragment()
            fmt = fragment.charFormat()
            start, text = fragment.position(), fragment.text()
            end = start + fragment.length()
            href = fmt.anchorHref() if fmt.isAnchor() else ""
            if fmt.isAnchor():
                formats.append((start, end, _plain_link_format(fmt)))
            if href:
                if link_end == start and link_href == href:
                    link_end = end
                    link_text += text
                else:
                    finish_link()
                    link_start, link_end, link_href, link_text = start, end, href, text
            else:
                finish_link()
                link_start = link_end = None
                link_href = link_text = ""
            if fmt.isImageFormat():
                alt = str(fmt.property(QTextFormat.Property.ImageAltText) or "")
                source = fmt.toImageFormat().name()
                replacement = f"[{alt}] ({source})" if alt else f"[{source}]"
                for offset, char in enumerate(text):
                    if char == "\ufffc":
                        edits.append((start + offset, start + offset + 1, replacement))
            iterator += 1
        finish_link()
        block = block.next()

    # Never mutate a QTextBlock fragment while its iterator is in use: Qt may
    # merge/split adjacent runs and invalidate that iterator.
    for start, end, fmt in formats:
        cursor = QTextCursor(document)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.setCharFormat(fmt)

    # Apply from the end so original document positions remain valid.
    for start, end, replacement in sorted(edits, reverse=True):
        cursor = QTextCursor(document)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(replacement, QTextCharFormat())


class PackageHelpText(QTextEdit):
    """Read-only text formatting, not a browser or a package HTML renderer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setAcceptDrops(False)
        self.setTabChangesFocus(True)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self._help_document = _NoResourceDocument(self)
        document = self._help_document
        document.setDefaultFont(self.font())
        document.setDocumentMargin(12)
        document.setUndoRedoEnabled(False)
        self.setDocument(document)

    def loadResource(self, resource_type, url):
        return None

    def createMimeDataFromSelection(self):
        # Keep Qt's native MIME object/ownership, but remove rich clipboard data.
        data = super().createMimeDataFromSelection()
        text = data.text()
        data.clear()
        data.setText(text)
        return data

    def set_package_text(self, text: str, *, markdown: bool) -> None:
        document = self.document()
        if not markdown:
            self.setPlainText(text)
            return
        document.setLayoutEnabled(False)
        try:
            document.setMarkdown(
                text,
                QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                | QTextDocument.MarkdownFeature.MarkdownNoHTML,
            )
            _make_resources_and_links_text(document)
        finally:
            document.setLayoutEnabled(True)
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.setTextCursor(cursor)
