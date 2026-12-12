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


def write_manifest(root: Path, controls: list[dict]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / CRS_SCENE_MANIFEST_FILENAME).write_text(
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


def expect_manifest_error(root: Path, controls: list[dict]) -> None:
    write_manifest(root, controls)
    try:
        load_html_scene_manifest(root)
    except HtmlSceneManifestError:
        return
    raise AssertionError("Invalid grouped CRS scene controls were accepted")


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    controls = [
        {
            "id": "message",
            "type": "multiline",
            "label": "Message",
            "default": "Line one\nLine two",
        },
        {
            "type": "group",
            "label": "Animation",
            "controls": [
                {
                    "id": "loop",
                    "type": "checkbox",
                    "label": "Loop",
                    "default": True,
                },
                {
                    "id": "speed",
                    "type": "slider",
                    "label": "Speed",
                    "min": 1,
                    "max": 10,
                    "step": 1,
                    "default": 4,
                },
            ],
        },
    ]

    write_manifest(root / "valid", controls)
    manifest = load_html_scene_manifest(root / "valid")

    assert manifest is not None
    assert manifest["controls"] == controls

    # A group is UI structure only. Child values stay in the surrounding
    # scene-control object so HTML does not traverse layout wrappers.
    resolved = resolve_html_scene_control_values(
        manifest,
        {
            "message": "Pray for the Smith family.",
            "loop": False,
            "speed": 7,
        },
    )
    assert resolved == {
        "message": "Pray for the Smith family.",
        "loop": False,
        "speed": 7,
    }

    defaults = resolve_html_scene_control_values(
        manifest,
        {},
    )
    assert defaults == {
        "message": "Line one\nLine two",
        "loop": True,
        "speed": 4,
    }

    # IDs remain unique across visual group boundaries because groups do not
    # create a separate value namespace.
    expect_manifest_error(
        root / "duplicate-across-group",
        [
            {
                "id": "speed",
                "type": "text",
            },
            {
                "type": "group",
                "label": "Animation",
                "controls": [
                    {
                        "id": "speed",
                        "type": "slider",
                        "min": 1,
                        "max": 10,
                    }
                ],
            },
        ],
    )

    expect_manifest_error(
        root / "empty-group",
        [
            {
                "type": "group",
                "label": "Animation",
                "controls": [],
            }
        ],
    )

    # Groups are layout only and intentionally have no state ID.
    expect_manifest_error(
        root / "group-id",
        [
            {
                "id": "animation",
                "type": "group",
                "label": "Animation",
                "controls": [
                    {
                        "id": "loop",
                        "type": "checkbox",
                    }
                ],
            }
        ],
    )

    expect_manifest_error(
        root / "bad-multiline-default",
        [
            {
                "id": "message",
                "type": "multiline",
                "default": 42,
            }
        ],
    )


print("CRS HTML scene grouped-control contract tests passed.")
