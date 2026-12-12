from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_values import (
    resolve_html_scene_control_values,
)


def write_manifest(
    root: Path,
    controls: list[dict],
) -> None:
    root.mkdir(
        parents=True,
        exist_ok=True,
    )

    (
        root / CRS_SCENE_MANIFEST_FILENAME
    ).write_text(
        json.dumps(
            {
                "schema": CRS_SCENE_SCHEMA,
                "version": CRS_SCENE_VERSION,
                "uses": [],
                "controls": controls,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def expect_manifest_error(
    root: Path,
    controls: list[dict],
) -> None:
    write_manifest(
        root,
        controls,
    )

    try:
        load_html_scene_manifest(root)
    except HtmlSceneManifestError:
        return

    raise AssertionError(
        "Invalid choice presentation was accepted"
    )


controls = [
    {
        "id": "style",
        "type": "choice",
        "label": "Style",
        "options": [
            "Text",
            "Image",
        ],
        "default": "Text",
    },
    {
        "id": "alignment",
        "type": "choice",
        "label": "Text Align",
        "presentation": "radio",
        "options": [
            "Left",
            "Center",
            "Right",
        ],
        "default": "Center",
    },
    {
        "id": "slides",
        "type": "repeatable",
        "label": "Slides",
        "controls": [
            {
                "id": "position",
                "type": "choice",
                "label": "Position",
                "presentation": "radio",
                "options": [
                    "Top",
                    "Middle",
                    "Bottom",
                ],
                "default": "Middle",
            }
        ],
        "default": [
            {
                "position": "Middle",
            }
        ],
    },
]


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    write_manifest(
        root / "valid",
        controls,
    )

    manifest = load_html_scene_manifest(
        root / "valid"
    )

    assert manifest is not None
    assert manifest["controls"] == controls

    # Presentation changes the native editor only.
    # HTML receives the same ordinary choice strings.
    assert resolve_html_scene_control_values(
        manifest,
        {},
    ) == {
        "style": "Text",
        "alignment": "Center",
        "slides": [
            {
                "position": "Middle",
            }
        ],
    }

    assert resolve_html_scene_control_values(
        manifest,
        {
            "style": "Image",
            "alignment": "Right",
            "slides": [
                {
                    "position": "Bottom",
                }
            ],
        },
    ) == {
        "style": "Image",
        "alignment": "Right",
        "slides": [
            {
                "position": "Bottom",
            }
        ],
    }

    expect_manifest_error(
        root / "bad-presentation",
        [
            {
                "id": "alignment",
                "type": "choice",
                "presentation": "buttons",
                "options": [
                    "Left",
                    "Center",
                    "Right",
                ],
            }
        ],
    )


project_root = Path(__file__).resolve().parents[1]

source = (
    project_root
    / "chi_rho_studio"
    / "main_window.py"
).read_text(
    encoding="utf-8"
)

media_details = source.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

repeatable_editor = source.split(
    "class _HtmlSceneRepeatableEditor(QWidget):",
    1,
)[1].split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[0]


# CRS owns one reusable radio-choice editor.
assert (
    "class _HtmlSceneRadioChoiceEditor(QWidget):"
    in source
)
assert "QRadioButton(" in source
assert "def currentText(self) -> str:" in source


# Top-level choice selects native presentation. Do not make this
# source contract depend on line wrapping of control.get(...).
assert '"presentation"' in media_details
assert '"dropdown"' in media_details
assert (
    "_HtmlSceneRadioChoiceEditor("
    in media_details
)


# Repeatable child choices use the same editor.
assert '"presentation"' in repeatable_editor
assert '"dropdown"' in repeatable_editor
assert (
    "_HtmlSceneRadioChoiceEditor("
    in repeatable_editor
)


# Both dropdown and radio choices still expose currentText().
assert "editor.currentText()" in media_details
assert "editor.currentText()" in repeatable_editor


print(
    "CRS HTML choice-presentation contract tests passed."
)
