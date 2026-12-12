from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_state import (
    build_html_scene_state,
)
from chi_rho_studio.html_scene_values import (
    resolve_html_scene_control_values,
)
from chi_rho_studio.media_library import MediaLibrary


CHECKSUM = "A1" * 32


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


def expect_manifest_error(
    root: Path,
    controls: list[dict],
) -> None:
    write_manifest(root, controls)
    try:
        load_html_scene_manifest(root)
    except HtmlSceneManifestError:
        return
    raise AssertionError(
        "Invalid repeatable CRS scene control was accepted"
    )


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    controls = [
        {
            "id": "heading",
            "type": "text",
            "label": "Page Heading",
            "default": "Announcements",
        },
        {
            "id": "slides",
            "type": "repeatable",
            "label": "Slides",
            "item_label": "Slide",
            "min_items": 1,
            "max_items": 25,
            "controls": [
                {
                    "id": "kind",
                    "type": "choice",
                    "label": "Type",
                    "options": [
                        "Text",
                        "Image",
                    ],
                    "default": "Text",
                },
                {
                    "id": "heading",
                    "type": "text",
                    "label": "Heading",
                    "default": "",
                },
                {
                    "id": "body",
                    "type": "multiline",
                    "label": "Text",
                    "default": "",
                },
            ],
            "default": [
                {
                    "kind": "Text",
                    "heading": "Welcome",
                    "body": "Sunday worship begins at 10:30 AM.",
                }
            ],
        },
    ]

    write_manifest(
        root / "valid",
        controls,
    )
    manifest = load_html_scene_manifest(
        root / "valid"
    )

    assert manifest is not None
    assert manifest["controls"] == controls

    # Repeatables create a structured value namespace.
    #
    # The row-level "heading" is therefore allowed even though a top-level
    # control also uses the ID "heading".
    stored = {
        "heading": "This Week",
        "slides": [
            {
                "kind": "Image",
                "heading": "Church Picnic",
                "body": "Saturday at noon",
            },
            {
                "kind": "Text",
                "heading": "Bible Study",
                "body": "Wednesday at 7 PM",
            },
            {
                "kind": "Text",
                "heading": "Choir Practice",
                "body": "Thursday at 6 PM",
            },
        ],
    }

    resolved = resolve_html_scene_control_values(
        manifest,
        stored,
    )

    assert resolved == stored

    # Array position is presentation order. Reordering must therefore survive
    # value resolution unchanged.
    reordered = {
        "heading": stored["heading"],
        "slides": [
            stored["slides"][2],
            stored["slides"][0],
            stored["slides"][1],
        ],
    }

    assert resolve_html_scene_control_values(
        manifest,
        reordered,
    ) == reordered

    # Declared defaults create the initial repeatable value.
    defaults = resolve_html_scene_control_values(
        manifest,
        {},
    )

    assert defaults == {
        "heading": "Announcements",
        "slides": [
            {
                "kind": "Text",
                "heading": "Welcome",
                "body": "Sunday worship begins at 10:30 AM.",
            }
        ],
    }

    # Structured repeatable values travel through live scene state.
    state = build_html_scene_state(
        controls=resolved,
        resolved_uses={},
    )

    assert state["controls"] == resolved
    assert state["controls"]["slides"][1]["heading"] == (
        "Bible Study"
    )

    # ...and through portable Bake provenance without flattening.
    bake = build_html_scene_bake_snapshot(
        package_checksum_sha256=CHECKSUM,
        entry_point="index.html",
        controls=resolved,
        resolved_uses={},
    )

    assert bake["controls"] == resolved
    assert [
        slide["heading"]
        for slide in bake["controls"]["slides"]
    ] == [
        "Church Picnic",
        "Bible Study",
        "Choir Practice",
    ]

    # Media Library persists structured repeatable values without flattening
    # or rejecting them as legacy scalar-only scene controls.
    media_root = root / "media-scene"
    write_manifest(
        media_root,
        controls,
    )
    (media_root / "index.html").write_text(
        "<!doctype html><title>Repeatable Test</title>",
        encoding="utf-8",
    )

    library = MediaLibrary(
        root / "library"
    )
    media = library.import_html(
        media_root / "index.html",
        "Repeatable Test",
    )

    updated = library.update_html_scene_values(
        media["id"],
        reordered,
    )

    assert updated["crs_scene_values"] == reordered

    reloaded = library.get(
        media["id"]
    )
    assert reloaded is not None
    assert reloaded["crs_scene_values"] == reordered

    # A repeatable requires row controls.
    expect_manifest_error(
        root / "missing-controls",
        [
            {
                "id": "slides",
                "type": "repeatable",
                "label": "Slides",
            }
        ],
    )

    expect_manifest_error(
        root / "empty-controls",
        [
            {
                "id": "slides",
                "type": "repeatable",
                "label": "Slides",
                "controls": [],
            }
        ],
    )

    # Row IDs must be unique inside one repeated item.
    expect_manifest_error(
        root / "duplicate-row-id",
        [
            {
                "id": "slides",
                "type": "repeatable",
                "controls": [
                    {
                        "id": "heading",
                        "type": "text",
                    },
                    {
                        "id": "heading",
                        "type": "multiline",
                    },
                ],
            }
        ],
    )

    # Bounds must describe a usable range.
    expect_manifest_error(
        root / "bad-range",
        [
            {
                "id": "slides",
                "type": "repeatable",
                "min_items": 5,
                "max_items": 2,
                "controls": [
                    {
                        "id": "heading",
                        "type": "text",
                    }
                ],
            }
        ],
    )


print(
    "CRS HTML scene repeatable-control contract tests passed."
)
