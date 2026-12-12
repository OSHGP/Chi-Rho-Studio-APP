"""Exercise Source Text availability through the production selector refresh."""

import ast
import copy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from chi_rho_studio.bible_source_texts import original_text_candidates, resolve_original_text_sources
from chi_rho_studio.book_data import NEW_TESTAMENT_BOOK_CODES, OLD_TESTAMENT_BOOK_CODES
from chi_rho_studio.database import BibleDatabase


ROOT = Path(__file__).resolve().parents[1]


def window_methods():
    path = ROOT / "chi_rho_studio/main_window.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {
        "MainWindow": {
            "_load_translations", "_all_bible_selection_rows", "_set_combo_data",
            "_refresh_display_mode_availability", "_set_combo_item_enabled",
            "_original_text_source_for_book", "_import_completed",
            "_service_plan_presentation_snapshot",
        },
        "SettingsDialog": {
            "_refresh_original_text_sources", "_original_text_ot_selected",
            "_original_text_nt_selected",
        },
    }
    nodes = [
        method for cls in tree.body if isinstance(cls, ast.ClassDef) and cls.name in names
        for method in cls.body if isinstance(method, ast.FunctionDef) and method.name in names[cls.name]
    ]
    scope = dict(
        copy=copy, original_text_candidates=original_text_candidates,
        resolve_original_text_sources=resolve_original_text_sources,
        OLD_TESTAMENT_BOOK_CODES=OLD_TESTAMENT_BOOK_CODES,
        NEW_TESTAMENT_BOOK_CODES=NEW_TESTAMENT_BOOK_CODES,
        Qt=SimpleNamespace(ItemDataRole=SimpleNamespace(ToolTipRole=3)),
    )
    module = ast.Module(body=[*ast.parse("from __future__ import annotations").body, *nodes], type_ignores=[])
    exec(compile(module, str(path), "exec"), scope)
    return scope


class Combo:
    def __init__(self, options=()):
        self.clear()
        for value in options:
            self.addItem(value, value)

    def clear(self):
        self.items = []
        self.index = -1

    def addItem(self, label, value):
        self.items.append(SimpleNamespace(value=value, setEnabled=Mock(), setToolTip=Mock()))

    def count(self):
        return len(self.items)

    def itemData(self, index):
        return self.items[index].value

    def currentData(self, role=None):
        return self.itemData(self.index) if self.index >= 0 and role is None else None

    def findData(self, value):
        return next((index for index, item in enumerate(self.items) if item.value == value), -1)

    def setCurrentIndex(self, index):
        self.index = index

    def model(self):
        return SimpleNamespace(item=self.items.__getitem__)

    def ignore_setting(self, *args):
        pass

    blockSignals = setEnabled = setPlaceholderText = setToolTip = setItemData = ignore_setting


class BibleSourceTextsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.methods = window_methods()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = BibleDatabase(self.root / "host.sqlite")
        self.window = Mock(
            db=self.db, guest_bible_db=None, default_bible="KJV",
            parallel_translation="", parallel_layout="stacked", display_mode="single",
            original_text_enabled=True, original_text_ot_source="", original_text_nt_source="",
            translation_combo=Combo(), parallel_translation_combo=Combo(),
            parallel_layout_combo=Combo(["stacked"]), display_mode_combo=Combo(["single", "parallel", "original"]),
            queue=[], _active_settings_dialog=None, _bible_install_status=Mock(),
        )
        self.window._bible_key_exists.return_value = False
        self.window._current_bible_key.return_value = ("host", 1)
        self.window._first_parallel_key.return_value = None
        self.window._translation_key_for_abbreviation.return_value = None
        self.window.i18n.tr.side_effect = lambda key, fallback, **values: fallback.format(**values)
        self.bind(self.window, "_load_translations", "_all_bible_selection_rows", "_set_combo_data",
                  "_refresh_display_mode_availability", "_set_combo_item_enabled",
                  "_original_text_source_for_book", "_import_completed",
                  "_service_plan_presentation_snapshot")
        self.add_edition("KJV", "eng", "GEN")

    def bind(self, target, *names):
        for name in names:
            method = self.methods[name]
            implementation = method.__func__ if isinstance(method, staticmethod) else method.__get__(target)
            setattr(target, name, implementation)

    def add_edition(self, abbreviation, language, book, *, database=None):
        path = self.root / f"{abbreviation}.usfm"
        path.write_text(
            f"\\id {book}\n\\c 1\n\\v 1 {abbreviation} fixture text.\n",
            encoding="utf-8",
        )
        (database or self.db).import_manual(
            path, "usfm", {"abbreviation": abbreviation, "name": abbreviation, "language_code": language},
        )

    def original_enabled(self):
        return self.window.display_mode_combo.items[2].setEnabled.call_args.args[0]

    def test_workspace_load_uses_published_defaults_and_effective_archive_names(self):
        self.add_edition("HBO-WLC", "hbo", "GEN")
        self.add_edition("HEB-WLC", "heb", "GEN")
        self.add_edition("GRC-TR", "grc", "MAT")
        self.window.display_mode = "original"
        self.window._settings_snapshot.return_value = {
            "original_text_ot_source": "", "original_text_nt_source": "",
        }
        self.window._load_translations()
        self.assertTrue(self.original_enabled())
        self.assertEqual(self.window.display_mode, "original")
        self.assertEqual(self.window._original_text_source_for_book("GEN"), "HEB-WLC")
        self.assertEqual(self.window._original_text_source_for_book("MAT"), "GRC-TR")
        self.assertEqual(self.window.original_text_ot_source, "")
        self.assertEqual(self.window._service_plan_presentation_snapshot()["original_text_ot_source"], "HEB-WLC")

    def test_second_install_enables_mode_without_settings_for_legacy_names(self):
        self.window.original_text_ot_source, self.window.original_text_nt_source = "WLC", "TR"
        self.add_edition("HBO-WLC", "hbo", "GEN")
        self.window._load_translations()
        self.assertFalse(self.original_enabled())
        self.add_edition("GRC-TR", "grc", "MAT")
        self.window._import_completed(abbreviation="GRC-TR")
        self.assertTrue(self.original_enabled())
        self.assertEqual(self.window._original_text_source_for_book("GEN"), "HBO-WLC")
        self.assertEqual((self.window.original_text_ot_source, self.window.original_text_nt_source), ("WLC", "TR"))

    def test_explicit_choices_remain_in_effect_and_disable_preference_survives(self):
        self.add_edition("HEB-WLC", "heb", "GEN")
        self.add_edition("GRC-TR", "grc", "MAT")
        self.add_edition("WLC", "hbo", "GEN")
        self.add_edition("LOCAL-GREEK", "grc", "MAT")
        self.window.original_text_ot_source, self.window.original_text_nt_source = "WLC", "LOCAL-GREEK"
        self.window.original_text_enabled = False
        self.window._import_completed(abbreviation="GRC-TR")
        self.assertFalse(self.original_enabled())
        self.assertFalse(self.window.original_text_enabled)
        self.assertEqual(self.window._effective_original_text_sources, ("WLC", "LOCAL-GREEK"))

    def test_settings_keeps_missing_explicit_choice_and_shows_same_installed_defaults(self):
        self.add_edition("HEB-WLC", "heb", "GEN")
        self.add_edition("GRC-TR", "grc", "MAT")
        dialog = SimpleNamespace(
            database=self.db, original_text_ot_combo=Combo(), original_text_nt_combo=Combo(),
            original_text_enabled_check=SimpleNamespace(isChecked=lambda: True),
            _original_text_ot_source="LOCAL-HEBREW", _original_text_nt_source="TR",
        )
        self.bind(dialog, "_refresh_original_text_sources", "_original_text_ot_selected", "_original_text_nt_selected")
        dialog._refresh_original_text_sources()
        self.assertEqual(dialog._original_text_ot_source, "LOCAL-HEBREW")
        self.assertIsNone(dialog.original_text_ot_combo.currentData())
        self.assertEqual(dialog._original_text_nt_source, "TR")
        self.assertEqual(dialog.original_text_nt_combo.currentData(), "GRC-TR")
        self.window.original_text_ot_source, self.window.original_text_nt_source = "LOCAL-HEBREW", "TR"
        self.window._load_translations()
        self.assertFalse(self.original_enabled())
        dialog._original_text_ot_selected(0)
        self.assertEqual(dialog._original_text_ot_source, "HEB-WLC")

    def test_matching_abbreviation_requires_language_and_testament(self):
        self.add_edition("HEB-WLC", "eng", "GEN")
        self.add_edition("GRC-TR", "grc", "GEN")
        self.window._load_translations()
        self.assertFalse(self.original_enabled())
        self.assertEqual(self.window._effective_original_text_sources, ("", ""))

    def test_guest_inventory_cannot_change_workspace_source_defaults(self):
        guest = BibleDatabase(self.root / "guest.sqlite")
        self.window.guest_bible_db = guest
        self.window._guest_bible_label.side_effect = lambda abbreviation: f"{abbreviation} [Guest]"
        self.add_edition("HEB-WLC", "heb", "GEN")
        self.add_edition("GRC-TR", "grc", "MAT", database=guest)
        self.window._import_completed(abbreviation="GRC-TR")
        self.assertFalse(self.original_enabled())
        self.assertEqual(self.window._effective_original_text_sources, ("HEB-WLC", ""))
        self.assertEqual(self.window.default_bible, "KJV")


if __name__ == "__main__":
    unittest.main()
