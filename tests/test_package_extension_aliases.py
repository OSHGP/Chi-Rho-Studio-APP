"""New file suffixes are aliases, not archive formats or shell launch commands."""
from pathlib import Path
import json
import tempfile
import unittest
import zipfile

from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.launch_request import plan_argument
from chi_rho_studio.package_file_filters import (
    LEGACY_ZIP_FILTER, MAX_HYMNAL_EXPORT_STEM_BYTES,
    hymnal_export_filename, hymnal_export_path, with_package_filter_alias,
)

ROOT = Path(__file__).resolve().parents[1]

FILTERS = (
    ("media.supported_filter", ".chirho-html", 2),
    ("media.html_filter", ".chirho-html", 1),
    ("hymns.import_file_types", ".chirho-hymnal", 2),
    ("hymns.hymnal_zip_files", ".chirho-hymnal", 1),
    ("settings.templates.package_filter", ".chirho-bcc", 1),
)


class PackageExtensionTests(unittest.TestCase):
    def test_current_and_legacy_language_filters(self):
        for locale in ("en-US", "ru-RU"):
            for legacy in (False, True):
                with self.subTest(locale=locale, legacy=legacy), tempfile.TemporaryDirectory() as tmp:
                    directory = Path(tmp)
                    for source_locale in {"en-US", locale}:
                        catalog = json.loads((ROOT / "locales" / f"{source_locale}.json").read_text(encoding="utf-8"))
                        if legacy:
                            for key, suffix, _ in FILTERS:
                                parts = key.split(".")
                                target = catalog
                                for part in parts[:-1]:
                                    target = target[part]
                                target[parts[-1]] = target[parts[-1]].replace(f"*{suffix} ", "")
                        (directory / f"{source_locale}.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
                    translator = TranslationManager(directory, locale)
                    self.assertEqual(translator.locale, locale)
                    for key, suffix, count in FILTERS:
                        value = translator.tr(key, supported="*.mp4 *.zip")
                        groups = value.split(";;")
                        archive_groups = [group for group in groups if "*.zip" in group]
                        self.assertEqual(archive_groups, [LEGACY_ZIP_FILTER], (locale, key))
                        self.assertIn(f"*{suffix}", groups[0], (locale, key))
                        self.assertNotIn("*.zip", groups[0], (locale, key))
                        self.assertEqual(value.count(f"*{suffix}"), count)
                        self.assertEqual(with_package_filter_alias(key, value), value)
                        if key != "settings.templates.package_filter":
                            self.assertEqual(groups.index(LEGACY_ZIP_FILTER), len(groups) - 2)
                            self.assertTrue(groups[-1].endswith("(*)"))
                        else:
                            self.assertEqual(groups[-1], LEGACY_ZIP_FILTER)
                        if key.startswith("settings.templates"):
                            self.assertIn("*.chirho-background", value)
                            self.assertIn("*.chirho-card", value)
                    bible = translator.tr("settings_messages.bible_package_filter")
                    self.assertIn("*.zip", bible)
                    self.assertNotIn("*.chirho-", bible)

    def test_media_filter_retains_nonpackage_types(self):
        translator = TranslationManager(ROOT / "locales")
        value = translator.tr("media.supported_filter",
                              supported="*.mp4 *.png *.chirho-html *.zip")
        first = value.split(";;")[0]
        for pattern in ("*.mp4", "*.png", "*.chirho-html"):
            self.assertIn(pattern, first)
        self.assertNotIn("*.zip", first)

    def test_hymnal_save_filter_resolves_extension(self):
        standard = "Hymnal archives (*.chirho-hymnal)"
        for name, selected, expected in (
            ("Sunday", standard, "Sunday.chirho-hymnal"),
            ("Sunday.CHIRHO-HYMNAL", standard, "Sunday.CHIRHO-HYMNAL"),
            ("Sunday.ZIP", standard, "Sunday.ZIP"),
            ("Sunday", LEGACY_ZIP_FILTER, "Sunday.zip"),
            ("Sunday.chirho-hymnal", LEGACY_ZIP_FILTER, "Sunday.zip"),
            ("Sunday.ZIP", LEGACY_ZIP_FILTER, "Sunday.ZIP"),
            ("Sunday", "All files (*)", "Sunday.chirho-hymnal"),
            ("Sunday.zip", "All files (*)", "Sunday.zip"),
        ):
            with self.subTest(name=name, selected=selected):
                self.assertEqual(hymnal_export_path(name, selected), Path(expected))

    def test_hymnal_filename_suggestion(self):
        self.assertEqual(hymnal_export_filename("Sunday Collection"), "Sunday Collection.chirho-hymnal")
        self.assertEqual(hymnal_export_filename("CON"), "CON_.chirho-hymnal")
        self.assertEqual(hymnal_export_filename("CON.txt"), "CON_.txt.chirho-hymnal")
        self.assertEqual(hymnal_export_filename(" .. "), "Hymnal.chirho-hymnal")
        self.assertEqual(hymnal_export_filename("A/B"), "A_B.chirho-hymnal")
        self.assertEqual(hymnal_export_filename("Name\x01"), "Name_.chirho-hymnal")
        for title in ("A" * 500, "Русский сборник " * 80, "🎵" * 100):
            suggested = hymnal_export_filename(title)
            self.assertLessEqual(len(Path(suggested).stem.encode("utf-8")), MAX_HYMNAL_EXPORT_STEM_BYTES)
            self.assertEqual(suggested, hymnal_export_filename(title))
            self.assertNotEqual(suggested, hymnal_export_filename(title + " different"))
            self.assertTrue(suggested.endswith(".chirho-hymnal"))

    def test_short_suggested_filename_preserves_full_collection_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            title = "Long Hymnal " + ("Русский сборник " * 15).strip() + " (1935)"
            source = HymnDatabase(root / "source.sqlite")
            hymn = root / "hymn.md"
            hymn.write_text(f"Title: Example Hymn\nHymnal: {title}\nNumber: 4\nLanguage: English\n\n# Verse 1\n\nExample lyric.\n", encoding="utf-8")
            source.import_file_deduplicated(hymn)
            package = root / hymnal_export_filename(title)
            self.assertEqual(source.export_hymnal_zip(title, package), 1)
            target = HymnDatabase(root / "target.sqlite")
            imported, reused, errors = target.import_hymnal_zip(package)
            self.assertEqual(len(imported), 1)
            self.assertEqual(reused, [])
            self.assertEqual(errors, [])
            self.assertEqual(target.list_hymnals(), [title])

    def test_hymnal_round_trip_both_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = HymnDatabase(root / "source.sqlite")
            hymn = root / "hymn.md"
            hymn.write_text("Title: Example Hymn\nHymnal: Example Collection\nNumber: 4\nLanguage: English\n\n# Verse 1\n\nExample lyric.\n", encoding="utf-8")
            source.import_file_deduplicated(hymn)
            for index, extension in enumerate((".zip", ".chirho-hymnal", ".CHIRHO-HYMNAL")):
                with self.subTest(extension=extension):
                    package = root / f"collection-{index}{extension}"
                    self.assertEqual(source.export_hymnal_zip("Example Collection", package), 1)
                    self.assertTrue(zipfile.is_zipfile(package))
                    target = HymnDatabase(root / f"import-{index}.sqlite")
                    ids, reused, failures = target.import_hymnal_zip(package)
                    self.assertEqual(len(ids), 1)
                    self.assertEqual(reused, [])
                    self.assertEqual(failures, [])
                    self.assertEqual(target.get(ids[0])["title"], "Example Hymn")

    def test_package_extensions_do_not_become_service_plan_arguments(self):
        for extension in (".zip", ".chirho-hymnal", ".chirho-html", ".chirho-bcc",
                          ".chirho-background", ".chirho-card"):
            arg = f"package{extension}"
            self.assertEqual(plan_argument([arg]), (None, [arg]))
        plan, remaining = plan_argument(["service.chirho"])
        self.assertEqual(plan.name, "service.chirho")
        self.assertEqual(remaining, [])

    def test_html_named_package_import_update_relink_and_validation(self):
        from chi_rho_studio.media_library import MediaLibrary, MediaLibraryError
        from chi_rho_studio.html_package_updates import HtmlPackageUpdate

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library = MediaLibrary(root / "library")

            def archive(name, version):
                path = root / name
                with zipfile.ZipFile(path, "w") as bundle:
                    bundle.writestr("index.html", f"<!doctype html><h1>Version {version}</h1>")
                    bundle.writestr("crs-scene.json", json.dumps(dict(
                        schema="chi-rho-studio.scene", version=1,
                        package_id="example.alias", package_version=version,
                        uses=[], controls=[])))
                return path

            first = archive("first.chirho-html", "1.0")
            record = library.import_html_package(first)
            self.assertEqual(record["html_package_version"], "1.0")
            update = HtmlPackageUpdate(library, archive("second.CHIRHO-HTML", "2.0"))
            try:
                candidates = update.candidates()
                self.assertEqual(len(candidates), 1)
                result = update.apply(candidates)
                self.assertEqual(result["updated_ids"], [record["id"]])
            finally:
                update.close()
            self.assertEqual(library.get(record["id"])["html_package_version"], "2.0")
            relinked = library.relink_html(record["id"], archive("third.chirho-html", "3.0"))
            self.assertEqual(relinked["html_package_version"], "3.0")
            unsafe = root / "unsafe.chirho-html"
            with zipfile.ZipFile(unsafe, "w") as bundle:
                bundle.writestr("index.html", "<h1>Unsafe</h1>")
                bundle.writestr("../escape.txt", "escape")
            with self.assertRaises(MediaLibraryError):
                library.import_html_package(unsafe)


if __name__ == "__main__":
    unittest.main()
