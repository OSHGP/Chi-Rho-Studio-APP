"""Check the Bible Translation panel and Opening Passage CSV workflow."""

import copy
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QFileDialog, QStyleFactory

from chi_rho_studio.bible_reference_import import export_bible_references_csv, parse_bible_reference_file
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.queue_thumbnails import occurrence_id
from chi_rho_studio.reference_parser import (
    parse_passage_range, parse_reference_progress, parse_verse_selection, split_reference,
)
from test_bible_queue_followup import BibleQueueFixture, install


LOCALES = Path(__file__).resolve().parents[1] / "locales"


class OpeningPassageFileFormatTests(unittest.TestCase):
    def test_headed_inline_markers_preserve_columns_and_first_designation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sermon.csv"
            for marker in ("Psalms 23*", "Psalms 23 *", "*Psalms 23", "* Psalms 23"):
                with self.subTest(marker=marker):
                    with path.open("w", encoding="utf-8", newline="") as target:
                        csv.writer(target).writerows([
                            ["Opening Passage", "Notes", "Translation 1", "Reference", "Layout",
                             "Translation 2", "Type"],
                            ["?", "", "", "*Song*", "", "", "hymn"],
                            ["", "Read here.\r\n\r\nThen pause.", "KJV", marker, "side_by_side",
                             "ORIGINAL", "bible"],
                            ["*", "", "KJV", "Greek Esther 1:[12a]*", "", "", "bible"],
                            ["", "", "KJV", "* John 1:1", "", "", "bible"],
                        ])
                    response = parse_bible_reference_file(path)
                    self.assertTrue(response["had_header"])
                    self.assertEqual(response["skipped_non_bible"], 1)
                    first, second, third = response["entries"]
                    self.assertEqual(first["reference"], "Psalms 23")
                    self.assertEqual(first["notes"], "Read here.\r\n\r\nThen pause.")
                    self.assertEqual((first["translation"], first["translation_2"], first["layout"]),
                                     ("KJV", "ORIGINAL", "side_by_side"))
                    self.assertTrue(first["opening_passage"])
                    self.assertEqual(second["reference"], "Greek Esther 1:[12a]")
                    self.assertEqual(third["reference"], "John 1:1")
                    self.assertNotIn("opening_passage", second)
                    self.assertNotIn("opening_passage", third)

            path.write_text("Reference,Opening Passage\nJohn 1:1,*\n*Psalms 23,\n", encoding="utf-8")
            first, second = parse_bible_reference_file(path)["entries"]
            self.assertTrue(first["opening_passage"])
            self.assertEqual(second["reference"], "Psalms 23")
            self.assertNotIn("opening_passage", second)

    def test_plain_lists_accept_leading_and_trailing_stars(self):
        marked_forms = ("Psalm 23*", "Psalm 23 *", "*Psalm 23", "* Psalm 23", "Psalm 23\t*", "*\tPsalm 23")
        with TemporaryDirectory() as directory:
            for extension in (".txt", ".csv"):
                for marked in marked_forms:
                    with self.subTest(extension=extension, marked=marked):
                        path = Path(directory) / ("sermon" + extension)
                        path.write_text(
                            f"# Sunday\nJohn 3:16\n{marked}\nRomans 8:28-30*\n",
                            encoding="utf-8",
                        )
                        result = parse_bible_reference_file(path)
                        self.assertFalse(result["had_header"])
                        self.assertEqual(result["delimiter"], "one reference per line")
                        self.assertEqual(
                            [entry["reference"] for entry in result["entries"]],
                            ["John 3:16", "Psalm 23", "Romans 8:28-30"],
                        )
                        self.assertEqual(
                            [entry["line"] for entry in result["entries"] if entry.get("opening_passage")],
                            [3],
                        )

    def test_non_bible_opening_markers_do_not_participate_in_validation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.csv"
            path.write_text(
                "Type,Reference,Opening Passage\n"
                "hymn,Amazing Grace,yes\n"
                "bible,John 1:1,*\n"
                "media,Sermon video,*\n"
                "bible,Genesis 1:1,*\n",
                encoding="utf-8",
            )
            result = parse_bible_reference_file(path)

        first, second = result["entries"]
        self.assertEqual(result["skipped_non_bible"], 2)
        self.assertEqual(first["reference"], "John 1:1")
        self.assertTrue(first["opening_passage"])
        self.assertEqual(second["reference"], "Genesis 1:1")
        self.assertNotIn("opening_passage", second)

    def test_passage_punctuation_and_delimited_fields_can_coexist(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sermon.csv"
            for content, delimiter, reference, translation in (
                ("Is1.1\nIs1;1*\n", "one reference per line", "Is1;1", ""),
                ('"Is1;1"\n', "one reference per line", "Is1;1", ""),
                ("Is 1 ; 1 *\n", "one reference per line", "Is 1 ; 1", ""),
                ("Is1;[1;2] \n", "one reference per line", "Is1;[1;2]", ""),
                ("Is1;1;KJV\n*\tIs1;2\n", "semicolon", "Is1;2", ""),
                ("Is1;1-2;2*;KJV\n", "semicolon", "Is1;1-2;2", "KJV"),
                ("Is1;1*,KJV\n", "comma", "Is1;1", "KJV"),
                ("Is1;1*\tKJV\n", "tab", "Is1;1", "KJV"),
                ("Is1;1*|KJV\n", "pipe", "Is1;1", "KJV"),
                ('Reference;Translation\n"Is1;1";KJV\n', "semicolon", "Is1;1", "KJV"),
                ("Reference;Notes\nIs1;123\n", "semicolon", "Is1", ""),
                ("Bible Book;Chapter;Verse;Translation\nIsaiah;1;1;KJV\n", "semicolon", "Isaiah 1:1", "KJV"),
                ("Isaiah;1;1;KJV\n", "semicolon", "Isaiah 1:1", "KJV"),
                ('Reference,Translation,Notes\nIs1;1,KJV,"a;b;c"\n', "comma", "Is1;1", "KJV"),
            ):
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    result = parse_bible_reference_file(path)
                    entry = result["entries"][-1]
                    self.assertEqual((result["delimiter"], entry["reference"], entry["translation"]),
                                     (delimiter, reference, translation))

    def test_shared_passage_parser_accepts_isaiah_forms(self):
        books = {"ISA": "Isaiah", "1JN": "1 John", "ESG": "Greek Esther"}
        for reference in ("Isaiah 1:1", "Is 1:1", "Is1:1", "Is1.1", "Is1;1"):
            with self.subTest(reference=reference):
                parts = split_reference(reference, books)
                self.assertEqual((parts.book_name, parts.passage_text), ("Isaiah", "1:1"))
                self.assertEqual(parse_reference_progress(reference, books).verse_start, 1)
        self.assertEqual(split_reference("1John1;1", books).book_name, "1 John")
        self.assertEqual(parse_reference_progress("Is1;", books).chapter, 1)
        self.assertEqual(parse_verse_selection("1;1–2;2").notation(), "1:1-2:2")
        self.assertEqual(parse_passage_range("1;1-2;2", {1: [1], 2: [2]}).chapter_end, 2)
        self.assertEqual(parse_verse_selection("1;[1;2]").start, "1;2")

    def test_opening_column_accepts_existing_delimiters_and_ignores_legacy_resume(self):
        with TemporaryDirectory() as directory:
            for delimiter in (",", "\t", "|", ";"):
                with self.subTest(delimiter=delimiter):
                    path = Path(directory) / "sermon.csv"
                    with path.open("w", encoding="utf-8", newline="") as target:
                        csv.writer(target, delimiter=delimiter).writerows([
                            ["Type", "Opening Passage", "Bible Book", "Chapter", "Verse", "Version 1",
                             "Version 2", "Display Layout", "Comments", "Resume at Last Verse"],
                            ["hymn", "", "", "", "", "", "", "", "Skipped", "invalid"],
                            ["bible", "*", "John", "1", "1", "BASE", "ALT", "side by side",
                             f"Quoted{delimiter} note", "obsolete value"],
                            ["bible", "", "Genesis", "1", "1", "BASE", "", "", "", "false"],
                        ])
                    result = parse_bible_reference_file(path)
                    first, second = result["entries"]
                    self.assertEqual(result["skipped_non_bible"], 1)
                    self.assertEqual(first["reference"], "John 1:1")
                    self.assertEqual(first["translation"], "BASE")
                    self.assertEqual(first["translation_2"], "ALT")
                    self.assertEqual(first["layout"], "side_by_side")
                    self.assertEqual(first["notes"], f"Quoted{delimiter} note")
                    self.assertTrue(first["opening_passage"])
                    self.assertNotIn("opening_passage_resume_last_verse", first)
                    self.assertFalse(second.get("opening_passage", False))
                    self.assertNotIn("opening_passage_resume_last_verse", second)

    def test_multiline_notes_preserve_content_and_physical_line_numbers(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "notes.csv"
            for delimiter in (",", "\t", "|", ";"):
                for headed in (True, False):
                    with self.subTest(delimiter=delimiter, headed=headed):
                        note = f'  Read {delimiter} "slowly"\r\n# This is part of the note\n\n// So is this\rEnd.  '
                        with path.open("w", encoding="utf-8", newline="") as stream:
                            stream.write("# Sermon\r\n")
                            writer = csv.writer(stream, delimiter=delimiter)
                            if headed:
                                writer.writerow(["Reference", "Translation 1", "Translation 2", "Layout", "Notes"])
                            writer.writerow(["John 1:1", "BASE", "", "", note])
                            stream.write("// Between rows\r\n\r\n")
                            writer.writerow(["Genesis 1:1", "BASE"])
                        parsed = parse_bible_reference_file(path)
                        first, second = parsed["entries"]
                        self.assertEqual(first["notes"], note)
                        self.assertEqual(first["reference"], "John 1:1")
                        self.assertEqual(second["reference"], "Genesis 1:1")
                        self.assertEqual(second["translation"], "BASE")
                        self.assertEqual((first["line"], second["line"]), (2 + headed, 9 + headed))
                        self.assertEqual(parsed["ignored_lines"], 3)
                        self.assertEqual(parsed["had_header"], headed)

    def test_export_keeps_designation_without_resume_preference_or_runtime_position(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "opening.csv"
            export_bible_references_csv(path, [{
                "reference": "John 1:1-3",
                "opening_passage": True,
                "opening_passage_resume_last_verse": False,
                "_runtime_opening_passage_last_active_verse_index": 98765,
                "_runtime_opening_passage_last_active_verse": (1, "3"),
            }])
            with path.open(encoding="utf-8-sig", newline="") as source:
                self.assertEqual(list(csv.reader(source)), [
                    ["Reference", "Translation 1", "Translation 2", "Layout", "Notes", "Opening Passage"],
                    ["John 1:1-3", "", "", "", "", "*"],
                ])

    def test_headerless_csv_and_txt_do_not_treat_extras_as_markers(self):
        with TemporaryDirectory() as directory:
            for filename, contents in (
                ("headerless.csv", "John 1:1,BASE,ALT,stacked,Notes,*\n"),
                ("headed.txt", "Reference,Opening Passage\nJohn 1:1,*\n"),
                ("plain.txt", "# Sermon\nJohn 1:1\nGenesis 1:1\n"),
            ):
                with self.subTest(filename=filename):
                    path = Path(directory) / filename
                    path.write_text(contents, encoding="utf-8")
                    entry = parse_bible_reference_file(path)["entries"][0]
                    self.assertEqual(entry["reference"], "John 1:1")
                    self.assertNotIn("opening_passage", entry)


class OpeningPassageCSVTests(BibleQueueFixture):
    def import_file(self, contents, filename="opening.csv"):
        path = self.root / filename
        path.write_text(contents, encoding="utf-8", newline="")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            self.window.import_bible_references_dialog()

    def test_marked_import_replaces_designation_and_round_trips(self):
        w = self.window
        install(self.db, "HEB-SOURCE", [("GEN", 1, 1, "1")], rtl=True)
        w._effective_original_text_sources = ("HEB-SOURCE", "")
        self.import_file("Reference,Opening Passage\nJohn 1:1,*\n")
        prior = w.queue[0]
        prior_id = occurrence_id(prior)
        w.queue_list.setCurrentRow(0)
        prior_row = w.queue_list.currentRow()
        prior_live_index = w.current_queue_index

        self.import_file(
            "Reference,Translation 1,Translation 2,Layout,Notes,Opening Passage,Resume at Last Verse\r\n"
            "Genesis 1:1*,BASE,ORIGINAL,stacked,Opening Scripture,,false\r\n"
            "John 1:1,BASE,,,,*,true\r\n"
            "John 1:2-3,BASE,ALT,side_by_side,\"  Read, together\r\n# Then pause.\r\n\r\n  \",,\r\n"
        )
        self.assertEqual(w._opening_passage_index(), 1)
        self.assertFalse(prior["opening_passage"])
        self.assertEqual(occurrence_id(prior), prior_id)
        self.assertNotEqual(occurrence_id(w.queue[2]), prior_id)
        self.assertEqual(w.queue_list.currentRow(), prior_row)
        self.assertEqual(w.current_queue_index, prior_live_index)
        self.assertNotIn("★", w.queue_list.item(0).text())
        self.assertIn("★", w.queue_list.item(1).text())
        saved = json.loads(w.session_path.read_text(encoding="utf-8"))["queue"]
        self.assertEqual([i for i, item in enumerate(saved) if item.get("opening_passage")], [1])
        self.assertNotIn("opening_passage_resume_last_verse", saved[1])
        self.assertEqual(saved[-1]["notes"], "  Read, together\r\n# Then pause.\r\n\r\n  ")

        w.queue_list.setCurrentRow(1)
        self.assertTrue(w.opening_passage_resume_check.isChecked())
        exported = self.root / "exported.csv"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(exported), "")):
            w.export_bible_references_dialog()
        with exported.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            rows = list(reader)
            self.assertEqual(reader.fieldnames, [
                "Reference", "Translation 1", "Translation 2", "Layout", "Notes", "Opening Passage",
            ])
        self.assertEqual([row["Opening Passage"] for row in rows], ["", "*", "", ""])
        self.assertEqual(rows[1]["Translation 2"], "ORIGINAL")
        self.assertEqual(rows[-1]["Notes"], saved[-1]["notes"])

        fields = (
            "reference", "translation", "parallel_source", "parallel_layout", "display_mode", "notes",
            "opening_passage_resume_last_verse",
        )
        expected = [tuple(item.get(field) for field in fields) for item in w.queue]
        w._replace_queue_contents([])
        install(self.db, "HEB-DEST", [("GEN", 1, 1, "1")], rtl=True)
        w._effective_original_text_sources = ("HEB-DEST", "")
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(exported), "")):
            w.import_bible_references_dialog()
        self.assertEqual(w._opening_passage_index(), 1)
        self.assertEqual([tuple(item.get(field) for field in fields) for item in w.queue], expected)
        self.assertEqual(w.queue[1]["parallel"]["translation"], "HEB-DEST")
        w.queue_list.setCurrentRow(1)
        self.assertTrue(w.opening_passage_resume_check.isChecked())

    def test_new_designation_starts_at_planned_verse_then_resumes_its_own_verse(self):
        w = self.window
        self.import_file("Reference,Opening Passage\nJohn 1:1-3,*\n")
        w.queue[0].update(
            opening_passage_resume_last_verse=False,
            _runtime_opening_passage_last_active_verse=(1, "3"),
        )
        self.import_file("Reference,Opening Passage\nJohn 1:2-3,*\n")
        w.queue_list.setCurrentRow(1)
        self.assertTrue(w.opening_passage_resume_check.isChecked())

        def active_label():
            state = w.state.snapshot()
            return state["verses"][state["active_verse_index"]]["verse_label"]

        slot = {"recall_target": "opening_passage", "recall_exit": "return_marked"}
        w._activate_quick_recall_slot(0, slot)
        self.assertEqual(active_label(), "2")
        w.navigate_output(1)
        self.assertEqual(active_label(), "3")
        w._activate_quick_recall_slot(0, slot)
        self.assertEqual(w.queue[1]["_runtime_opening_passage_last_active_verse"], (1, "3"))
        w._activate_quick_recall_slot(0, slot)
        self.assertEqual(active_label(), "3")

    def test_unmarked_append_preserves_designation_and_resume_setting(self):
        w = self.window
        self.import_file("Reference,Opening Passage\nJohn 1:1,*\nGenesis 1:1,\n")
        self.assertEqual(w._opening_passage_index(), 0)
        self.assertTrue(w.queue[0].get("opening_passage_resume_last_verse", True))
        w.queue[0]["opening_passage_resume_last_verse"] = False
        opening = copy.deepcopy(w.queue[0])
        self.import_file("Reference,Opening Passage,Resume at Last Verse\nJohn 1:2,,true\n")
        self.import_file("John 1:3\n", "plain.txt")
        self.assertEqual(len(w.queue), 4)
        self.assertEqual(w._opening_passage_index(), 0)
        self.assertEqual(w.queue[0], opening)

    def test_service_plan_preserves_the_operator_resume_preference(self):
        w = self.window
        self.import_file("Reference,Opening Passage\nJohn 1:1-3,*\n")
        w.queue_list.setCurrentRow(0)
        w.opening_passage_resume_check.setChecked(False)
        w.quick_update_selected()
        self.assertIs(w.queue[0]["opening_passage_resume_last_verse"], False)
        self.assertEqual(w._opening_passage_index(), 0)

        path = self.root / "opening.chirho"
        self.assertTrue(w._write_current_service_plan(path))
        w._replace_queue_contents([])
        w._open_service_plan_path(path, confirm_change=False)
        self.assertEqual(w._opening_passage_index(), 0)
        self.assertIs(w.queue[0]["opening_passage_resume_last_verse"], False)
        self.assertFalse(w.opening_passage_resume_check.isChecked())

    def test_plain_import_and_passage_field_resolve_the_same_scripture(self):
        w = self.window
        isaiah_id = self.db.replace_translation(
            {"abbreviation": "ISA-TEST"},
            [("ISA", "Isaiah", 1, 1, 1, "1", "First verse", 0),
             ("ISA", "Isaiah", 1, 1, 2, "2", "Second verse", 0),
             ("ISA", "Isaiah", 1, 1, 2, "2a", "Exact source verse", 0)],
        )
        w.default_bible = "ISA-TEST"
        w._load_translations("ISA-TEST")
        w._set_combo_data(w.translation_combo, ("host", isaiah_id))
        self.import_file("Is1.1\nIs1;[2a]*\n* Is1;2\n", "pastor.txt")
        self.assertEqual(w._opening_passage_index(), 1)
        self.assertEqual([item["reference"] for item in w.queue], ["Isaiah 1:1", "Isaiah 1:[2a]", "Isaiah 1:2"])
        w.reference_search.setText("Is1;[2a]")
        selected = w._passage_from_reference()
        self.assertEqual(selected["verse_selection"], w.queue[1]["verse_selection"])
        self.assertEqual([row["verse_label"] for row in selected["verses"]], ["2a"])

        before = copy.deepcopy(w.queue)
        with patch.object(w, "_show_scrollable_message") as message:
            self.import_file("Is1;1*\nIs1;[2b]*\n", "unavailable.txt")
            self.assertIn("2b", message.call_args.args[2])
        self.assertEqual(w.queue, before)

    def test_invalid_import_leaves_queue_selection_and_session_unchanged(self):
        w = self.window
        self.import_file("Reference,Opening Passage\nJohn 1:1,*\n")
        before = copy.deepcopy(w.queue)
        session = w.session_path.read_bytes()
        selected = w.queue_list.currentRow()
        russian = TranslationManager(LOCALES, "ru-RU")
        for body, key, values in (
            ("Genesis 1:1*,,yes\n", "file_opening_passage_marker", {"line": 2, "marker": "yes"}),
            ("Genesis 1:1,,yes\n", "file_opening_passage_marker", {"line": 2, "marker": "yes"}),
            ("Genesis 1:1,,*\nJohn 1:2,,yes\n", "file_opening_passage_marker", {"line": 3, "marker": "yes"}),
            ('Genesis 1:1, "read\n\n# pause",\nJohn 1:2,,maybe\n',
             "file_opening_passage_marker", {"line": 5, "marker": "maybe"}),
            ('Genesis 1:1,"read\n\n# pause",\nJohn 1:2,"unclosed\n',
             "file_row_parse_failed", {"line": 5, "detail": "unexpected end of data"}),
            ("Genesis 1:1,,*\nJohn 99:1,,\n", None, {}),
        ):
            with self.subTest(body=body), patch.object(w.i18n, "tr", side_effect=russian.tr), \
                    patch.object(w, "_show_scrollable_message") as message:
                self.import_file("Reference,Notes,Opening Passage\n" + body)
                message.assert_called_once()
                if key:
                    self.assertEqual(
                        message.call_args.args[2],
                        russian.tr("bible_reference_import." + key, "Missing translation", **values),
                    )
                self.assertEqual(w.queue, before)
                self.assertEqual(w.queue_list.currentRow(), selected)
                self.assertEqual(w.session_path.read_bytes(), session)


class BibleTranslationNoteTests(BibleQueueFixture):
    def test_display_mode_notes_reflow_after_mode_and_width_changes(self):
        w = self.window
        w.show()
        tab = w.selection_tabs.widget(0)
        note = w.display_mode_requirement_label
        original_style = self.app.style().objectName()
        self.addCleanup(self.app.setStyle, original_style)
        self.app.processEvents()
        for style, locale in (("Fusion", "en-US"), ("Windows", "ru-RU")):
            if style not in QStyleFactory.keys():
                continue
            self.app.setStyle(style)
            translator = TranslationManager(LOCALES, locale)

            def longer_translation(key, fallback, **values):
                text = translator.tr(key, fallback, **values)
                if key in {"bible.parallel_mode_note", "bible.source_texts_mode_note"}:
                    return " ".join([text] * 5)
                return text

            with patch.object(w.i18n, "tr", side_effect=longer_translation):
                for width in (330, 520, 310, 430):
                    tab.setFixedWidth(width)
                    for mode in ("parallel", "original", "single", "original", "parallel"):
                        with self.subTest(style=style, locale=locale, width=width, mode=mode):
                            w.display_mode = mode
                            w._refresh_display_mode_controls()
                            for _ in range(3):
                                self.app.processEvents()
                            self.assertEqual(note.isVisible(), mode != "single")
                            if mode != "single":
                                self.assertGreaterEqual(note.height(), note.heightForWidth(note.width()))
                                self.assertLessEqual(note.geometry().bottom(), note.parentWidget().height() - 1)
                                self.assertLess(note.width(), width)


if __name__ == "__main__":
    unittest.main()
