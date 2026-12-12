"""Exercise localized Bible reference errors at their operator entry points."""

import json
import tempfile
import unittest
from pathlib import Path
from string import Formatter
from types import SimpleNamespace
from unittest.mock import Mock, patch

from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.reference_parser import ReferenceParseError


LOCALES = Path(__file__).resolve().parents[1] / "locales"
REPORTED_REFERENCE = "1 Samuel 1asdasd:"
TECHNICAL_DETAIL = 'Diagnostic "{book}" at C:\\bibles\\test\n\nAdditional detail.'


class BibleReferenceErrorLocalizationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.db = BibleDatabase(self.root / "bibles.sqlite")
        self.translation = self.db.replace_translation(
            {"abbreviation": "TEST", "name": "Test Bible"},
            [
                ("1SA", "1 Samuel", 9, chapter, verse, str(verse), "Test verse", 0)
                for chapter in (1, 2)
                for verse in (1, 2, 3)
            ],
        )

    def operator(self, locale, reference=REPORTED_REFERENCE):
        owner = SimpleNamespace(
            i18n=TranslationManager(LOCALES, locale),
            db=self.db,
            default_bible="TEST",
            parallel_layout="stacked",
            _effective_original_text_sources=("WLC", "TR"),
            display_mode="single",
            queue=[{"reference": "Existing queue item"}],
            reference_search=Mock(text=Mock(return_value=reference)),
            book_combo=SimpleNamespace(currentData=lambda: "1SA"),
            _available_books=lambda: ["1 Samuel"],
            _active_selection_type=lambda: "bible",
            _current_bible_selection=lambda: ("host", self.db, self.translation, "TEST"),
            _select_book_name=Mock(return_value=True),
            _sync_detailed_selector=Mock(),
            _syncing_passage_controls=False,
            _updating_selectors=False,
            statusBar=Mock(),
            _show_item=Mock(),
            _replace_selected_queue_item=Mock(),
            _save_session=Mock(),
            workspace=SimpleNamespace(paths=SimpleNamespace(service_plans=self.root)),
            _dialog_initial_path=Mock(return_value=str(self.root)),
            _remember_dialog_selection=Mock(),
            _show_scrollable_message=Mock(),
        )
        owner._passage_from_reference = MainWindow._passage_from_reference.__get__(owner)
        owner._prepared_item = MainWindow._prepared_item.__get__(owner)
        return owner

    def assert_queue_and_live_untouched(self, owner):
        self.assertEqual(owner.queue, [{"reference": "Existing queue item"}])
        owner._save_session.assert_not_called()
        owner._show_item.assert_not_called()
        owner._replace_selected_queue_item.assert_not_called()

    def test_all_passage_warning_actions_localize_the_parser_error(self):
        actions = (
            MainWindow.quick_live, MainWindow.quick_add_next, MainWindow.quick_add_end,
            MainWindow.quick_update_selected, MainWindow._update_and_take_prepared_selection,
        )
        for locale, title, message in (
            ("en-US", "Passage", 'No Bible book matches "1 Samuel 1asdasd:".'),
            ("ru-RU", "Отрывок", "Книга Библии, соответствующая «1 Samuel 1asdasd:», не найдена."),
        ):
            for action in actions:
                with self.subTest(locale=locale, action=action.__name__):
                    owner = self.operator(locale)
                    with patch("chi_rho_studio.main_window.QMessageBox.warning") as warning:
                        action(owner)
                    warning.assert_called_once_with(owner, title, message)
                    self.assert_queue_and_live_untouched(owner)

    def test_enter_localizes_status_and_preserves_literal_reference_characters(self):
        reference = r'Bad "{book}" C:\bibles\missing:'
        for locale, expected in (
            ("en-US", f'No Bible book matches "{reference}".'),
            ("ru-RU", f"Книга Библии, соответствующая «{reference}», не найдена."),
        ):
            with self.subTest(locale=locale):
                owner = self.operator(locale, reference)
                MainWindow._smart_reference_enter(owner)
                owner.statusBar.return_value.showMessage.assert_called_once_with(expected, 4000)
                owner.reference_search.setText.assert_not_called()
                self.assert_queue_and_live_untouched(owner)

    def test_partial_input_remains_silent(self):
        owner = self.operator("ru-RU")
        with patch("chi_rho_studio.main_window.QMessageBox.warning") as warning:
            MainWindow._quick_reference_text_changed(owner, "unrecognized partial input")
        warning.assert_not_called()
        owner.statusBar.assert_not_called()
        owner._select_book_name.assert_not_called()

    def test_range_warnings_localize_with_actual_database_validation(self):
        for reference, english, russian in (
            ("1 Samuel 1:2-3:1", "Chapter 3 is not available in this translation.",
             "Глава 3 недоступна в этом переводе."),
            ("1 Samuel 1:99", "Verse 99 is not available in chapter 1.",
             "Стих 99 недоступен в главе 1."),
            ("1 Samuel 1:3-2", "The ending verse cannot be before the starting verse.",
             "Конечный стих не может быть раньше начального."),
        ):
            for locale, title, message in (("en-US", "Passage", english), ("ru-RU", "Отрывок", russian)):
                with self.subTest(reference=reference, locale=locale):
                    owner = self.operator(locale, reference)
                    with patch("chi_rho_studio.main_window.QMessageBox.warning") as warning:
                        MainWindow.quick_add_next(owner)
                    warning.assert_called_once_with(owner, title, message)
                    owner._sync_detailed_selector.assert_not_called()
                    self.assert_queue_and_live_untouched(owner)

    def test_database_errors_keep_value_error_compatibility(self):
        resolve = self.db.resolve_passage_range
        passage = self.db.passage
        translator = TranslationManager(LOCALES, "ru-RU")
        for operation, args, key, russian in (
            (resolve, ("",), "chapter_required", "Укажите главу."),
            (resolve, ("1:2-3:1",), "chapter_unavailable", "Глава 3 недоступна в этом переводе."),
            (passage, (1, 3, 2), "end_before_start", "Конечный стих не может быть раньше начального."),
            (passage, (1, 9, 9), "selection_no_verses", "Для выбранного отрывка не найдено ни одного стиха."),
        ):
            with self.subTest(key=key):
                with self.assertRaises(ValueError) as caught:
                    operation(self.translation, "1SA", *args)
                self.assertIsInstance(caught.exception, ReferenceParseError)
                self.assertEqual(caught.exception.key, key)
                self.assertEqual(caught.exception.translated(translator.tr), russian)

    def import_file(self, owner, path):
        with patch("chi_rho_studio.main_window.QFileDialog.getOpenFileName",
                   return_value=(str(path), "")):
            MainWindow.import_bible_references_dialog(owner)
        owner._show_scrollable_message.assert_called_once()
        self.assert_queue_and_live_untouched(owner)
        return owner._show_scrollable_message.call_args.args

    def test_txt_and_csv_keep_actual_line_numbers_and_specific_details(self):
        files = (
            ("passages.txt", "1 Samuel 1:1\n1 Samuel 1:2-3:1\n1 Samuel 1:3-2\n", 2),
            ("passages.csv", "Reference,Translation\n1 Samuel 1:1,TEST\n"
             "1 Samuel 1:2-3:1,TEST\n1 Samuel 1:3-2,TEST\n", 3),
        )
        for filename, contents, line in files:
            path = self.root / filename
            path.write_text(contents, encoding="utf-8")
            for locale, prefix, missing, reversed_range in (
                ("en-US", "Line", "Chapter 3 is not available in this translation.",
                 "The ending verse cannot be before the starting verse."),
                ("ru-RU", "Строка", "Глава 3 недоступна в этом переводе.",
                 "Конечный стих не может быть раньше начального."),
            ):
                with self.subTest(filename=filename, locale=locale):
                    _, _, details = self.import_file(self.operator(locale), path)
                    self.assertEqual(details, f"{prefix} {line}: {missing}\n{prefix} {line + 1}: {reversed_range}")

    def test_unrecognized_diagnostics_are_preserved_in_warnings_and_imports(self):
        owner = self.operator("ru-RU", "1 Samuel 1:1")
        with patch.object(self.db, "select_passage", side_effect=ValueError(TECHNICAL_DETAIL)):
            with patch("chi_rho_studio.main_window.QMessageBox.warning") as warning:
                MainWindow.quick_live(owner)
            warning.assert_called_once_with(owner, "Отрывок", TECHNICAL_DETAIL)
            path = self.root / "passages.txt"
            path.write_text("1 Samuel 1:1\n", encoding="utf-8")
            _, _, details = self.import_file(owner, path)
        self.assertEqual(details, f"Строка 1: {TECHNICAL_DETAIL}")

    def test_structured_passage_retrieval_error_is_localized_in_import(self):
        path = self.root / "passages.txt"
        path.write_text("1 Samuel 1:1\n", encoding="utf-8")
        missing_passage = self.db.passage
        with patch.object(self.db, "select_passage",
                          side_effect=lambda *_: missing_passage(self.translation, "1SA", 1, 9, 9)):
            _, _, details = self.import_file(self.operator("ru-RU"), path)
        self.assertEqual(details, "Строка 1: Для выбранного отрывка не найдено ни одного стиха.")

    def test_malformed_bom_file_shows_original_decoder_diagnostic(self):
        path = self.root / "passages.txt"
        payload = b"\xef\xbb\xbf\xff"
        path.write_bytes(payload)
        with self.assertRaises(UnicodeDecodeError) as caught:
            payload.decode("utf-8-sig")
        for locale, title, heading in (
            ("en-US", "Bible Reference Import Failed", "No passages were added to the queue."),
            ("ru-RU", "Ошибка импорта ссылок на Библию", "В очередь не добавлено ни одного отрывка."),
        ):
            with self.subTest(locale=locale):
                self.assertEqual(self.import_file(self.operator(locale), path),
                                 (title, heading, str(caught.exception)))

    def test_structured_file_error_keeps_localized_template_and_original_path(self):
        path = self.root / "missing{book}.csv"
        _, _, details = self.import_file(self.operator("ru-RU"), path)
        self.assertEqual(details, f"Файл ссылок не найден:\n\n{path.resolve()}")

    def test_unstructured_file_open_error_keeps_technical_detail(self):
        path = self.root / "inaccessible.csv"
        with patch("chi_rho_studio.main_window.parse_bible_reference_file",
                   side_effect=OSError(TECHNICAL_DETAIL)):
            _, _, details = self.import_file(self.operator("ru-RU"), path)
        self.assertEqual(details, TECHNICAL_DETAIL)

    def test_reference_locale_key_and_placeholder_parity(self):
        english, russian = (
            json.loads((LOCALES / f"{locale}.json").read_text(encoding="utf-8"))
            for locale in ("en-US", "ru-RU")
        )
        keys_with_fields = {
            "start_typing": set(), "no_book": {"book"}, "ambiguous_book": {"book"},
            "enter_reference": set(), "end_before_start": set(), "cross_chapter_required": set(),
            "chapter_required": set(), "chapter_unavailable": {"chapter"},
            "verse_unavailable": {"verse", "chapter"}, "no_verses": set(),
            "selection_no_verses": set(), "reference_format": set(),
            "exact_range_requires_brackets": set(),
            "source_label_unavailable_choices": {"label", "chapter", "choices"},
            "source_label_unavailable": {"label", "chapter"},
            "ambiguous_numeric_verse": {"verse", "chapter", "labels"},
        }
        formatter = Formatter()
        for locale in (english, russian):
            templates = locale["reference_parser"]
            self.assertEqual(templates.keys(), keys_with_fields.keys())
            for key, fields in keys_with_fields.items():
                self.assertEqual({field for _, field, _, _ in formatter.parse(templates[key])
                                  if field is not None}, fields, key)
            line_template = locale["bible_reference_import"]["reference_error"]
            self.assertEqual({field for _, field, _, _ in formatter.parse(line_template)
                              if field is not None}, {"line", "error"})


if __name__ == "__main__":
    unittest.main()
