"""ZIP import accepts equivalent path spellings and rejects escapes."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
    _validate_html_package_resources,
)


class MediaZipPathAliasTests(unittest.TestCase):
    def test_package_import_normalizes_equivalent_extraction_roots(self):
        with tempfile.TemporaryDirectory() as work:
            package = Path(work) / "scene.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("index.html", "<!doctype html><title>Test</title>")
            library = MediaLibrary(Path(work) / "media")
            original_temporary_directory = tempfile.TemporaryDirectory

            @contextmanager
            def aliased_temporary_directory(*args, **kwargs):
                with original_temporary_directory(*args, **kwargs) as actual:
                    (Path(actual) / "existing").mkdir()
                    # Same directory, different spelling, like Windows 8.3 paths.
                    yield str(Path(actual) / "existing" / "..")

            with patch.object(
                tempfile,
                "TemporaryDirectory",
                side_effect=aliased_temporary_directory,
            ):
                item = library.import_html_package(package, "Alias Test")

            self.assertEqual(item["kind"], "html")
            self.assertEqual(item["title"], "Alias Test")
            self.assertEqual(len(library.list_items()), 1)

    def test_outside_entry_is_rejected_before_resource_inspection(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "scene"
            root.mkdir()
            outside = Path(work) / "outside.html"
            outside.write_text("<!doctype html>", encoding="utf-8")
            with patch(
                "chi_rho_studio.media_library.inspect_html_security_tree"
            ) as inspect:
                with self.assertRaisesRegex(
                    MediaLibraryError,
                    "outside the HTML package",
                ):
                    _validate_html_package_resources(root, outside)
                inspect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
