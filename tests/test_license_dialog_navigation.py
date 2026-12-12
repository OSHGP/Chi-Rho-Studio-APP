"""Real Qt Software links and synchronized Open folder paths."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QLabel, QListWidget,
                               QPlainTextEdit, QPushButton, QTabWidget, QTextBrowser)
from chi_rho_studio.license_disclosure import (Notice, _software_reference_index,
                                               show_licenses_and_notices)

APP = QApplication.instance() or QApplication([])


class LicenseDialogNavigationTests(unittest.TestCase):
    def _fixture(self, root):
        # Use real directory names, including angle brackets where permitted.
        special = " &amp;  O'Brien" if os.name == 'nt' else ' <b>"terms" &amp;  O\'Brien'
        root = root / ('long-source-path-' * 6 + special)
        root.mkdir()
        (root / 'LICENSE').write_text('Original MPL terms', encoding='utf-8')
        (root / 'LICENSE-SCOPE.md').write_text(
            '# Scope\n\n[LICENSE](LICENSE)\n\n'
            '[CEF terms](cef_custom_html_runtime/LICENSE-CEF.txt)\n\n'
            '[Church materials](examples/MATERIALS-PERMISSIONS.md)\n\n'
            '[Secure site](https://example.invalid/terms)\n\n'
            '[Plain web site](http://example.invalid/help)\n\n'
            '[Arbitrary](../../private.txt)\n', encoding='utf-8')
        cef = root / 'cef_custom_html_runtime/LICENSE-CEF.txt'
        cef.parent.mkdir()
        cef.write_text('Original CEF terms', encoding='utf-8')
        materials = root / 'examples/MATERIALS-PERMISSIONS.md'
        materials.parent.mkdir()
        materials.write_text(
            '# Original church materials permissions\n\n[MPL source scope](../LICENSE-SCOPE.md)\n',
            encoding='utf-8',
        )
        shared = root / 'packaging/release_licenses'
        shared.mkdir(parents=True)
        (shared / 'SHARED_DOCUMENTS.json').write_text(json.dumps({
            'schema': 1,
            'documents': [{'path': 'CEF/LICENSE-CEF.txt',
                           'source': 'cef_custom_html_runtime/LICENSE-CEF.txt',
                           'sha256': hashlib.sha256(cef.read_bytes()).hexdigest()},
                          {'path': 'examples/MATERIALS-PERMISSIONS.md',
                           'source': 'examples/MATERIALS-PERMISSIONS.md',
                           'sha256': hashlib.sha256(materials.read_bytes()).hexdigest()}],
        }), encoding='utf-8')
        (shared / 'SOURCE_AND_REPLACEMENT.md').write_text('Windows template', encoding='utf-8')
        workspace = root / 'workspace'
        package = workspace / 'component_packages/installed/cards/sample'
        package.mkdir(parents=True)
        (package / 'LICENSE.md').write_text('Original package terms', encoding='utf-8')
        return root, workspace, cef, package

    def _within_dialog(self, callback, root, workspace):
        errors = []

        def inspect():
            dialog = None
            try:
                dialog = next(w for w in APP.topLevelWidgets()
                              if isinstance(w, QDialog) and w.windowTitle() == 'Licenses & Notices')
                callback(dialog)
            except Exception as error:
                errors.append(error)
            finally:
                if dialog is not None:
                    dialog.reject()
                else:
                    for window in APP.topLevelWidgets():
                        if isinstance(window, QDialog):
                            window.reject()

        QTimer.singleShot(0, inspect)
        show_licenses_and_notices(None, root, workspace, lambda _key, fallback: fallback)
        if errors:
            raise errors[0]

    def _controls(self, dialog, index):
        page = dialog.findChild(QTabWidget).widget(index)
        return (page.findChild(QListWidget),
                page.findChild(QLabel, 'licenseFolderPath'),
                page.findChild(QPushButton, 'licenseOpenFolder'),
                page.findChild(QPushButton, 'licenseOpenFile'),
                page.findChild(QTextBrowser))

    def _click_link(self, browser, text):
        cursor = browser.document().find(text)
        self.assertFalse(cursor.isNull())
        cursor.setPosition(cursor.selectionStart())
        browser.setTextCursor(cursor)
        browser.ensureCursorVisible()
        APP.processEvents()
        QTest.mouseClick(browser.viewport(), Qt.MouseButton.LeftButton,
                         pos=browser.cursorRect(cursor).center())
        APP.processEvents()

    def _assert_folder_tooltip(self, label, folder):
        document = QTextDocument()
        document.setHtml(label.toolTip())
        self.assertEqual(document.toPlainText(), str(folder.resolve()))

    def test_registered_links_select_originals_and_block_other_navigation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, workspace, cef, _package = self._fixture(Path(temporary))
            materials = root / 'examples/MATERIALS-PERMISSIONS.md'
            opened = []

            def inspect(dialog):
                entries, label, folder_button, file_button, browser = self._controls(dialog, 0)
                self.assertIsNotNone(browser)
                self.assertEqual(entries.count(), 5)
                entries.setCurrentRow(1)  # LICENSE-SCOPE.md
                APP.processEvents()
                self._assert_folder_tooltip(label, root)
                self._click_link(browser, 'CEF terms')
                self.assertEqual(entries.currentRow(), 3)
                self.assertTrue(entries.currentItem().isSelected())
                self._assert_folder_tooltip(label, cef.parent)
                self.assertEqual(dialog.findChild(QTabWidget).widget(0).findChild(
                    QPlainTextEdit).toPlainText(), 'Original CEF terms')
                folder_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(cef.parent.resolve())))
                file_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(cef)))
                entries.setCurrentRow(1)
                self._click_link(browser, 'LICENSE')
                self.assertEqual(entries.currentRow(), 0)
                self._assert_folder_tooltip(label, root)
                entries.setCurrentRow(1)
                self._click_link(browser, 'Church materials')
                self.assertEqual(entries.currentItem().text(), 'examples/MATERIALS-PERMISSIONS.md')
                self.assertTrue(entries.currentItem().isSelected())
                self.assertIn('Original church materials permissions', browser.toPlainText())
                self._assert_folder_tooltip(label, materials.parent)
                file_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(materials)))
                folder_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(materials.parent.resolve())))
                self._click_link(browser, 'MPL source scope')
                self.assertEqual(entries.currentRow(), 1)
                self.assertTrue(entries.currentItem().isSelected())
                self.assertIn('CEF terms', browser.toPlainText())
                self._assert_folder_tooltip(label, root)
                file_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(root / 'LICENSE-SCOPE.md')))
                folder_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(root.resolve())))
                count = len(opened)
                self._click_link(browser, 'Arbitrary')
                self.assertEqual(len(opened), count)
                self.assertEqual(entries.currentRow(), 1)
                self.assertTrue(browser.source().isEmpty())
                self._assert_folder_tooltip(label, root)
                label.resize(75, label.height())
                self.assertIn('…', label.text())
                self._assert_folder_tooltip(label, root)

            with patch.object(QDesktopServices, 'openUrl', side_effect=opened.append):
                self._within_dialog(inspect, root, workspace)

    def test_only_clicked_valid_web_links_launch_the_browser(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, workspace, _cef, _package = self._fixture(Path(temporary))

            def inspect(dialog):
                entries, _label, _folder_button, _file_button, browser = self._controls(dialog, 0)
                entries.setCurrentRow(1)
                APP.processEvents()
                launch.assert_not_called()
                for title, url in (('Secure site', 'https://example.invalid/terms'),
                                   ('Plain web site', 'http://example.invalid/help')):
                    launch.reset_mock()
                    self._click_link(browser, title)
                    launch.assert_called_once_with(QUrl(url))
                    self.assertEqual(entries.currentRow(), 1)
                    self.assertTrue(browser.source().isEmpty())
                launch.reset_mock()
                # Exercise the click handler even for URLs Qt may discard while parsing Markdown.
                for url in ('file:///private.txt', 'data:text/plain,blocked',
                            'javascript:blocked', 'mailto:contact@example.invalid',
                            'ftp://example.invalid/', '//example.invalid/',
                            'https:///missing-host', 'https://[broken'):
                    with self.subTest(url=url):
                        browser.anchorClicked.emit(QUrl(url))
                        launch.assert_not_called()
                        self.assertEqual(entries.currentRow(), 1)
                        self.assertTrue(browser.source().isEmpty())

            with patch.object(QDesktopServices, 'openUrl') as launch:
                self._within_dialog(inspect, root, workspace)

    def test_package_folder_path_updates_and_clears_without_markdown(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, workspace, _cef, package = self._fixture(Path(temporary))
            opened = []

            def inspect(dialog):
                entries, label, folder_button, file_button, browser = self._controls(dialog, 1)
                self.assertIsNone(browser)
                self.assertEqual(entries.count(), 1)
                self._assert_folder_tooltip(label, package)
                self.assertTrue(folder_button.isEnabled())
                folder_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(package.resolve())))
                file_button.click()
                self.assertEqual(opened[-1], QUrl.fromLocalFile(str(package / 'LICENSE.md')))
                entries.setCurrentRow(-1)
                self.assertEqual(label.text(), '')
                self.assertEqual(label.toolTip(), '')
                self.assertFalse(folder_button.isEnabled())

            with patch.object(QDesktopServices, 'openUrl', side_effect=opened.append):
                self._within_dialog(inspect, root, workspace)

    def test_portable_cef_alias_requires_the_registered_shared_document(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / '_internal'
            root.mkdir()
            scope = root / 'LICENSE-SCOPE.md'
            scope.write_text('Scope', encoding='utf-8')
            cef = root / 'project_licenses/CEF/LICENSE-CEF.txt'
            cef.parent.mkdir(parents=True)
            cef.write_text('CEF terms', encoding='utf-8')
            other = root.parent / 'third_party_licenses/CEF/LICENSE-CEF.txt'
            other.parent.mkdir(parents=True)
            other.write_text('Different terms', encoding='utf-8')
            documents = [Notice('APP license scope', scope),
                         Notice('CEF/LICENSE-CEF.txt', cef),
                         Notice('Third-party notices / CEF/LICENSE-CEF.txt', other)]
            url = QUrl('cef_custom_html_runtime/LICENSE-CEF.txt')
            self.assertEqual(_software_reference_index(documents, documents[0], url, root), 1)
            self.assertIsNone(_software_reference_index([documents[0], documents[2]], documents[0], url, root))
            for blocked in ('file:///private/LICENSE-CEF.txt',
                            'https://example.invalid/LICENSE-CEF.txt',
                            'cef_custom_html_runtime/LICENSE-CEF.txt#section',
                            '../cef_custom_html_runtime/LICENSE-CEF.txt'):
                self.assertIsNone(_software_reference_index(documents, documents[0], QUrl(blocked), root))

    def test_portable_scope_and_church_materials_links_require_registered_targets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / '_internal'
            name = 'examples/MATERIALS-PERMISSIONS.md'
            material = root / 'project_licenses' / name
            material.parent.mkdir(parents=True)
            material.write_text('Church materials permissions', encoding='utf-8')
            scope = Notice('APP license scope', root / 'LICENSE-SCOPE.md')
            scope.path.write_text('Scope', encoding='utf-8')
            permissions = Notice(name, material)
            documents = [scope, permissions]
            url = QUrl(name)
            self.assertEqual(_software_reference_index(documents, scope, url, root), 1)
            self.assertIsNone(_software_reference_index([scope], scope, url, root))
            return_link = QUrl('../LICENSE-SCOPE.md')
            self.assertEqual(_software_reference_index(documents, permissions, return_link, root), 0)
            self.assertIsNone(_software_reference_index([permissions], permissions, return_link, root))
            self.assertIsNone(_software_reference_index(documents, scope, return_link, root))


if __name__ == '__main__':
    unittest.main()
