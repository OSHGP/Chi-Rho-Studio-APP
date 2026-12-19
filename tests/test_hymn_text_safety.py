"""Real Qt text rendering and import preservation for HTML-looking hymn data."""
import ast
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QApplication, QLabel
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.text_safety import plain_text_tooltip
from chi_rho_studio.operator_text import ElidingLabel

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
MAIN = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')

class TrackingDocument(QTextDocument):
    def __init__(self):
        super().__init__()
        self.requests = []
    def loadResource(self, kind, url):
        self.requests.append(url.toString())
        return None

class HymnTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def assert_literal_tooltip(self, original, encoded=None):
        document = TrackingDocument()
        document.setHtml(encoded if encoded is not None else plain_text_tooltip(original))
        document.documentLayout().documentSize()
        self.assertEqual(document.toPlainText(), original)
        self.assertEqual(document.requests, [])

    def test_tooltip_markup_links_and_images_are_literal_without_resource_requests(self):
        for payload in ('<img src="file:///crs-nonexistent-probe.png">',
                        '<img src="https://example.invalid/probe">',
                        '<script>alert(1)</script>', '<style>body{display:none}</style>',
                        '<a href="javascript:alert(1)">click</a>',
                        'Grace & Mercy\n<b>Verse 1</b>', '&lt;img src="probe"&gt;'):
            with self.subTest(payload=payload): self.assert_literal_tooltip(payload)
        self.assertEqual(plain_text_tooltip(''), '')

    def test_actual_hymn_tooltip_escapes_metadata_and_preserves_lines(self):
        method = next(n for n in MAIN.body if isinstance(n, ast.FunctionDef) and n.name == '_hymn_list_tooltip')
        ns = dict(plain_text_tooltip=plain_text_tooltip)
        exec(compile(ast.Module(body=[method], type_ignores=[]), '<production hymn tooltip>', 'exec'), ns)
        owner = SimpleNamespace(i18n=SimpleNamespace(tr=lambda key, fallback: fallback))
        hymn = {'title': '<b>Title</b>', 'author': '<img src="file:///probe.png">',
                'hymnal': '<style>*{color:red}</style>', 'number': '1', 'language': 'English'}
        encoded = ns['_hymn_list_tooltip'](owner, hymn)
        self.assert_literal_tooltip('<b>Title</b>\nHymnal: <style>*{color:red}</style>\nHymn #: 1\nAuthor: <img src="file:///probe.png">\nLanguage: English\nLibrary: Host', encoded)

    def test_production_hymn_details_label_uses_plain_text(self):
        method = next(n for n in MAIN.body if isinstance(n, ast.FunctionDef) and n.name == '_hymn_tab')
        start = next(i for i,n in enumerate(method.body) if isinstance(n,ast.Assign)
                     and any(isinstance(t,ast.Attribute) and t.attr=='hymn_details' for t in n.targets))
        ns = dict(QLabel=QLabel, ElidingLabel=ElidingLabel, Qt=Qt,
                  self=SimpleNamespace(i18n=SimpleNamespace(tr=lambda key, fallback: fallback)))
        # Execute the actual label construction/configuration up to layout insertion.
        exec(compile(ast.Module(body=method.body[start:start+3],type_ignores=[]), '<production hymn label>', 'exec'),ns)
        label = ns['self'].hymn_details
        label.setText('<span style="font-size:99pt">Title</span>')
        self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
        self.assert_literal_tooltip('<span style="font-size:99pt">Title</span>', label.toolTip())
        label.resize(500, 40)
        label.show()
        self.app.processEvents()
        self.assertEqual(label.text(), '<span style="font-size:99pt">Title</span>')
        label.close()

    def test_database_preserves_legitimate_and_markup_looking_lyrics(self):
        payload = '<script>alert(1)</script>\n<style>body{display:none}</style>\n![image](https://example.invalid/image)\n[click](javascript:alert(1))\nGrace & mercy < peace'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'probe.md'
            source.write_text('Title: <b>Probe</b>\nAuthor: <img src="file:///probe.png">\n\n# Verse 1\n'+payload, encoding='utf-8')
            database = HymnDatabase(Path(tmp)/'hymns.sqlite3')
            identity, created = database.import_file_deduplicated(source)
            self.assertTrue(created)
            saved = database.get(identity)
            self.assertEqual(saved['title'], '<b>Probe</b>')
            self.assertEqual(saved['sections'][0]['text'], payload)
            self.assertEqual(database.import_file_deduplicated(source), (identity, False))

if __name__ == '__main__': unittest.main()
