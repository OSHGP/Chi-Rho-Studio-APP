"""Behavioral checks for library review and partial-canon preview selection.

Run directly with Python; these database/basis tests do not launch Qt or CEF.
"""
import ast
from contextlib import closing
import json
import importlib.util
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load_functions(relative, names, *, class_name=None, extra=None):
    tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
    body = tree.body
    if class_name:
        body = next(node.body for node in body
                    if isinstance(node, ast.ClassDef) and node.name == class_name)
    selected = [node for node in body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(selected) == len(names)
    namespace = {"json": json, "closing": closing, **(extra or {})}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(ROOT / relative), "exec"), namespace)
    return namespace


FUNCTIONS = load_functions("chi_rho_studio/card_sizing.py",
    {"card_sizing_basis_matches", "adopt_card_sizing_coverage"})
match = FUNCTIONS["card_sizing_basis_matches"]
adopt = FUNCTIONS["adopt_card_sizing_coverage"]


def basis(library="original", layout=120, line_width=0, *, coverage=True, pending=False, **fields):
    style = {"card_width": 82, "font_size": 50, "line_spacing": 115,
             "card_position": "center", "card_fill_edge": False,
             "parallel_enabled": False, "parallel_layout": "side_by_side", **fields}
    measurement = {"pending": True} if pending else (
        {"requirements": {"layout": layout, "line_width": line_width}} if coverage else None)
    return json.dumps(["content-layout-v3", library, "bible", style, "Sans Serif", measurement])


class LibraryReviewTests(unittest.TestCase):
    def test_shorter_and_equal_imports_stay_current(self):
        for value in (0, 90, 120):
            self.assertTrue(match(basis(), basis("imported", layout=value)))

    def test_longer_layout_requires_review(self):
        self.assertFalse(match(basis(), basis("imported", layout=121)))

    def test_wider_hymn_line_requires_review(self):
        self.assertFalse(match(basis(line_width=400), basis("imported", line_width=401)))
        self.assertTrue(match(basis(line_width=400), basis("imported", line_width=300)))

    def test_safe_import_keeps_original_coverage(self):
        saved = adopt(basis(), basis("short-import", layout=80))
        self.assertEqual(json.loads(saved)[1], "short-import")
        self.assertEqual(json.loads(saved)[5]["requirements"]["layout"], 120)
        self.assertTrue(match(saved, basis("later-import", layout=110)))
        self.assertFalse(match(saved, basis("later-import", layout=130)))

    def test_removal_does_not_shrink_saved_coverage(self):
        saved = adopt(basis(), basis("removed", layout=50))
        self.assertEqual(json.loads(saved)[5]["requirements"]["layout"], 120)

    def test_real_typography_and_geometry_changes_still_require_review(self):
        for field, value in (("font_size", 52), ("line_spacing", 120), ("card_width", 75)):
            with self.subTest(field=field):
                self.assertFalse(match(basis(), basis("short-import", layout=80, **{field: value})))
        self.assertFalse(match(basis(), basis("short-import", layout=80,
            card_position="top", card_fill_edge=True)))

    def test_plain_position_change_remains_current(self):
        self.assertTrue(match(basis(), basis("imported", layout=90, card_position="top")))

    def test_pending_comparison_does_not_raise_a_premature_warning(self):
        self.assertTrue(match(basis(), basis("imported", pending=True)))
        self.assertEqual(adopt(basis(), basis("imported", pending=True)), basis())

    def test_legacy_result_gets_baseline_without_resizing(self):
        saved = adopt(basis(coverage=False), basis())
        self.assertIn("requirements", json.loads(saved)[5])
        self.assertTrue(match(saved, basis("imported", layout=90)))
        self.assertFalse(match(basis(coverage=False), basis("imported", layout=90)))

    def test_malformed_saved_measurement_is_rejected(self):
        broken = json.loads(basis())
        broken[5] = {"requirements": {}}
        self.assertFalse(match(json.dumps(broken), basis("imported")))
        self.assertFalse(match("not JSON", basis()))


class PreviewPassageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse((ROOT / "chi_rho_studio/database.py").read_text(encoding="utf-8"))
        database_class = next(node.name for node in tree.body if isinstance(node, ast.ClassDef)
            and any(isinstance(method, ast.FunctionDef) and method.name == "preview_passage" for method in node.body))
        function = load_functions("chi_rho_studio/database.py", {"preview_passage"},
            class_name=database_class)["preview_passage"]
        cls.preview_passage = function

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "library.sqlite"
        with closing(self.connect()) as connection, connection:
            connection.executescript("""
                CREATE TABLE translations (id INTEGER PRIMARY KEY, abbreviation TEXT,
                    name TEXT, language TEXT, language_code TEXT, direction TEXT, is_demo INTEGER);
                CREATE TABLE verses (id INTEGER PRIMARY KEY, translation_id INTEGER,
                    book_code TEXT, book_name TEXT, book_order INTEGER, chapter INTEGER,
                    verse INTEGER, verse_label TEXT, text TEXT, paragraph_start INTEGER);
            """)
            connection.executemany("INSERT INTO translations VALUES (?, ?, ?, ?, ?, ?, ?)", [
                (1, "NT", "NT test", "English", "en", "ltr", 0),
                (2, "OTHER", "Other canon", "Russian", "ru", "ltr", 0)])
            connection.executemany("INSERT INTO verses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                (1, 1, "JHN", "John", 1, 1, 1, "1", "Short example", 0),
                (2, 1, "JHN", "John", 1, 1, 2, "2", "A longer installed example for the New Testament test", 0),
                (3, 2, "CUSTOM", "Custom book", 1, 4, 3, "3", "A verse outside the standard canon", 0)])

    def tearDown(self):
        self.directory.cleanup()

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def test_new_testament_only_uses_available_longest_verse(self):
        result = self.preview_passage("NT", longest=True)
        self.assertEqual(result["reference"], "John 1:2")
        self.assertEqual(len(result["verses"]), 1)

    def test_other_canon_keeps_its_own_names_and_translation(self):
        result = self.preview_passage("OTHER", longest=True)
        self.assertEqual(result["reference"], "Custom book 4:3")
        self.assertEqual(result["translation"], "OTHER")

    def test_layout_ranked_verse_stays_within_selected_translation(self):
        result = self.preview_passage("NT", longest=True, longest_verse_id=1)
        self.assertEqual(result["reference"], "John 1:1")
        self.assertIsNone(self.preview_passage("NT", longest=True, longest_verse_id=3))

    def test_sample_and_legacy_esther_behavior_remain_available(self):
        self.assertEqual(len(self.preview_passage("NT")["verses"]), 2)
        self.assertIsNone(self.preview_passage("NT", esther=True))


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Qt ranking requires the CRS PySide6 environment")
class QtRankingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtGui import QGuiApplication, QFont, QFontMetricsF, QTextBlockFormat, QTextCursor, QTextDocument
        cls.application = QGuiApplication.instance() or QGuiApplication([])
        cls.scan = staticmethod(load_functions("chi_rho_studio/card_sizing.py", {"_scan_sample"}, extra={
            "QFont": QFont, "QFontMetricsF": QFontMetricsF, "QTextBlockFormat": QTextBlockFormat,
            "QTextCursor": QTextCursor, "QTextDocument": QTextDocument})["_scan_sample"])

    def setUp(self):
        self.fixture = PreviewPassageTests("test_new_testament_only_uses_available_longest_verse")
        self.fixture.setUp()

    def tearDown(self):
        self.fixture.tearDown()

    def complete(self, scan):
        while True:
            try:
                next(scan)
            except StopIteration as completed:
                return completed.value

    def test_bible_ranking_respects_selected_translation(self):
        with closing(self.fixture.connect()) as connection, connection:
            connection.execute("UPDATE verses SET text = ? WHERE id = 2", ("New Testament line " * 60,))
            connection.execute("UPDATE verses SET text = ? WHERE id = 3", ("Other language " * 200,))
        result = self.complete(self.scan((self.fixture,), "bible",
            ("bible", 82, 50, 115, "Sans Serif", False), translation_id=1))
        self.assertEqual(result["verse"]["id"], 2)
        self.assertGreater(result["requirements"]["layout"], 0)

    def test_hymn_width_uses_widest_original_line_not_character_count(self):
        with closing(self.fixture.connect()) as connection, connection:
            connection.execute("CREATE TABLE hymn_sections (hymn_id INTEGER, position INTEGER, text TEXT)")
            connection.executemany("INSERT INTO hymn_sections VALUES (?, ?, ?)", [
                (1, 1, "i" * 150), (2, 1, "W" * 100), (3, 1, "i\n" * 60)])
        result = self.complete(self.scan((self.fixture,), "hymn",
            ("hymn", 100, 50, 115, "Sans Serif", False, "width", 78)))
        self.assertEqual(result["preview_section"]["hymn_id"], 2)
        self.assertEqual(result["longest_line"], "W" * 100)


if __name__ == "__main__":
    unittest.main()
