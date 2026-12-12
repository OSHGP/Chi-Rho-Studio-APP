from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chi_rho_studio.i18n import TranslationManager, native_review_status, translation_digest


class NativeReviewTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.locales = Path(directory.name)
        self.translator = TranslationManager(self.locales)
        self.payload = {
            "meta": {
                "locale": "es-US", "name": "Español",
                "format_version": 3, "version": "1.0.2",
            },
            "ui": {"items": ["Текст", "漢字", 3], "title": "Ελληνικά"},
            "intro": "café",
        }

    def test_fingerprint_matches_admin_and_excludes_only_top_level_meta(self):
        expected = "e57bfb37ba947a324ca5319dda659ebd9c21947580545e2f26070cfcb98f2e11"
        self.assertEqual(translation_digest(self.payload), expected)
        self.payload["meta"]["version"] = "1.0.3"
        self.payload["meta"]["native_review"] = {"status": "reviewed"}
        self.payload["ui"] = dict(reversed(tuple(self.payload["ui"].items())))
        reformatted = json.dumps(self.payload, indent=4, sort_keys=True)
        self.assertEqual(translation_digest(json.loads(reformatted)), expected)
        self.payload["ui"]["meta"] = {"title": "Part of the translation"}
        self.assertNotEqual(translation_digest(self.payload), expected)

    def test_installed_status_is_informational_and_checks_translation_digest(self):
        fingerprint = translation_digest(self.payload)
        cases = (
            (None, "unknown"),
            ("reviewed", "unknown"),
            ({"status": ["reviewed"]}, "unknown"),
            ({"status": "REVIEWED"}, "unknown"),
            ({"status": "unknown"}, "unknown"),
            ({"status": "not_reviewed"}, "not_reviewed"),
            ({"status": "reviewed"}, "unknown"),
            ({"status": "reviewed", "translation_sha256": "g" * 64}, "unknown"),
            ({"status": "reviewed", "translation_sha256": 123}, "unknown"),
            ({"status": "reviewed", "translation_sha256": fingerprint}, "reviewed"),
            ({"status": "reviewed", "translation_sha256": "0" * 64}, "not_reviewed"),
        )
        for review, expected in cases:
            with self.subTest(review=review):
                if review is None:
                    self.payload["meta"].pop("native_review", None)
                else:
                    self.payload["meta"]["native_review"] = review
                raw = json.dumps(self.payload, ensure_ascii=False, indent=2).encode("utf-8")
                self.translator.install_locale_bytes(raw, expected_locale="es-US")
                self.translator.set_locale("es-US")
                self.assertEqual(self.translator.tr("intro"), "café")
                (info,) = self.translator.locale_details()
                self.assertEqual(info["native_review"], expected)
                self.assertEqual(info["sha256"], hashlib.sha256(raw).hexdigest())

    def test_reviewed_bom_pack_loads_its_own_translations(self):
        self.payload["meta"]["native_review"] = {
            "status": "reviewed",
            "translation_sha256": translation_digest(self.payload),
        }
        raw = json.dumps(self.payload, ensure_ascii=False).encode("utf-8-sig")
        self.translator.install_locale_bytes(raw, expected_locale="es-US")
        self.translator.set_locale("es-US")
        (info,) = self.translator.locale_details()
        self.assertEqual(info["native_review"], "reviewed")
        self.assertEqual(info["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.translator.tr("intro", "English fallback"), "café")
        reopened = TranslationManager(self.locales, "es-US")
        self.assertEqual(reopened.tr("intro", "English fallback"), "café")

    def test_available_reviewed_claim_requires_a_valid_fingerprint(self):
        for status in ("not_reviewed", "unknown"):
            self.assertEqual(native_review_status({"status": status}), status)
        for metadata in (None, "reviewed", {}, {"status": "Review complete"}, {"status": "reviewed"}):
            with self.subTest(metadata=metadata):
                self.assertEqual(native_review_status(metadata), "unknown")
        for fingerprint in ("", "a" * 63, "g" * 64, "a" * 64 + "\n", 123):
            with self.subTest(fingerprint=fingerprint):
                claim = {"status": "reviewed", "translation_sha256": fingerprint}
                self.assertEqual(native_review_status(claim), "unknown")
        claim = {"status": "reviewed", "translation_sha256": "A" * 64}
        self.assertEqual(native_review_status(claim), "reviewed")

    def test_authoritative_path_wins_and_duplicate_files_are_preserved(self):
        first = self.locales / "01-spanish.json"
        later = self.locales / "zz-spanish.json"
        first.write_text(json.dumps(self.payload), encoding="utf-8")
        self.payload["meta"]["version"] = "0.5"
        later.write_text(json.dumps(self.payload), encoding="utf-8")
        before = {path: path.read_bytes() for path in (first, later)}
        (info,) = self.translator.locale_details()
        self.assertEqual((info["path"], info["version"]), (first, "1.0.2"))

        self.payload["meta"]["version"] = "2.0"
        self.payload["intro"] = "Nuevo"
        self.translator.install_locale_bytes(json.dumps(self.payload).encode("utf-8"))
        self.translator.set_locale("es-US")
        self.assertEqual(self.translator.tr("intro"), "Nuevo")
        reopened = TranslationManager(self.locales, self.translator.locale)
        self.assertEqual(reopened.tr("intro"), "Nuevo")
        (info,) = self.translator.locale_details()
        self.assertEqual((info["path"].name, info["version"]), ("es-US.json", "2.0"))

        self.translator.remove_locale("es-US")
        (info,) = self.translator.locale_details()
        self.assertEqual((info["path"], info["version"]), (first, "1.0.2"))
        self.assertEqual(self.translator.tr("intro"), "café")
        self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_builtin_english_is_reviewed_and_protected(self):
        english = self.payload
        english["meta"].update(locale="en-US", native_review={"status": "not_reviewed"})
        raw = json.dumps(english).encode("utf-8")
        (self.locales / "en-US.json").write_bytes(raw)
        (info,) = self.translator.locale_details()
        self.assertEqual(info["native_review"], "reviewed")
        with self.assertRaises(ValueError):
            self.translator.install_locale_bytes(raw)
        with self.assertRaises(ValueError):
            self.translator.remove_locale("en-US")


if __name__ == "__main__":
    unittest.main()
