from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_values import resolve_html_scene_control_values
from chi_rho_studio.media_library import MediaLibrary


MARKDOWN_DEFAULT = "## Smith Family\n\n- First request\n- Second request\n"


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    scene_root = root / "scene"
    scene_root.mkdir()
    (scene_root / "index.html").write_text(
        "<!doctype html><title>Markdown Scene</title>",
        encoding="utf-8",
    )
    (scene_root / CRS_SCENE_MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "schema": CRS_SCENE_SCHEMA,
                "version": CRS_SCENE_VERSION,
                "uses": [],
                "controls": [
                    {
                        "id": "message",
                        "type": "markdown",
                        "label": "Message",
                        "default": MARKDOWN_DEFAULT,
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    manifest = load_html_scene_manifest(scene_root)
    assert manifest is not None
    assert manifest["controls"] == [
        {
            "id": "message",
            "type": "markdown",
            "label": "Message",
            "default": MARKDOWN_DEFAULT,
        }
    ]

    custom = "# Prayer Requests\n\n* First\n* Second\n\n**Remember**\n"
    assert resolve_html_scene_control_values(
        manifest,
        {"message": custom},
    ) == {"message": custom}
    assert resolve_html_scene_control_values(
        manifest,
        {},
    ) == {"message": MARKDOWN_DEFAULT}

    library = MediaLibrary(root / "library")
    media = library.import_html(
        scene_root / "index.html",
        "Markdown Scene",
    )
    updated = library.update_html_scene_values(
        media["id"],
        {"message": custom},
    )
    assert updated["crs_scene_values"] == {"message": custom}


project_root = Path(__file__).resolve().parents[1]
main_source = (project_root / "chi_rho_studio" / "main_window.py").read_text(
    encoding="utf-8"
)
media_details = main_source.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

assert 'control_type == "markdown"' in media_details
assert "markdown_info = _InfoToolButton(" in media_details
assert '"media.markdown_help"' in media_details
assert "markdown_info.setToolTip(" in media_details
assert "markdown_info.setAccessibleDescription(" in media_details
assert 'control_type in {"multiline", "markdown"}' in media_details
assert "label_widget" in media_details
assert "editor.toPlainText()" in media_details

media_library_source = (
    project_root / "chi_rho_studio" / "media_library.py"
).read_text(encoding="utf-8")
assert 'control_type in {"text", "multiline", "markdown"}' in media_library_source

en = (project_root / "locales" / "en-US.json").read_text(encoding="utf-8")
ru = (project_root / "locales" / "ru-RU.json").read_text(encoding="utf-8")
assert '"markdown_help"' in en
assert '"markdown_help"' in ru

import json

en_locale = json.loads(en)
ru_locale = json.loads(ru)

for locale in (en_locale, ru_locale):
    help_text = locale["media"]["markdown_help"]
    assert "\n" in help_text
    assert "\\n" not in help_text

    backslash = chr(92)

    assert "***" in help_text
    assert backslash + "#" in help_text
    assert backslash + "*" in help_text
    assert backslash + "-" in help_text
    assert "1" + backslash + "." in help_text
    assert any(
        line.startswith(backslash * 2)
        for line in help_text.splitlines()
    )

print("CRS HTML Markdown control contract tests passed.")
