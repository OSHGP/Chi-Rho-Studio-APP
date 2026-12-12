from __future__ import annotations

import ast
from enum import IntFlag
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from chi_rho_studio.i18n import BUILTIN_LOCALES, TranslationManager
from chi_rho_studio.language_catalog import LanguageCatalog, installed_language_catalog_state


ROOT = Path(__file__).resolve().parents[1]
HASH_A = "a" * 64
HASH_B = "b" * 64


class LanguageVersionTests(unittest.TestCase):
    def test_version_and_checksum_classification(self):
        cases = (
            ("1.0.9", "1.0.10", HASH_A, HASH_B, "update"),
            ("1.0.10", "1.0.9", HASH_A, HASH_B, "newer"),
            ("1.2", "1.2.0", HASH_A, HASH_B, "modified"),
            ("1.2.00.0", "1.2", HASH_A, HASH_A.upper(), "current"),
            ("1.2.0", "1.2", HASH_A, "", "installed"),
            ("0.0", "0", HASH_A, HASH_B, "modified"),
            ("1.10", "1.9", None, None, "newer"),
            ("1." + "9" * 4301, "1.8", HASH_A, HASH_B, "newer"),
            ("1.9", "1.10", HASH_A, "invalid", "update"),
            ("1", "1.1", HASH_A, HASH_A, "current"),
            ("preview", "preview", HASH_A, HASH_B, "modified"),
            ("preview", "preview", "bad", "bad", "installed"),
            ("preview-1", "preview-2", HASH_A, HASH_B, "installed"),
            ("1.0.0-rc1", "1.0.0", HASH_A, HASH_B, "installed"),
            ("", "1.2", HASH_A, HASH_B, "installed"),
            (None, None, HASH_A, HASH_A, "current"),
            (None, None, HASH_A, HASH_B, "installed"),
        )
        for local, remote, local_hash, remote_hash, state in cases:
            with self.subTest(installed=local, catalog=remote, state=state):
                self.assertEqual(installed_language_catalog_state(
                    {"version": local, "sha256": local_hash},
                    {"version": remote, "sha256": remote_hash},
                ), state)


class Buttons(IntFlag):
    Yes = 1
    No = 2


class LanguageReplacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = ROOT / "chi_rho_studio" / "main_window.py"
        tree = ast.parse(source.read_bytes())
        settings = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                        and node.name == "SettingsDialog")
        names = {
            "_confirm_language_replace", "_download_selected_language",
            "_language_catalog_selection_changed", "_language_catalog_state",
            "_language_catalog_state_text", "_selected_language_catalog_entry",
        }
        methods = [node for node in settings.body if isinstance(node, ast.FunctionDef)
                   and node.name in names]
        namespace = {
            "BUILTIN_LOCALES": BUILTIN_LOCALES,
            "installed_language_catalog_state": installed_language_catalog_state,
        }
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(source), "exec"), namespace)
        cls.methods = {name: namespace[name] for name in names}

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.locales = root / "locales"
        self.locales.mkdir()
        shutil.copyfile(ROOT / "locales" / "en-US.json", self.locales / "en-US.json")
        self.alias = self.locales / "Spanish copy.json"
        self.payload = {
            "meta": {"locale": "es-US", "name": "Español", "format_version": 3, "version": "2.0"},
            "app": {"title": "Local title"},
        }
        self.alias.write_text(json.dumps(self.payload), encoding="utf-8")
        self.translator = TranslationManager(self.locales)
        self.catalog = LanguageCatalog(root / "languages.json")
        self.entry = {
            "locale": "es-US", "name": "Español", "version": "1.0.10", "sha256": HASH_A,
            "download_url": "https://example.invalid/es-US.json",
        }
        self.catalog.save_entries([self.entry], source_url="https://example.invalid/languages.json")
        combo = Mock()
        combo.currentData.return_value = "es-US"
        self.owner = SimpleNamespace(
            translator=self.translator, available_language_combo=combo,
            language_catalog_details=Mock(), language_catalog_install_button=Mock(),
            _installed_languages={entry["locale"]: entry for entry in self.translator.locale_details()},
            _language_catalog_entries=self.catalog.entries(), _language_download_thread=None,
            _language_download_completed=Mock(), _language_download_failed=Mock(),
        )
        for name, method in self.methods.items():
            setattr(self.owner, name, method.__get__(self.owner))
        self.box = Mock(StandardButton=Buttons)
        self.box.question.return_value = Buttons.No
        self.start_worker = Mock()
        self.methods["_download_selected_language"].__globals__.update(
            QMessageBox=self.box, start_download_worker=self.start_worker,
            CatalogRefreshSignals=Mock(),
        )

    def test_cancelled_downgrade_of_alias_leaves_files_and_catalog_unchanged(self):
        previous = self.alias.read_bytes()
        previous_catalog = self.catalog.cache_path.read_bytes()
        self.owner._download_selected_language()
        self.box.question.assert_called_once()
        _, _, message, buttons, default = self.box.question.call_args.args
        self.assertIn("will downgrade", message)
        self.assertIn("Installed version: 2.0", message)
        self.assertIn("Catalog version: 1.0.10", message)
        self.assertEqual(buttons, Buttons.Yes | Buttons.No)
        self.assertEqual(default, Buttons.No)
        self.start_worker.assert_not_called()
        self.assertEqual(self.alias.read_bytes(), previous)
        self.assertFalse((self.locales / "es-US.json").exists())
        self.assertEqual(self.catalog.cache_path.read_bytes(), previous_catalog)

    def test_explicit_catalog_replacement_starts_a_worker_only_after_approval(self):
        self.payload["meta"]["version"] = "1.0.10"
        self.alias.write_text(json.dumps(self.payload), encoding="utf-8")
        self.owner._installed_languages = {
            info["locale"]: info for info in self.translator.locale_details()
        }
        self.owner._language_catalog_selection_changed()
        button = self.owner.language_catalog_install_button
        button.setEnabled.assert_called_once_with(True)
        button.setText.assert_called_once_with("Install Catalog Version…")
        button.setToolTip.assert_not_called()
        self.box.question.return_value = Buttons.Yes
        self.owner._download_selected_language()
        self.box.question.assert_called_once()
        self.assertIn("in place of the installed pack", self.box.question.call_args.args[2])
        self.start_worker.assert_called_once()
        self.assertEqual(self.start_worker.call_args.kwargs["name"], "chi-rho-language-download")

    def test_current_builtin_and_unavailable_downloads_do_not_prompt(self):
        cases = (
            dict(self.entry, sha256=self.owner._installed_languages["es-US"]["sha256"]),
            dict(self.entry, locale="en-US"),
            dict(self.entry, download_url=""),
        )
        for entry in cases:
            with self.subTest(entry=entry):
                self.owner.available_language_combo.currentData.return_value = entry["locale"]
                self.owner._language_catalog_entries = [entry]
                self.owner._download_selected_language()
                self.box.question.assert_not_called()
                self.start_worker.assert_not_called()

    def test_null_version_is_unknown_in_installed_and_catalog_metadata(self):
        self.payload["meta"]["version"] = None
        self.alias.write_text(json.dumps(self.payload), encoding="utf-8")
        self.entry["version"] = None
        self.catalog.save_entries([self.entry], source_url="https://example.invalid/languages.json")
        (installed,) = [entry for entry in self.translator.locale_details() if entry["locale"] == "es-US"]
        (catalog,) = self.catalog.entries()
        self.assertEqual((installed["version"], catalog["version"]), ("", ""))
        self.assertEqual(installed_language_catalog_state(installed, catalog), "installed")


if __name__ == "__main__":
    unittest.main()
