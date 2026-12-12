"""Exercise real decoders and library writes for direct and collection imports."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from chi_rho_studio.image_collections import image_dimensions
from chi_rho_studio.template_manager import TemplateManager


def image_bytes(fmt="PNG"):
    image = QImage(8, 6, QImage.Format.Format_ARGB32)
    image.fill(0xff4682b4)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, fmt):
        raise AssertionError(f"Missing test encoder: {fmt}")
    return bytes(buffer.data())


class ImageValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = TemplateManager(self.root / "library")

    def test_invalid_direct_images_leave_library_unchanged(self):
        good = image_bytes()
        # Keep a valid IHDR but omit compressed pixels and the end marker.
        invalid = [b"", b"not an image", good[:33], image_bytes("JPEG")]
        for role in ("background_image", "card_image"):
            for index, data in enumerate(invalid):
                with self.subTest(role=role, index=index):
                    source = self.root / "bad.png"
                    source.write_bytes(data)
                    before = sorted(p.relative_to(self.manager.installed_root).as_posix()
                                    for p in self.manager.installed_root.rglob("*"))
                    with self.assertRaises(ValueError):
                        self.manager.import_scene_image(source, role)
                    after = sorted(p.relative_to(self.manager.installed_root).as_posix()
                                   for p in self.manager.installed_root.rglob("*"))
                    self.assertEqual(before, after)
                    self.assertFalse(self.manager.image_library_path.exists())

    def test_valid_formats_import_for_both_roles(self):
        for role in ("background_image", "card_image"):
            for suffix, fmt in (("png", "PNG"), ("jpg", "JPEG"),
                                ("jpeg", "JPEG"), ("webp", "WEBP")):
                with self.subTest(role=role, suffix=suffix):
                    data = image_bytes(fmt)
                    source = self.root / f"valid.{suffix}"
                    source.write_bytes(data)
                    result = self.manager.import_scene_image(source, role)
                    self.assertEqual(Path(result["image_path"]).read_bytes(), data)
                    self.assertTrue(result["enabled"])
        payload = json.loads(self.manager.image_library_path.read_text())
        self.assertEqual(len(payload["items"]), 8)

    def test_mixed_direct_batch_continues_after_invalid_images(self):
        failures, imported = [], []
        for index, data in enumerate((b"", image_bytes(), b"text", image_bytes())):
            source = self.root / f"item{index}.png"
            source.write_bytes(data)
            try:
                imported.append(self.manager.import_scene_image(source, "card_image"))
            except ValueError:
                failures.append(source.name)
        self.assertEqual(failures, ["item0.png", "item2.png"])
        self.assertEqual(len(imported), 2)
        self.assertEqual(len(json.loads(self.manager.image_library_path.read_text())["items"]), 2)

    def test_invalid_and_oversized_errors_are_distinct(self):
        for data in (b"", b"text", image_bytes()[:33]):
            with self.assertRaisesRegex(ValueError, "Invalid or unreadable image"):
                image_dimensions(data, ".png")
        with patch("chi_rho_studio.image_collections.MAX_PIXELS", 47):
            with self.assertRaisesRegex(ValueError, "exceeds 40 million pixels"):
                image_dimensions(image_bytes(), ".png")

    def test_invalid_collection_does_not_install_any_items(self):
        archive = self.root / "bad.zip"
        manifest = {"schema": "chi-rho-studio.image-collection", "format_version": 1,
                    "id": "test.collection", "title": "Bad collection", "version": "1.0.0",
                    "items": [{"id": "test.good", "title": "Good", "type": "Card", "image_file": "good.png"},
                              {"id": "test.bad", "title": "Bad", "type": "Card", "image_file": "bad.png"}]}
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("manifest.json", json.dumps(manifest))
            z.writestr("good.png", image_bytes())
            z.writestr("bad.png", b"text")
        with self.assertRaisesRegex(ValueError, "Invalid or unreadable image"):
            self.manager.install_image_collection(archive)
        self.assertFalse(self.manager.image_library_path.exists())
        self.assertEqual(list(self.manager.image_assets_root.rglob("*")), [])


if __name__ == "__main__":
    unittest.main()
