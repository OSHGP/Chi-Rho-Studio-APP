"""Restricted Markdown formatting uses Qt text layout, never a web view."""
from __future__ import annotations
import importlib
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor, QTextDocument, QTextFormat
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType('_package_markdown_test_crs')
pkg.__path__ = [str(ROOT / 'chi_rho_studio')]
sys.modules[pkg.__name__] = pkg
api = importlib.import_module(pkg.__name__ + '.package_help_markdown')


def fragments(document):
    block = document.begin()
    while block.isValid():
        iterator = block.begin()
        while not iterator.atEnd():
            yield iterator.fragment()
            iterator += 1
        block = block.next()


class MarkdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.widget = api.PackageHelpText()
        self.widget.resize(680, 560)

    def tearDown(self):
        self.widget.close()
        self.widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def render(self, text, markdown=True):
        self.widget.set_package_text(text, markdown=markdown)
        self.widget.show()
        self.app.processEvents()
        # Force layout/paint with no opportunity for a deferred image load.
        self.widget.grab()
        return self.widget.document()

    def assert_no_actions_or_images(self, document):
        for fragment in fragments(document):
            self.assertFalse(fragment.charFormat().isAnchor())
            self.assertEqual(fragment.charFormat().anchorHref(), '')
            self.assertFalse(fragment.charFormat().isImageFormat())
        self.assertNotIn('\ufffc', document.toPlainText())

    def test_headings_emphasis_lists_code_and_table_format(self):
        document = self.render('# Heading\n\n**Bold** and *italic* with `code`.\n\n- First\n- Second\n\n| Name | Size |\n|---|---|\n| Large | 30 |')
        self.assertEqual(document.firstBlock().blockFormat().headingLevel(), 1)
        self.assertTrue(any(f.text() == 'Bold' and f.charFormat().fontWeight() >= 700 for f in fragments(document)))
        self.assertTrue(any(f.text() == 'italic' and f.charFormat().fontItalic() for f in fragments(document)))
        self.assertTrue(any(f.text() == 'code' and f.charFormat().fontFixedPitch() for f in fragments(document)))
        self.assertIsNotNone(document.find('First').block().textList())
        table = document.find('Large').currentTable()
        self.assertIsNotNone(table)
        self.assertEqual(table.columns(), 2)
        self.assertEqual(table.rows(), 2)
        self.assert_no_actions_or_images(document)

    def test_link_destinations_visible_once_and_copy_is_plain_text(self):
        document = self.render('[Site **bold**](https://example.org/path?q=1)\n\n<https://example.org>\n\n[Relative](MUSIC_CONTROLS.md)')
        plain = document.toPlainText()
        self.assertIn('Site bold (https://example.org/path?q=1)', plain)
        self.assertIn('Relative (MUSIC_CONTROLS.md)', plain)
        self.assertNotIn('https://example.org (https://example.org)', plain)
        self.assert_no_actions_or_images(document)
        self.widget.selectAll()
        mime = self.widget.createMimeDataFromSelection()
        self.assertEqual(mime.formats(), ['text/plain'])
        self.assertEqual(mime.text(), plain)
        self.widget.copy()
        self.assertEqual(QApplication.clipboard().mimeData().formats(), ["text/plain"])
        self.assertEqual(QApplication.clipboard().text(), plain)

    def test_images_become_text_and_all_resource_requests_are_denied(self):
        source = '![Remote](https://example.invalid/image.png)\n\n![Local](file:///no-such-file.png)\n\n![Inline](data:image/png;base64,AAAA)\n\n[![Linked](relative.png)](https://example.org)'
        document = self.render(source)
        plain = document.toPlainText()
        for name in ['Remote', 'Local', 'Inline', 'Linked']:
            self.assertIn(name, plain)
        for url in ['https://example.invalid/image.png', 'file:///no-such-file.png', 'data:image/png;base64,AAAA', 'relative.png']:
            self.assertIn(url, plain)
            self.assertIsNone(document.resource(QTextDocument.ResourceType.ImageResource, QUrl(url)))
            self.assertIsNone(self.widget.loadResource(QTextDocument.ResourceType.ImageResource, QUrl(url)))
        self.assert_no_actions_or_images(document)

    def test_raw_html_css_script_and_iframe_are_literal(self):
        raw = '<script>alert(1)</script>\n\n<style>body{color:red}</style>\n\n<img src="file:///secret.png">\n\n<iframe src="https://example.org"></iframe>\n\n<a href="https://example.org">raw link</a>'
        document = self.render(raw)
        plain = document.toPlainText()
        for text in ['<script>alert(1)</script>', '<style>body{color:red}</style>', '<img src="file:///secret.png">', '<iframe', '<a href=']:
            self.assertIn(text, plain)
        self.assert_no_actions_or_images(document)

    def test_inactive_links_mouse_keyboard_and_context_menu(self):
        document = self.render('[Link](https://example.org)')
        flags = self.widget.textInteractionFlags()
        self.assertFalse(flags & Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.assertFalse(flags & Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        with patch.object(QDesktopServices, 'openUrl', side_effect=AssertionError('must not open')) as opener:
            cursor = document.find('Link')
            self.widget.setTextCursor(cursor)
            point = self.widget.cursorRect(cursor).center()
            QTest.mouseClick(self.widget.viewport(), Qt.MouseButton.LeftButton, pos=point)
            QTest.keyClick(self.widget, Qt.Key.Key_Return)
            self.app.processEvents()
            self.assertFalse(opener.called)
        self.assert_no_actions_or_images(document)

    def test_code_and_text_readme_remain_literal_and_replacement_clears_old_content(self):
        code = '```html\n[link](https://example.org)\n<img src="file:///x">\n```'
        document = self.render(code)
        self.assertIn('[link](https://example.org)', document.toPlainText())
        self.assertIn('<img src="file:///x">', document.toPlainText())
        literal = '# Heading\n[link](file:///x)\n![image](data:image/png;base64,AA)'
        document = self.render(literal, markdown=False)
        self.assertEqual(document.toPlainText(), literal)
        self.assertEqual(document.firstBlock().blockFormat().headingLevel(), 0)
        self.assert_no_actions_or_images(document)
        document = self.render('# Replacement')
        self.assertEqual(document.toPlainText(), 'Replacement')
        self.assertEqual(document.firstBlock().blockFormat().headingLevel(), 1)

    def test_unicode_multiple_images_and_adjacent_links(self):
        document = self.render('🌿 [Ü **nicode**](https://example.org/ü) ![一](one.png)![二](two.png) [A](first.md)[B](second.md)')
        plain = document.toPlainText()
        for text in ['Ü nicode (https://example.org/ü)', '[一] (one.png)', '[二] (two.png)', 'A (first.md)', 'B (second.md)']:
            self.assertIn(text, plain)
        self.assert_no_actions_or_images(document)


if __name__ == '__main__':
    unittest.main()
