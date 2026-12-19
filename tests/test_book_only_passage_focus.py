"""Regression: typed book/chapter shorthand follows the dropdowns on focus loss."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.bible_selection import explicit_chapter_reference

try:
    from PySide6.QtCore import QEvent, QModelIndex, QStringListModel, Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QComboBox, QCompleter
except ImportError:
    QApplication = None

if QApplication is not None:
    from chi_rho_studio.main_window import MainWindow, _BibleBookCompleter, _PassageReferenceLineEdit


@unittest.skipIf(QApplication is None, "PySide6 not installed")
class BookOnlyPassageFocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        existing = QApplication.instance()
        if existing is not None and not isinstance(existing, QApplication):
            raise unittest.SkipTest("An earlier test owns a non-GUI QCoreApplication")
        cls.app = existing or QApplication([])

    def setUp(self):
        class Operator:
            _syncing_passage_controls = False
            _updating_selectors = False
            _available_books = MainWindow._available_books
            _select_book_name = MainWindow._select_book_name
            _book_changed = MainWindow._book_changed
            _chapter_changed = MainWindow._chapter_changed
            _end_chapter_changed = MainWindow._end_chapter_changed
            _start_changed = MainWindow._start_changed
            _end_changed = MainWindow._end_changed
            _sync_reference_from_selectors = MainWindow._sync_reference_from_selectors
            _quick_reference_text_changed = MainWindow._quick_reference_text_changed
            _complete_passage_reference = MainWindow._complete_passage_reference
            _sync_passage_item_selectors = MainWindow._sync_passage_item_selectors
            _sync_detailed_selector = MainWindow._sync_detailed_selector
            _smart_reference_enter = MainWindow._smart_reference_enter
            _book_completion_selected = MainWindow._book_completion_selected
            _passage_from_reference = MainWindow._passage_from_reference
            display_mode = "single"

            def _is_guest_plan(self):
                return False

            def _capture_parallel_options(self, item):
                pass
            _set_combo_data = staticmethod(MainWindow._set_combo_data)

            def _current_bible_selection(self):
                return "local", self.database, self.translation_id, "TEST"

            def _refresh_parallel_book_notice(self):
                pass

        from types import SimpleNamespace
        from unittest.mock import Mock
        w = Operator()
        w.i18n = SimpleNamespace(tr=lambda key, fallback, **values: fallback.format(**values))
        w.statusBar = Mock()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        w.database = BibleDatabase(Path(folder.name) / "bible.sqlite")
        w.translation_id = w.database.replace_translation(
            {"abbreviation": "TEST", "name": "Test Bible"},
            [
                (code, name, order, chapter, verse, str(verse), "Test verse", 0)
                for order, (code, name, chapters) in enumerate((
                    ("GEN", "Genesis", (1, 2)),
                    ("PSA", "Psalms", (1, 2, 5)),
                    ("PRO", "Proverbs", (1, 2)),
                    ("JUD", "Jude", (2, 3)),
                ), start=1)
                for chapter in chapters
                for verse in (range(3, 5) if code == "JUD" else
                              range(1, 13) if code == "PSA" and chapter == 5
                              else range(1, 3))
            ],
        )
        w.reference_search = _PassageReferenceLineEdit()
        w.book_combo, w.chapter_combo, w.start_combo = (QComboBox() for _ in range(3))
        w.end_chapter_combo, w.end_combo = QComboBox(), QComboBox()
        for code, name in (("GEN", "Genesis"), ("PSA", "Psalms"), ("PRO", "Proverbs"), ("JUD", "Jude")):
            w.book_combo.addItem(name, code)
        for combo, handler in (
            (w.book_combo, w._book_changed),
            (w.chapter_combo, w._chapter_changed),
            (w.start_combo, w._start_changed),
            (w.end_chapter_combo, w._end_chapter_changed),
            (w.end_combo, w._end_changed),
        ):
            combo.currentIndexChanged.connect(handler)
        w.reference_search.textChanged.connect(w._quick_reference_text_changed)
        w.reference_search.focus_left.connect(w._complete_passage_reference)
        w._book_changed()
        self.w = w

    def leave(self, reason=Qt.FocusReason.MouseFocusReason if QApplication is not None else None):
        event = QFocusEvent(QEvent.Type.FocusOut, reason)
        QApplication.sendEvent(self.w.reference_search, event)

    def test_typed_book_then_already_selected_chapter_one(self):
        w = self.w
        w.reference_search.setText("Psalms ")
        self.assertEqual(w.chapter_combo.currentData(), 1)
        self.assertEqual(w.reference_search.text(), "Psalms ")
        self.leave()
        self.assertEqual(w.reference_search.text(), "Psalms 1:1")
        w.chapter_combo.setCurrentIndex(0)  # same index, no signal emitted
        self.assertEqual(w.reference_search.text(), "Psalms 1:1")

    def test_existing_book_resets_to_first_chapter_and_verse(self):
        w = self.w
        w.chapter_combo.setCurrentIndex(1)
        self.assertEqual(w.reference_search.text(), "Genesis 2:1")
        w.reference_search.setText("Genesis")
        self.leave()
        self.assertEqual(w.reference_search.text(), "Genesis 1:1")
        self.assertEqual(w.chapter_combo.currentData(), 1)
        self.assertEqual(w.start_combo.currentData(), 1)

    def test_actual_first_available_chapter_and_verse(self):
        w = self.w
        w.reference_search.setText("Jude")
        self.leave()
        self.assertEqual(w.reference_search.text(), "Jude 2:3")

    def test_explicit_or_unresolved_input_stays_untouched(self):
        w = self.w
        for reference in ("Genesis 99", "Genesis 1:2", "Genesis 1:",
                          "Genesis 1:1-2", "P", "not-a-book", ""):
            with self.subTest(reference=reference):
                # Isolate the focus-exit behavior from ordinary typing and DB
                # validation of ranges, which already have separate tests.
                w._syncing_passage_controls = True
                w.reference_search.setText(reference)
                w._syncing_passage_controls = False
                self.leave()
                self.assertEqual(w.reference_search.text(), reference)

    def test_chapter_only_focus_exit_selects_full_chapter(self):
        w = self.w
        w.reference_search.setText("Psalms 5")
        self.assertEqual(w.reference_search.text(), "Psalms 5")
        self.leave()
        self.assertEqual(w.reference_search.text(), "Psalms 5:1-12")
        self.assertEqual(w.chapter_combo.currentData(), 5)
        self.assertEqual(w.start_combo.currentData(), 1)
        self.assertEqual(w.end_chapter_combo.currentData(), 5)
        self.assertEqual(w.end_combo.currentData(), 12)
        # The already-selected chapter stays correct, and choosing end verse
        # one narrows the explicit full-chapter range to the first verse.
        w.chapter_combo.setCurrentIndex(w.chapter_combo.currentIndex())
        self.assertEqual(w.reference_search.text(), "Psalms 5:1-12")
        w.end_combo.setCurrentIndex(0)
        self.assertEqual(w.reference_search.text(), "Psalms 5:1")

    def test_chapter_only_same_chapter_restores_full_range(self):
        w = self.w
        w.reference_search.setText("Psalms 5")
        self.leave()
        w.end_combo.setCurrentIndex(0)
        w.reference_search.setText("Psalms 5")
        self.leave()
        self.assertEqual(w.reference_search.text(), "Psalms 5:1-12")
        self.assertEqual(w.end_combo.currentData(), 12)

    def test_chapter_only_uses_actual_first_and_last_verse(self):
        w = self.w
        w.reference_search.setText("Jude 2")
        self.leave()
        self.assertEqual(w.reference_search.text(), "Jude 2:3-4")

    def test_enter_and_focus_then_add_store_identical_explicit_range(self):
        w = self.w
        added = []
        w.quick_add_next = lambda: added.append(w._passage_from_reference())
        w.reference_search.setText("Psalms 5")
        w._smart_reference_enter()
        self.assertEqual(w.reference_search.text(), "Psalms 5:1-12")
        w.reference_search.setText("Psalms 5")
        self.leave()
        w.quick_add_next()
        self.assertEqual(added[0], added[1])
        self.assertEqual(added[0]["reference"], "Psalms 5:1-12")
        self.assertEqual(added[0]["verse_selection"]["kind"], "numeric_range")
        self.assertEqual(len(added[0]["verses"]), 12)

    def test_book_only_enter_completes_for_continued_typing(self):
        w = self.w
        added = []
        w.quick_add_next = lambda: added.append(w._passage_from_reference())
        w.reference_search.setText("Ps")
        w._smart_reference_enter()
        self.assertEqual(w.reference_search.text(), "Psalms ")
        self.assertEqual(w.reference_search.cursorPosition(), len("Psalms "))
        self.assertFalse(added)
        w.reference_search.insert("5")
        w._smart_reference_enter()
        self.assertEqual(added[0]["reference"], "Psalms 5:1-12")

    def _show_book_popup(self, prefix):
        w = self.w
        line = w.reference_search
        w.quick_add_next = lambda: self.fail("Book completion must not queue a passage")
        line.returnPressed.connect(w._smart_reference_enter)
        model = QStringListModel(list(w._available_books().values()), line)
        completer = _BibleBookCompleter(model, line)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        line.setCompleter(completer)
        completer.activated[str].connect(w._book_completion_selected)
        completer.book_accepted.connect(w._book_completion_selected)
        line.show()
        self.addCleanup(line.close)
        line.setFocus()
        line.setText(prefix)
        completer.setCompletionPrefix(prefix)
        completer.complete()
        self.app.processEvents()
        self.assertTrue(completer.popup().isVisible())
        return completer

    def test_popup_enter_defaults_to_first_suggestion(self):
        completer = self._show_book_popup("p")
        popup = completer.popup()
        self.assertEqual(popup.model().rowCount(), 2)
        popup.setCurrentIndex(QModelIndex())
        QTest.keyClick(popup, Qt.Key.Key_Return)
        self.assertEqual(self.w.reference_search.text(), "Psalms ")
        self.assertFalse(popup.isVisible())

    def test_popup_enter_honors_selected_suggestion(self):
        completer = self._show_book_popup("p")
        popup = completer.popup()
        popup.setCurrentIndex(popup.model().index(1, 0))
        QTest.keyClick(popup, Qt.Key.Key_Return)
        self.assertEqual(self.w.reference_search.text(), "Proverbs ")
        self.assertFalse(popup.isVisible())

    def test_popup_enter_with_single_suggestion(self):
        completer = self._show_book_popup("ps")
        popup = completer.popup()
        self.assertEqual(popup.model().rowCount(), 1)
        QTest.keyClick(popup, Qt.Key.Key_Enter)
        self.assertEqual(self.w.reference_search.text(), "Psalms ")
        self.assertFalse(popup.isVisible())

    def test_direct_action_completes_book_only(self):
        self.w.reference_search.setText("Psalms")
        item = self.w._passage_from_reference()
        self.assertEqual(item["reference"], "Psalms 1:1")
        self.assertEqual(len(item["verses"]), 1)

    def test_explicit_action_preserves_range(self):
        self.w.reference_search.setText("Psalms 5:3-7")
        item = self.w._passage_from_reference()
        self.assertEqual(item["reference"], "Psalms 5:3-7")
        self.assertEqual(len(item["verses"]), 5)

    def test_queue_label_uses_saved_whole_chapter_extent(self):
        from types import SimpleNamespace
        from copy import deepcopy
        w = self.w
        w.i18n = SimpleNamespace(tr=lambda key, fallback: fallback)
        old = w.database.select_passage(w.translation_id, "PSA", "5")
        before = deepcopy(old)
        self.assertEqual(MainWindow._queue_label(w, old), "[Bible] Psalms 5:1-12")
        self.assertEqual(old, before)

    def test_completion_popup_and_window_deactivation_do_not_finish(self):
        w = self.w
        w.reference_search.setText("Psalms ")
        for reason in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            self.leave(reason)
            self.assertEqual(w.reference_search.text(), "Psalms ")
        self.leave(Qt.FocusReason.TabFocusReason)
        self.assertEqual(w.reference_search.text(), "Psalms 1:1")


class LegacyWholeChapterReferenceTests(unittest.TestCase):
    def test_snapshot_reference_needs_no_installed_bible(self):
        from copy import deepcopy
        item = {
            "reference": "Psalms 5", "verse_selection": {"kind": "whole_chapter", "start": {"chapter": 5}},
            "verses": [{"book_name": "Psalms", "chapter": 5, "verse": n, "verse_label": str(n)}
                       for n in range(1, 13)],
        }
        before = deepcopy(item)
        self.assertEqual(explicit_chapter_reference(item), "Psalms 5:1-12")
        self.assertEqual(item, before)
        item["verse_selection"] = {"kind": "numeric_point", "start": {"chapter": 5, "number": 1}}
        self.assertEqual(explicit_chapter_reference(item), "Psalms 5")

    def test_database_round_trip_keeps_all_snapshot_rows(self):
        with TemporaryDirectory() as folder:
            db = BibleDatabase(Path(folder) / "bible.sqlite")
            translation = db.replace_translation(
                {"abbreviation": "TEST", "name": "Test Bible"},
                [("PSA", "Psalms", 1, 5, n, str(n), f"Verse {n}", 0)
                 for n in range(1, 13)],
            )
            old = db.select_passage(translation, "PSA", "5")
            reference = explicit_chapter_reference(old)
            new = db.select_passage(translation, "PSA", reference.split(" ", 1)[1])
            self.assertEqual(new["reference"], "Psalms 5:1-12")
            self.assertEqual(new["verses"], old["verses"])
            self.assertEqual(new["verse_selection"]["kind"], "numeric_range")

    def test_exact_source_order_not_numeric_min_max(self):
        item = {
            "reference": "Esther 10", "verse_selection": {"kind": "whole_chapter", "start": {"chapter": 10}},
            "verses": [
                {"book_name": "Esther", "chapter": 10, "verse": n, "verse_label": label}
                for n, label in ((13, "13a"), (14, "14"), (1, "1"))
            ],
        }
        self.assertEqual(explicit_chapter_reference(item), "Esther 10:[13a]-[1]")
        item["verses"] = []
        self.assertEqual(explicit_chapter_reference(item), "Esther 10")


if __name__ == "__main__":
    unittest.main()
