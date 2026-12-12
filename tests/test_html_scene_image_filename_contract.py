"""Keep a human-readable scene image name across a Media Library reload."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from chi_rho_studio.main_window import _HtmlSceneImageEditor
from chi_rho_studio.media_library import MediaLibrary


class Translator:
    def tr(self, _key: str, fallback: str, **_kwargs) -> str:
        return fallback


app = QApplication.instance() or QApplication([])
with TemporaryDirectory() as temp:
    root = Path(temp)
    library = MediaLibrary(root / "media")
    item_id = "scene-test"
    library._items[item_id] = {
        "id": item_id,
        "title": "Scene test",
        "kind": "html",
        "source": {
            "type": "local_html",
            "root": "items/scene-test",
            "entry_point": "index.html",
        },
        "crs_scene_manifest": {"schema": "chi-rho-studio.scene"},
    }
    library.save()
    source = root / "Offering Photo.jpg"
    source.write_bytes(b"test image filename metadata")
    url = library.install_html_scene_image_asset(item_id, source)
    assert library.html_scene_image_filename(item_id, url) == source.name

    reloaded = MediaLibrary(root / "media")
    assert reloaded.html_scene_image_filename(item_id, url) == source.name
    editor = _HtmlSceneImageEditor(
        url,
        translator=Translator(),
        display_name_callback=lambda value: reloaded.html_scene_image_filename(item_id, value),
    )
    assert editor.value() == url
    assert editor.filename_label.text() == "Offering Photo.jpg"
    editor.setValue("/user-assets/older-hash.jpg")
    assert editor.filename_label.text() == "older-hash.jpg"
    editor.close()
print("HTML scene image filename contract tests passed.")
