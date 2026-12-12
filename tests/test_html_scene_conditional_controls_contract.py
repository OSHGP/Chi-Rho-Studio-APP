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
        root
        / CRS_SCENE_MANIFEST_FILENAME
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


def expect_error(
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
        "Invalid visible_when condition was accepted"
    )


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    controls = [
        {
            "id": "mode",
            "type": "choice",
            "label": "Type",
            "options": [
                "Plain Text",
                "Markdown",
                "Image",
            ],
            "default": "Plain Text",
        },
        {
            "id": "title",
            "type": "text",
            "label": "Title",
            "visible_when": {
                "control": "mode",
                "equals": "Plain Text",
            },
            "default": "Service Times",
        },
        {
            "id": "markdown",
            "type": "markdown",
            "label": "Markdown",
            "visible_when": {
                "control": "mode",
                "equals": "Markdown",
            },
            "default": "## Announcement",
        },
        {
            "id": "background",
            "type": "image",
            "label": "Background Image",
            "visible_when": {
                "control": "mode",
                "not_equals": "Image",
            },
        },
        {
            "id": "image",
            "type": "image",
            "label": "Image",
            "visible_when": {
                "control": "mode",
                "equals": "Image",
            },
        },
        {
            "id": "advanced",
            "type": "checkbox",
            "label": "Advanced",
            "default": False,
        },
        {
            "id": "duration",
            "type": "spinbox",
            "label": "Duration",
            "min": 1,
            "max": 60,
            "default": 5,
            "visible_when": {
                "control": "advanced",
                "equals": True,
            },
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
                    "id": "type",
                    "type": "choice",
                    "label": "Type",
                    "options": [
                        "Plain Text",
                        "Markdown",
                        "Image",
                    ],
                    "default": "Plain Text",
                },
                {
                    "id": "title",
                    "type": "text",
                    "label": "Title",
                    "visible_when": {
                        "control": "type",
                        "equals": "Plain Text",
                    },
                    "default": "",
                },
                {
                    "id": "markdown",
                    "type": "markdown",
                    "label": "Markdown",
                    "visible_when": {
                        "control": "type",
                        "equals": "Markdown",
                    },
                    "default": "",
                },
                {
                    "id": "background",
                    "type": "image",
                    "label": "Background Image",
                    "visible_when": {
                        "control": "type",
                        "not_equals": "Image",
                    },
                },
                {
                    "id": "image",
                    "type": "image",
                    "label": "Image",
                    "visible_when": {
                        "control": "type",
                        "equals": "Image",
                    },
                },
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

    # Visibility is native authoring UI metadata only. Hidden values are
    # deliberately retained in scene state so changing a controlling choice
    # never destroys previously authored content.
    stored = {
        "mode": "Image",
        "title": "Keep this title",
        "markdown": "Keep this Markdown",
        "background": "",
        "image": "",
        "advanced": False,
        "duration": 15,
        "slides": [
            {
                "type": "Image",
                "title": "Keep row title",
                "markdown": "Keep row Markdown",
                "background": "",
                "image": "",
            }
        ],
    }

    assert resolve_html_scene_control_values(
        manifest,
        stored,
    ) == stored

    # A later-declared sibling may also be the controller because validation
    # occurs against the complete declared controls array.
    later_controller = [
        {
            "id": "body",
            "type": "multiline",
            "visible_when": {
                "control": "enabled",
                "equals": True,
            },
        },
        {
            "id": "enabled",
            "type": "checkbox",
            "default": True,
        },
    ]

    write_manifest(
        root / "later-controller",
        later_controller,
    )
    assert load_html_scene_manifest(
        root / "later-controller"
    ) is not None

    # Controller must exist in the same declared controls array.
    expect_error(
        root / "missing-controller",
        [
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "type",
                    "equals": "Plain Text",
                },
            }
        ],
    )

    # A control cannot condition itself.
    expect_error(
        root / "self-controller",
        [
            {
                "id": "enabled",
                "type": "checkbox",
                "visible_when": {
                    "control": "enabled",
                    "equals": True,
                },
            }
        ],
    )

    # v1 controllers are deliberately limited to choice and checkbox.
    expect_error(
        root / "wrong-controller-type",
        [
            {
                "id": "mode",
                "type": "text",
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "mode",
                    "equals": "Plain Text",
                },
            },
        ],
    )

    # Choice conditions must name a declared option.
    expect_error(
        root / "bad-choice-value",
        [
            {
                "id": "mode",
                "type": "choice",
                "options": [
                    "Text",
                    "Image",
                ],
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "mode",
                    "equals": "Video",
                },
            },
        ],
    )

    # Checkbox conditions require a JSON boolean.
    expect_error(
        root / "bad-checkbox-value",
        [
            {
                "id": "enabled",
                "type": "checkbox",
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "enabled",
                    "equals": "true",
                },
            },
        ],
    )

    # Exactly one equality operator is required.
    expect_error(
        root / "both-operators",
        [
            {
                "id": "mode",
                "type": "choice",
                "options": [
                    "Text",
                    "Image",
                ],
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "mode",
                    "equals": "Text",
                    "not_equals": "Image",
                },
            },
        ],
    )

    expect_error(
        root / "missing-operator",
        [
            {
                "id": "mode",
                "type": "choice",
                "options": [
                    "Text",
                    "Image",
                ],
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "mode",
                },
            },
        ],
    )

    # not_equals uses the same controller/value validation as equals.
    expect_error(
        root / "bad-not-equals-choice",
        [
            {
                "id": "mode",
                "type": "choice",
                "options": [
                    "Text",
                    "Image",
                ],
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "mode",
                    "not_equals": "Video",
                },
            },
        ],
    )

    expect_error(
        root / "bad-not-equals-checkbox",
        [
            {
                "id": "enabled",
                "type": "checkbox",
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "enabled",
                    "not_equals": "false",
                },
            },
        ],
    )

    # No expression language is introduced by this checkpoint.
    expect_error(
        root / "unsupported-condition-property",
        [
            {
                "id": "enabled",
                "type": "checkbox",
            },
            {
                "id": "title",
                "type": "text",
                "visible_when": {
                    "control": "enabled",
                    "equals": True,
                    "or": [],
                },
            },
        ],
    )

    # A controller may exist elsewhere in the scene value scope, but
    # visible_when may only reference a direct sibling in this controls array.
    expect_error(
        root / "cross-group-controller",
        [
            {
                "id": "enabled",
                "type": "checkbox",
                "default": True,
            },
            {
                "type": "group",
                "label": "Group",
                "controls": [
                    {
                        "id": "title",
                        "type": "text",
                        "visible_when": {
                            "control": "enabled",
                            "equals": True,
                        },
                    }
                ],
            },
        ],
    )


print(
    "CRS HTML scene conditional-control contract tests passed."
)
