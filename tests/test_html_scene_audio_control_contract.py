from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_CONTROL_TYPES,
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_values import (
    HtmlSceneValueError,
    resolve_html_scene_control_values,
)


ASSET = (
    "/user-assets/html-scene-assets/"
    "scene-a/11111111111111111111111111111111.mp3"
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
        "Invalid audio-control manifest was accepted."
    )


def expect_value_error(
    manifest: dict,
    values: dict,
) -> None:
    try:
        resolve_html_scene_control_values(
            manifest,
            values,
        )
    except HtmlSceneValueError:
        return

    raise AssertionError(
        "Invalid audio-control value was accepted."
    )


controls = [
    {
        "id": "music",
        "type": "audio",
        "label": "Music",
    },
    {
        "id": "slides",
        "type": "repeatable",
        "label": "Slides",
        "item_label": "Slide",
        "min_items": 1,
        "max_items": 10,
        "controls": [
            {
                "id": "sound",
                "type": "audio",
                "label": "Sound",
            }
        ],
        "default": [
            {
                "sound": "",
            }
        ],
    },
]


assert "audio" in CRS_SCENE_CONTROL_TYPES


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

    assert resolve_html_scene_control_values(
        manifest,
        {},
    ) == {
        "music": "",
        "slides": [
            {
                "sound": "",
            }
        ],
    }

    assert resolve_html_scene_control_values(
        manifest,
        {
            "music": ASSET,
            "slides": [
                {
                    "sound": "",
                }
            ],
        },
    ) == {
        "music": ASSET,
        "slides": [
            {
                "sound": "",
            }
        ],
    }

    for invalid in (
        "/home/operator/Music/song.mp3",
        "file:///home/operator/Music/song.mp3",
        "https://example.com/song.mp3",
        "/user-assets/song.mp3",
        "crs-bake-assets/scene-audio.mp3",
        "../song.mp3",
        (
            "/user-assets/html-scene-assets/"
            "scene-a/not-audio.png"
        ),
    ):
        expect_value_error(
            manifest,
            {
                "music": invalid,
                "slides": [
                    {
                        "sound": "",
                    }
                ],
            },
        )

    expect_manifest_error(
        root / "bad-default",
        [
            {
                "id": "music",
                "type": "audio",
                "default": ASSET,
            }
        ],
    )



print(
    "CRS HTML audio-control contract tests passed."
)
