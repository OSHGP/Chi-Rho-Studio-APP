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


ASSET_A = (
    "/user-assets/html-scene-assets/"
    "scene-a/11111111111111111111111111111111.png"
)
ASSET_B = (
    "/user-assets/html-scene-assets/"
    "scene-a/22222222222222222222222222222222.jpg"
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
        "Invalid image-control manifest was accepted."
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
        f"Invalid image-control value was accepted: {values!r}"
    )


controls = [
    {
        "id": "hero_image",
        "type": "image",
        "label": "Hero Image",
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
                "id": "background_image",
                "type": "image",
                "label": "Background Image",
            }
        ],
        "default": [
            {
                "background_image": "",
            }
        ],
    },
]


assert "image" in CRS_SCENE_CONTROL_TYPES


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

    # No selected image is represented by an empty string.
    assert resolve_html_scene_control_values(
        manifest,
        {},
    ) == {
        "hero_image": "",
        "slides": [
            {
                "background_image": "",
            }
        ],
    }

    # Editable image values are CRS-managed workspace URLs.
    assert resolve_html_scene_control_values(
        manifest,
        {
            "hero_image": ASSET_A,
            "slides": [
                {
                    "background_image": ASSET_B,
                }
            ],
        },
    ) == {
        "hero_image": ASSET_A,
        "slides": [
            {
                "background_image": ASSET_B,
            }
        ],
    }

    # Editable scene state must never persist arbitrary Host paths,
    # remote URLs, unrelated user-assets, or baked artifact paths.
    for invalid in (
        "/home/operator/Pictures/picnic.png",
        "file:///home/operator/Pictures/picnic.png",
        "https://example.com/picnic.png",
        "/user-assets/church_logo.png",
        "crs-bake-assets/picnic.png",
        "../picnic.png",
    ):
        expect_value_error(
            manifest,
            {
                "hero_image": invalid,
                "slides": [
                    {
                        "background_image": "",
                    }
                ],
            },
        )

    # Package authors cannot bake a Host/workspace selection into the
    # manifest as an image default. A package-owned default image belongs
    # in the HTML package itself; the operator image control starts empty.
    expect_manifest_error(
        root / "bad-default",
        [
            {
                "id": "hero_image",
                "type": "image",
                "default": ASSET_A,
            }
        ],
    )


print(
    "CRS HTML image-control contract tests passed."
)
