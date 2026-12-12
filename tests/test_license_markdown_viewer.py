"""Real Qt rendering and the offline Software document boundary."""
import os
import base64
import struct
import tempfile
import unittest
import zlib
from contextlib import chdir
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QByteArray, QUrl, Qt
from PySide6.QtGui import QImage, QPixmap, QTextDocument, QTextTable
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget, QPlainTextEdit, QStackedWidget
from unittest.mock import patch
from chi_rho_studio import license_disclosure as disclosure
from chi_rho_studio.license_disclosure import _markdown_browser, Notice, notice_text

APP = QApplication.instance() or QApplication([])


def valid_png():
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00\xff\x00\x00'))
            + chunk(b'IEND', b''))


class LicenseMarkdownViewerTests(unittest.TestCase):
    def _viewer(self):
        parent = QWidget()
        self.addCleanup(parent.close)
        stack = QStackedWidget(parent)
        preview = QPlainTextEdit(stack)
        preview.setReadOnly(True)
        viewer = _markdown_browser(stack)
        stack.addWidget(preview)
        stack.addWidget(viewer)
        stack.resize(650, 400)
        stack.show()
        APP.processEvents()
        return stack, preview, viewer

    def _table_cell_text(self, document):
        def visit(frame):
            for item in frame:
                child = item.currentFrame()
                if isinstance(child, QTextTable):
                    return child.cellAt(1, 1).firstCursorPosition().block().text()
                if child is not None:
                    found = visit(child)
                    if found is not None:
                        return found
            return None
        return visit(document.rootFrame())

    def test_markdown_formatting_and_no_resource_or_navigation(self):
        stack, preview, viewer = self._viewer()
        # Resolve the relative PNG from the fixture directory, even when
        # Windows places the checkout and its temporary files on different drives.
        with tempfile.TemporaryDirectory() as directory, chdir(directory):
            original = Path(directory) / 'LICENSE.md'
            local_image = Path(directory) / 'local.png'
            png = valid_png()
            local_image.write_bytes(png)
            relative_image = Path(local_image.name)
            self.assertTrue(relative_image.is_file())
            relative_url = relative_image.as_posix()
            data_url = 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
            original.write_text('# Heading\n\n- One\n\n**Bold** and *italic*.\n\n'
                                '| Kind | Content |\n| --- | --- |\n'
                                f'| Table | ![Table alternative]({relative_url}) |\n\n'
                                f'![Absolute alternative]({local_image.as_uri()})\n\n'
                                '![Remote alternative](https://example.invalid/image.png)\n\n'
                                f'![Data alternative]({data_url})\n\n'
                                '[Do not navigate](https://example.invalid/target)\n\n'
                                '<img src="file:///private/image.png"><script>bad()</script>\n', encoding='utf-8')
            before = original.read_bytes()
            contents = notice_text(Notice('terms', original))
            self.assertTrue(disclosure._show_software_markdown(viewer, preview, stack, contents))
            document = viewer.document()
            self.assertIs(stack.currentWidget(), viewer)
            self.assertEqual(disclosure._markdown_image_fragments(document), [])
            self.assertIn('Table alternative', self._table_cell_text(document))
            for text in ('Heading', 'One', 'Bold', 'italic', 'Table alternative',
                         'Absolute alternative', 'Remote alternative', 'Data alternative'):
                self.assertIn(text, viewer.toPlainText())
            self.assertTrue(any(block.blockFormat().headingLevel() > 0
                                for block in self._blocks(document)))
            self.assertTrue(any(block.textList() is not None
                                for block in self._blocks(document)))
            self.assertIn('<table', document.toHtml())
            self.assertIn('font-weight', document.toHtml())
            self.assertIn('font-style', document.toHtml())
            self.assertNotIn('<img', document.toHtml())
            self.assertFalse(viewer.openLinks())
            self.assertFalse(viewer.openExternalLinks())
            viewer.document().adjustSize()
            viewer.viewport().repaint()
            APP.processEvents()
            provider_calls = []
            resource_provider = getattr(document, 'setResourceProvider', None)
            if callable(resource_provider):
                resource_provider(lambda url: provider_calls.append(url) or png)
            for url in (QUrl.fromLocalFile(str(local_image)), QUrl(relative_url),
                        QUrl('https://example.invalid/image.png'), QUrl(data_url)):
                with self.subTest(resource=url.toString()[:80]):
                    resource = document.resource(QTextDocument.ResourceType.ImageResource, url)
                    if isinstance(resource, (QImage, QPixmap)):
                        self.assertTrue(resource.isNull(), 'A referenced image was decoded')
                    elif isinstance(resource, (QByteArray, bytes)):
                        self.assertEqual(len(resource), 0, 'Image bytes were loaded')
                    else:
                        self.fail(f'Unexpected image resource type: {type(resource).__name__}')
            if callable(resource_provider):
                self.assertEqual(provider_calls, [])
            cursor = document.find('Do not navigate')
            self.assertFalse(cursor.isNull())
            cursor.setPosition(cursor.selectionStart())
            viewer.setTextCursor(cursor)
            viewer.ensureCursorVisible()
            APP.processEvents()
            QTest.mouseClick(viewer.viewport(), Qt.MouseButton.LeftButton,
                             pos=viewer.cursorRect(cursor).center())
            self.assertTrue(viewer.source().isEmpty())
            self.assertEqual(original.read_bytes(), before)

            # Each selection reparses from the original bytes into a new document.
            first = viewer.document()
            self.assertTrue(disclosure._show_software_markdown(viewer, preview, stack,
                                                               f'# Other\n\n![Next alternative]({relative_url})'))
            self.assertIsNot(viewer.document(), first)
            self.assertEqual(disclosure._markdown_image_fragments(viewer.document()), [])
            self.assertIn('Next alternative', viewer.toPlainText())
            self.assertNotIn('Absolute alternative', viewer.toPlainText())
            self.assertEqual(bytes(viewer.document().resource(
                QTextDocument.ResourceType.ImageResource,
                QUrl.fromLocalFile(str(local_image)))), b'')
            self.assertTrue(disclosure._show_software_markdown(viewer, preview, stack, contents))
            self.assertEqual(disclosure._markdown_image_fragments(viewer.document()), [])
            self.assertIn('Table alternative', self._table_cell_text(viewer.document()))
            self.assertEqual(bytes(viewer.document().resource(
                QTextDocument.ResourceType.ImageResource, QUrl(data_url))), b'')
            self.assertEqual(original.read_bytes(), before)

    def _blocks(self, document):
        block = document.begin()
        while block.isValid():
            yield block
            block = block.next()

    def test_sanitization_failure_uses_original_plain_text(self):
        stack, preview, viewer = self._viewer()
        original = '# Heading\n\n![Alt](file:///private/image.png)\n'
        with patch.object(disclosure, '_remove_markdown_images', side_effect=ValueError('forced')):
            self.assertFalse(disclosure._show_software_markdown(viewer, preview, stack, original))
        self.assertIs(stack.currentWidget(), preview)
        self.assertEqual(preview.toPlainText(), original)
        self.assertEqual(disclosure._markdown_image_fragments(viewer.document()), [])

    def test_license_text_is_returned_verbatim(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / 'COPYING.LGPLv2.1'
            contents = '  section 1\n  <literal> & raw\n'
            original.write_text(contents, encoding='utf-8')
            self.assertEqual(notice_text(Notice('terms', original)), contents)


if __name__ == '__main__':
    unittest.main()
