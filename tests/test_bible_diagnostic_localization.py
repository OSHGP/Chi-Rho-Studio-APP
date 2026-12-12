"""English/Russian diagnostics retain structural placeholders and literal Bible data."""

import ast
import copy
import json
from pathlib import Path
from string import Formatter
import tempfile
import unittest
import zipfile

from chi_rho_studio.bible_messages import BibleMessage, bible_message_text
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.download_messages import (
    MESSAGE_TEMPLATES, DownloadValidationError, download_error_text, download_failure_payload,
)
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.service_plans import ServicePlanError


ROOT = Path(__file__).resolve().parents[1]
IMPORT_KEYS = (
    "bible_invalid_verse_label", "bible_repeated_verse", "bible_invalid_chapter",
    "bible_unclosed_numbering_marker", "bible_repeated_reference",
    "bible_missing_usfm_book", "bible_missing_usfx_book",
)


def diagnostic_templates():
    for name in IMPORT_KEYS:
        yield "download_messages." + name, MESSAGE_TEMPLATES[name]
    for module in ("bible_schema", "bible_startup", "database", "service_plans"):
        tree = ast.parse((ROOT / "chi_rho_studio" / f"{module}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or len(node.args) < 2:
                continue
            function = node.func
            if isinstance(function, ast.Name) and function.id in {"BibleMessage", "_bible_asset_message"}:
                if not isinstance(node.args[0], ast.Constant):
                    continue
                key = node.args[0].value
                if function.id == "_bible_asset_message":
                    key = "service_plan_bibles." + key
            elif (module == "bible_startup" and isinstance(function, ast.Attribute)
                  and function.attr == "tr"):
                key = ast.literal_eval(node.args[0])
            else:
                continue
            yield key, ast.literal_eval(node.args[1])


def placeholders(value):
    return sorted(field for _, field, _, _ in Formatter().parse(value) if field is not None)


class BibleDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.russian = TranslationManager(ROOT / "locales", "ru-RU")

    def test_new_english_russian_keys_match_runtime_defaults_and_placeholders(self):
        english = json.loads((ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
        russian = json.loads((ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8"))
        templates = dict(diagnostic_templates())
        self.assertEqual(len(templates), 58)
        for key, default in templates.items():
            with self.subTest(key=key):
                en_text = TranslationManager._lookup(english, key)
                ru_text = TranslationManager._lookup(russian, key)
                self.assertEqual(en_text, default)
                self.assertIsInstance(ru_text, str)
                self.assertEqual(placeholders(en_text), placeholders(ru_text))

    def test_manual_import_worker_keeps_localized_locations_and_literal_labels(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            source = root / "test {zip}.zip"
            with zipfile.ZipFile(source, "w") as archive:
                for name in ("a <x>.usfm", "b {x}.usfm"):
                    archive.writestr(name, "\\id ESG\n\\c 1\n\\v 12a Fixture text.\n")
            bible = BibleDatabase(root / "bibles.sqlite")
            with self.assertRaises(DownloadValidationError) as caught:
                bible.import_manual(source, "USFM", {"abbreviation": "CPB"})
        failure = download_failure_payload(caught.exception)
        self.assertIs(failure, caught.exception)
        message = download_error_text(self.russian, failure)
        self.assertIn("Стих ESG 1:12a повторяется", message)
        self.assertIn("CPB test {zip}.zip/a <x>.usfm (файл № 1):3", message)
        self.assertIn("CPB test {zip}.zip/b {x}.usfm (файл № 2):3", message)

    def test_nested_archive_warning_and_composite_adoption_error_localize(self):
        reason = BibleMessage(
            "service_plan_bibles.embedded_asset_duplicate_record",
            "verse record {index} repeats {book} {chapter}:{label}",
            index=9, book="ESG", chapter=1, label="12a",
        )
        warning = BibleMessage(
            "service_plan_bibles.embedded_asset_unusable",
            "Packaged Bible {bible} could not be used: {reason}.",
            bible="CPB", reason=reason,
        )
        translated = "Не удалось использовать Библию CPB из пакета: запись стиха № 9 повторяет ESG 1:12a."
        self.assertEqual(bible_message_text(self.russian, copy.deepcopy(warning)), translated)
        self.assertEqual(ServicePlanError(warning, "opaque <sqlite>").localized(self.russian),
                         translated + "\nopaque <sqlite>")


if __name__ == "__main__":
    unittest.main()
