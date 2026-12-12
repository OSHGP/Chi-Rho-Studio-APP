from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_CONTROL_TYPES,
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_SUPPORTED_USES,
    CRS_SCENE_THEME_USES,
    CRS_SCENE_VERSION,
    HtmlSceneManifestError,
    load_html_scene_manifest,
    partition_html_scene_uses,
    resolve_html_scene_church_uses,
    resolve_html_scene_theme_uses,
)
from chi_rho_studio.theme_data import DEFAULT_THEMES


def write_manifest(root: Path, manifest: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / CRS_SCENE_MANIFEST_FILENAME).write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )


def manifest(
    *,
    uses: list[str] | None = None,
    controls: list | None = None,
) -> dict:
    return {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": list(uses or []),
        "controls": list(controls or []),
    }


def expect_error(root: Path, value: dict) -> None:
    write_manifest(root, value)

    try:
        load_html_scene_manifest(root)
    except HtmlSceneManifestError:
        return

    raise AssertionError(
        f"Invalid CRS scene manifest was accepted: {root.name}"
    )


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    assert CRS_SCENE_THEME_USES == frozenset(
        {
            "theme.primary",
            "theme.secondary",
            "theme.accent",
            "theme.accent_secondary",
            "theme.background",
            "theme.background_alt",
            "theme.card_background",
            "theme.card_border",
            "theme.text_primary",
            "theme.text_secondary",
            "theme.text_dark",
            "theme.shadow",
            "theme.font_family",
            "theme.display_font_family",
        }
    )

    assert CRS_SCENE_SUPPORTED_USES == frozenset(
        {
            "church.name",
            "church.logo",
            "church.address",
            "church.phone",
            "church.bible_verse",
            "church.saying",
        }
    ) | CRS_SCENE_THEME_USES

    assert CRS_SCENE_CONTROL_TYPES == frozenset(
        {
            "text",
            "multiline",
            "markdown",
            "image",
            "audio",
            "theme",
            "theme_override",
            "checkbox",
            "choice",
            "slider",
            "spinbox",
            "group",
            "repeatable",
        }
    )

    # Passive uses are distinct from operator controls. Unknown uses remain
    # preserved for later compatibility/Bake validation.
    uses_root = root / "uses"
    write_manifest(
        uses_root,
        manifest(
            uses=[
                "church.name",
                "theme.accent",
                "theme.accent_secondary",
                "theme.text_dark",
                "theme.display_font_family",
                "future.capability",
                "theme.future_value",
                "church.saying",
            ],
        ),
    )

    loaded = load_html_scene_manifest(uses_root)
    assert loaded is not None

    supported, unsupported = partition_html_scene_uses(loaded)

    assert supported == [
        "church.name",
        "theme.accent",
        "theme.accent_secondary",
        "theme.text_dark",
        "theme.display_font_family",
        "church.saying",
    ]
    assert unsupported == [
        "future.capability",
        "theme.future_value",
    ]
    assert loaded["uses"] == [
        "church.name",
        "theme.accent",
        "theme.accent_secondary",
        "theme.text_dark",
        "theme.display_font_family",
        "future.capability",
        "theme.future_value",
        "church.saying",
    ]

    # Church Identity resolution is opt-in and pure. Public HTML capability
    # names map onto the existing workspace-owned identity storage fields.
    church_manifest = manifest(
        uses=[
            "church.name",
            "church.logo",
            "church.address",
            "church.phone",
            "church.bible_verse",
            "church.saying",
            "theme.accent",
            "church.future_value",
        ]
    )
    resolved_church = resolve_html_scene_church_uses(
        church_manifest,
        {
            "name": "  Example Church  ",
            "logo_url": " /user-assets/church_logo.png ",
            "address": "   ",
            "phone": " 555-0100 ",
            "bible_verse": " John 3:16 ",
            "saying": " Soli Deo Gloria ",
        },
    )

    assert resolved_church == {
        "church.name": "Example Church",
        "church.logo": "/user-assets/church_logo.png",
        "church.phone": "555-0100",
        "church.bible_verse": "John 3:16",
        "church.saying": "Soli Deo Gloria",
    }

    # Blank declared inputs remain unresolved for later Bake validation.
    assert "church.address" not in resolved_church

    # Other capability families and unknown future Church values are untouched.
    assert "theme.accent" not in resolved_church
    assert "church.future_value" not in resolved_church

    assert resolve_html_scene_church_uses(
        None,
        {
            "name": "Example Church",
        },
    ) == {}

    assert resolve_html_scene_church_uses(
        church_manifest,
        None,
    ) == {}

    # Theme resolution is opt-in and pure. Only declared, currently supported
    # theme.* values are returned; Church Identity and unknown future uses are
    # left for their own resolver/Bake validation.
    royal = dict(DEFAULT_THEMES["royal"])
    royal["accent"] = "#abcdef"
    royal["accent_secondary"] = "#aabbcc"
    royal["future_value"] = "#112233"

    resolved_theme = resolve_html_scene_theme_uses(
        loaded,
        royal,
    )

    assert resolved_theme == {
        "theme.accent": "#ABCDEF",
        "theme.accent_secondary": "#AABBCC",
        "theme.text_dark": "#1B111D",
        "theme.display_font_family": (
            "'Palatino Linotype', Palatino, Georgia, serif"
        ),
    }

    assert "church.name" not in resolved_theme
    assert "theme.future_value" not in resolved_theme
    assert "theme.primary" not in resolved_theme

    # An older palette can resolve a declared second accent through Accent.
    without_secondary = dict(royal)
    del without_secondary["accent_secondary"]
    secondary_only = manifest(uses=["theme.accent_secondary"])
    assert resolve_html_scene_theme_uses(secondary_only, without_secondary) == {
        "theme.accent_secondary": "#ABCDEF",
    }

    # A scene with no Theme opt-ins receives no Theme values even when a
    # perfectly valid CRS Theme is available.
    assert resolve_html_scene_theme_uses(
        manifest(
            uses=[
                "church.name",
                "church.saying",
            ]
        ),
        royal,
    ) == {}

    # Ordinary/non-CRS HTML has no manifest and therefore resolves nothing.
    assert resolve_html_scene_theme_uses(
        None,
        royal,
    ) == {}

    # Resolution requires an applicable Theme object. It must not invent one
    # merely because the scene declared Theme support.
    assert resolve_html_scene_theme_uses(
        loaded,
        None,
    ) == {}

    # The deliberately small operator-control vocabulary validates and
    # normalizes independently from passive uses.
    controls_root = root / "controls"
    write_manifest(
        controls_root,
        manifest(
            controls=[
                {
                    "id": "headline",
                    "type": "text",
                    "label": "Headline",
                    "default": "Welcome",
                },
                {
                    "id": "show_phone",
                    "type": "checkbox",
                    "label": "Show phone",
                    "default": True,
                },
                {
                    "id": "layout",
                    "type": "choice",
                    "label": "Layout",
                    "options": [
                        "Classic",
                        "Minimal",
                    ],
                    "default": "Minimal",
                },
                {
                    "id": "opacity",
                    "type": "slider",
                    "label": "Opacity",
                    "min": 0,
                    "max": 1,
                    "step": 0.1,
                    "default": 0.8,
                },
            ],
        ),
    )

    loaded = load_html_scene_manifest(controls_root)
    assert loaded is not None

    assert loaded["controls"] == [
        {
            "id": "headline",
            "type": "text",
            "label": "Headline",
            "default": "Welcome",
        },
        {
            "id": "show_phone",
            "type": "checkbox",
            "label": "Show phone",
            "default": True,
        },
        {
            "id": "layout",
            "type": "choice",
            "label": "Layout",
            "options": [
                "Classic",
                "Minimal",
            ],
            "default": "Minimal",
        },
        {
            "id": "opacity",
            "type": "slider",
            "label": "Opacity",
            "min": 0,
            "max": 1,
            "step": 0.1,
            "default": 0.8,
        },
    ]

    # Minimal valid controls remain minimal; UI defaults belong to the
    # later Media Details implementation rather than the manifest parser.
    minimal_root = root / "minimal"
    write_manifest(
        minimal_root,
        manifest(
            controls=[
                {
                    "id": "caption",
                    "type": "text",
                },
                {
                    "id": "enabled",
                    "type": "checkbox",
                },
                {
                    "id": "layout",
                    "type": "choice",
                    "options": ["One", "Two"],
                },
                {
                    "id": "amount",
                    "type": "slider",
                    "min": 10,
                    "max": 20,
                },
            ],
        ),
    )

    loaded = load_html_scene_manifest(minimal_root)
    assert loaded is not None

    assert loaded["controls"] == [
        {
            "id": "caption",
            "type": "text",
        },
        {
            "id": "enabled",
            "type": "checkbox",
        },
        {
            "id": "layout",
            "type": "choice",
            "options": ["One", "Two"],
        },
        {
            "id": "amount",
            "type": "slider",
            "min": 10,
            "max": 20,
        },
    ]

    expect_error(
        root / "unsupported-type",
        manifest(
            controls=[
                {
                    "id": "mystery",
                    "type": "color-picker",
                }
            ],
        ),
    )

    expect_error(
        root / "duplicate-id",
        manifest(
            controls=[
                {
                    "id": "headline",
                    "type": "text",
                },
                {
                    "id": "headline",
                    "type": "checkbox",
                },
            ],
        ),
    )

    expect_error(
        root / "bad-choice",
        manifest(
            controls=[
                {
                    "id": "layout",
                    "type": "choice",
                    "options": ["Classic", "Minimal"],
                    "default": "Unknown",
                }
            ],
        ),
    )

    expect_error(
        root / "bad-slider",
        manifest(
            controls=[
                {
                    "id": "opacity",
                    "type": "slider",
                    "min": 0,
                    "max": 1,
                    "default": 2,
                }
            ],
        ),
    )

    expect_error(
        root / "typo",
        manifest(
            controls=[
                {
                    "id": "headline",
                    "type": "text",
                    "defualt": "Welcome",
                }
            ],
        ),
    )


print("CRS HTML scene capability contract tests passed.")
