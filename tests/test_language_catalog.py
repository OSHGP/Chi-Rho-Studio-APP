from __future__ import annotations

import hashlib
import json
import tempfile
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.language_catalog import LanguageCatalog
from chi_rho_studio.bible_catalog import preferred_catalog_language_codes


def main() -> None:
    project = PROJECT_ROOT
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        locales = root / "locales"
        locales.mkdir()
        for filename in ("en-US.json",):
            (locales / filename).write_bytes((project / "locales" / filename).read_bytes())

        spanish_source = project / "tests" / "fixtures" / "locales" / "es-US.json"
        manager = TranslationManager(locales)
        manager.install_locale_file(spanish_source)
        assert "es-US" in dict(manager.available_locales())
        assert all(item.get("builtin") is False for item in manager.locale_details() if item.get("locale") == "es-US")
        manager.remove_locale("es-US")
        assert "es-US" not in dict(manager.available_locales())

        locale_payload = json.loads((project / "locales" / "en-US.json").read_text(encoding="utf-8"))
        locale_payload["meta"] = {
            "locale": "de-DE",
            "name": "Deutsch",
            "format_version": 3,
            "version": "1.0.0",
        }

        # Prove direct file placement works even if the filename is not yet canonical.
        dropped = locales / "german-custom-name.json"
        dropped.write_text(json.dumps(locale_payload, ensure_ascii=False), encoding="utf-8")
        manager = TranslationManager(locales)
        assert "de-DE" in dict(manager.available_locales())
        assert "deu" in preferred_catalog_language_codes(manager.available_locales())
        manager.set_locale("de-DE")
        assert manager.locale == "de-DE"
        # Older optional packs can omit UI added after the pack was published.
        # The shipped supplement fills only missing keys; the installed pack
        # remains authoritative for every key it already contains.
        sparse_payload = {
            "meta": locale_payload["meta"],
            "app": {"title": "Chi Rho Studio"},
        }
        dropped.write_text(json.dumps(sparse_payload, ensure_ascii=False), encoding="utf-8")
        manager = TranslationManager(locales, "de-DE")
        assert manager.tr("settings.function_buttons.quick_recall", "Quick Recall") == "Schnellabruf"
        manager.remove_locale("de-DE")
        assert "de-DE" not in dict(manager.available_locales())

        server = root / "server"
        package = server / "packages" / "languages" / "de-DE.json"
        package.parent.mkdir(parents=True)
        package.write_text(json.dumps(locale_payload, ensure_ascii=False), encoding="utf-8")
        raw = package.read_bytes()
        catalog_path = server / "catalogs" / "languages.json"
        catalog_path.parent.mkdir(parents=True)
        catalog_path.write_text(
            json.dumps(
                {
                    "format_version": 1,
                    "catalog_name": "Test Language Catalog",
                    "updated": "2026-08-07T20:00:00-05:00",
                    "entries": [
                        {
                            "locale": "de-DE",
                            "name": "Deutsch",
                            "english_name": "German",
                            "version": "1.0.0",
                            "translation_format_version": 3,
                            "path": "../packages/languages/de-DE.json",
                            "sha256": hashlib.sha256(raw).hexdigest(),
                            "file_size": len(raw),
                            "completion": 100,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        catalog = LanguageCatalog(root / "language_catalog_cache.json")
        result = catalog.refresh_from_url(catalog_path.as_uri())
        assert result["count"] == 1
        info, downloaded = catalog.download_locale(catalog.entries()[0])
        assert info["locale"] == "de-DE"
        assert downloaded == raw
        manager.install_locale_bytes(downloaded, expected_locale="de-DE")
        assert "de-DE" in dict(manager.available_locales())
        installed_info = next(item for item in manager.locale_details() if item.get("locale") == "de-DE")
        assert installed_info.get("version") == "1.0.0"
        assert installed_info.get("file_size") == len(raw)
        assert installed_info.get("sha256") == hashlib.sha256(raw).hexdigest()

        source = (project / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        assert '"current": ("settings.languages.current_tag", "Installed · Current")' in source
        assert '"update": ("settings.languages.update_available_tag", "Update Available")' in source
        assert 'state not in {"builtin", "current"}' in source

    print("Language catalog tests passed.")


if __name__ == "__main__":
    main()
