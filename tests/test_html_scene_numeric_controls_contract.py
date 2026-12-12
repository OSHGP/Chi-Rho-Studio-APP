from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_CONTROL_TYPES,
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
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


controls = [
    {
        "id": "opacity",
        "type": "slider",
        "label": "Opacity",
        "min": 0,
        "max": 1,
        "step": 0.05,
        "default": 0.75,
    },
    {
        "id": "duration",
        "type": "spinbox",
        "label": "Duration",
        "min": 1,
        "max": 60,
        "step": 1,
        "default": 5,
    },
    {
        "id": "items",
        "type": "repeatable",
        "label": "Items",
        "item_label": "Item",
        "min_items": 1,
        "max_items": 5,
        "controls": [
            {
                "id": "delay",
                "type": "spinbox",
                "label": "Delay",
                "min": 0,
                "max": 10,
                "step": 0.5,
                "default": 2.5,
            }
        ],
        "default": [
            {
                "delay": 2.5,
            }
        ],
    },
]


# Both numeric controls are public scene-control capabilities.
assert "slider" in CRS_SCENE_CONTROL_TYPES
assert "spinbox" in CRS_SCENE_CONTROL_TYPES


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    write_manifest(
        root / "scene",
        controls,
    )

    manifest = load_html_scene_manifest(
        root / "scene"
    )

    assert manifest is not None
    assert manifest["controls"] == controls

    # Slider and spinbox expose the same ordinary numeric JSON values.
    assert resolve_html_scene_control_values(
        manifest,
        {},
    ) == {
        "opacity": 0.75,
        "duration": 5,
        "items": [
            {
                "delay": 2.5,
            }
        ],
    }

    assert resolve_html_scene_control_values(
        manifest,
        {
            "opacity": 0.35,
            "duration": 8,
            "items": [
                {
                    "delay": 4.5,
                }
            ],
        },
    ) == {
        "opacity": 0.35,
        "duration": 8,
        "items": [
            {
                "delay": 4.5,
            }
        ],
    }


# Native UI contract.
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


# slider is a true native slider, with a small wrapper that preserves
# CRS's decimal numeric contract.
assert (
    "class _HtmlSceneSliderEditor(QWidget):"
    in source
)
assert (
    "self.slider = QSlider(Qt.Horizontal)"
    in source
)
assert (
    "self.value_label = QLabel("
    in source
)
assert (
    "def value(self) -> float:"
    in source
)


# Top-level CRS HTML controls distinguish slider from spinbox.
assert '"slider"' in media_details
assert '"spinbox"' in media_details
assert (
    "_HtmlSceneSliderEditor("
    in media_details
)
assert (
    "editor = QDoubleSpinBox()"
    in media_details
)
assert (
    'if control_type == "slider"'
    in media_details
)


# Repeatable rows support both forms too.
assert '"slider"' in repeatable_editor
assert '"spinbox"' in repeatable_editor
assert (
    "_HtmlSceneSliderEditor("
    in repeatable_editor
)
assert (
    "editor = QDoubleSpinBox()"
    in repeatable_editor
)
assert (
    'if control_type == "slider"'
    in repeatable_editor
)


# Both widgets return ordinary numeric values through value().
assert (
    '"slider",'
    in media_details
)
assert (
    '"spinbox",'
    in media_details
)
assert (
    "editor.value()"
    in media_details
)

assert (
    '"slider",'
    in repeatable_editor
)
assert (
    '"spinbox",'
    in repeatable_editor
)
assert (
    "editor.value()"
    in repeatable_editor
)


print(
    "CRS HTML numeric-control contract tests passed."
)
