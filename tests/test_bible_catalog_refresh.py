"""Exercise Bible catalog refresh history and on-disk cache recovery."""
import json
from pathlib import Path
import tempfile
import unittest

from chi_rho_studio.bible_catalog import BibleCatalog


class BibleCatalogRefreshTests(unittest.TestCase):
    def test_bible_catalog_refresh_status(self):
        from chi_rho_studio.bible_catalog import CATALOG_FORMAT_VERSION

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cache, remote = root / "cache.json", root / "remote.json"
            entry = {
                "id": "eng-kjv", "name": "King James Version", "abbreviation": "KJV",
                "language": "English", "language_code": "eng", "format": "USFM",
            }
            published = "2026-08-07T12:00:00-05:00"
            remote.write_text(json.dumps({
                "format_version": CATALOG_FORMAT_VERSION,
                "catalog_name": "Status Test",
                "updated": published,
                "entries": [entry],
            }), encoding="utf-8")
            catalog = BibleCatalog(cache)
            first = catalog.refresh_from_url(remote.as_uri())
            assert first["status"] == "updated"
            first_meta = catalog.cache_metadata()
            assert first_meta["last_check_status"] == "updated"
            assert first_meta["refreshed_at"]

            second = catalog.refresh_from_url(remote.as_uri())
            assert second["status"] == "no_update"
            second_meta = catalog.cache_metadata()
            assert second_meta["last_check_status"] == "no_update"
            assert second_meta["refreshed_at"]

            cached_entries = catalog.entries()
            catalog.mark_refresh_failed()
            reopened = BibleCatalog(cache)
            failed = reopened.cache_metadata()
            assert failed["last_check_status"] == "failed"
            assert failed["refreshed_at"] == second_meta["refreshed_at"]
            assert failed["updated"] == published
            assert failed["catalog_name"] == "Status Test"
            assert [row["id"] for row in reopened.entries()] == [entry["id"]]
            assert reopened.entries() == cached_entries


if __name__ == "__main__":
    unittest.main()
