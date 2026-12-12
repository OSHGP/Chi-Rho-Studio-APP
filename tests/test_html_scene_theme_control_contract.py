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
    find_html_scene_theme_control,
    html_scene_theme_control_default,
    html_scene_theme_control_value_is_valid,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_bake import (
    assemble_html_scene_bake,
)
from chi_rho_studio.html_scene_values import (
    resolve_html_scene_control_values,
)
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.theme_data import DEFAULT_THEMES


def write_scene(
    root: Path,
    controls: list[dict],
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.html").write_text(
        "<!doctype html><title>Theme Scene</title>",
        encoding="utf-8",
    )
    (root / CRS_SCENE_MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "schema": CRS_SCENE_SCHEMA,
                "version": CRS_SCENE_VERSION,
                "uses": [
                    "theme.primary",
                    "theme.accent",
                    "theme.text_primary",
                ],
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
    write_scene(root, controls)
    try:
        load_html_scene_manifest(root)
    except HtmlSceneManifestError:
        return
    raise AssertionError(
        "Invalid CRS HTML Theme control was accepted"
    )


assert "theme" in CRS_SCENE_CONTROL_TYPES

with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    both_control = {
        "id": "theme",
        "type": "theme",
        "label": "Theme",
        "themes": [
            {
                "id": "default",
                "label": "HTML Default",
            },
            {
                "id": "royal_blue",
                "label": "Royal Blue",
            },
            {
                "id": "parchment",
                "label": "Parchment",
            },
        ],
        "allow_crs_themes": True,
        "default": "html:default",
    }

    write_scene(
        root / "both",
        [both_control],
    )
    manifest = load_html_scene_manifest(root / "both")
    assert manifest is not None
    assert manifest["controls"] == [both_control]

    theme_control = find_html_scene_theme_control(manifest)
    assert theme_control == both_control

    assert html_scene_theme_control_default(
        theme_control
    ) == "html:default"

    for value in (
        "html:default",
        "html:royal_blue",
        "html:parchment",
        "crs:media",
        "crs:royal",
        "crs:my_custom_theme",
    ):
        assert html_scene_theme_control_value_is_valid(
            theme_control,
            value,
        )

    for value in (
        "",
        "html:missing",
        "crs:",
        "crs:bad theme",
        "unknown",
        42,
    ):
        assert not html_scene_theme_control_value_is_valid(
            theme_control,
            value,
        )

    assert resolve_html_scene_control_values(
        manifest,
        {
            "theme": "html:parchment",
        },
    ) == {
        "theme": "html:parchment",
    }

    assert resolve_html_scene_control_values(
        manifest,
        {
            "theme": "crs:royal",
        },
    ) == {
        "theme": "crs:royal",
    }

    # Structurally invalid or stale HTML-preset values fall back to
    # the manifest default. Runtime Host-Theme existence is deliberately
    # resolved later because the manifest layer does not own Settings.
    assert resolve_html_scene_control_values(
        manifest,
        {
            "theme": "html:no_longer_declared",
        },
    ) == {
        "theme": "html:default",
    }

    # HTML-only scenes default to their first declared package preset
    # when the author omits an explicit default.
    html_only = {
        "id": "theme",
        "type": "theme",
        "themes": [
            {
                "id": "default",
                "label": "HTML Default",
            },
            {
                "id": "parchment",
                "label": "Parchment",
            },
        ],
    }
    write_scene(
        root / "html-only",
        [html_only],
    )
    html_manifest = load_html_scene_manifest(
        root / "html-only"
    )
    assert html_manifest is not None
    assert resolve_html_scene_control_values(
        html_manifest,
        {},
    ) == {
        "theme": "html:default",
    }

    # CRS-only scenes use the current Media Scene Theme by default.
    crs_only = {
        "id": "theme",
        "type": "theme",
        "label": "Theme",
        "allow_crs_themes": True,
    }
    write_scene(
        root / "crs-only",
        [crs_only],
    )
    crs_manifest = load_html_scene_manifest(
        root / "crs-only"
    )
    assert crs_manifest is not None
    crs_control = find_html_scene_theme_control(
        crs_manifest
    )
    assert crs_control is not None
    assert html_scene_theme_control_default(
        crs_control
    ) == "crs:media"
    assert resolve_html_scene_control_values(
        crs_manifest,
        {},
    ) == {
        "theme": "crs:media",
    }

    # A specific CRS Theme is a valid stored per-scene selection.
    # The manifest does not need to know whether that Host Theme exists.
    assert resolve_html_scene_control_values(
        crs_manifest,
        {
            "theme": "crs:royal",
        },
    ) == {
        "theme": "crs:royal",
    }

    # The package itself may default to Media Scene Theme, but not to a
    # specific Host Theme ID. Specific Host IDs are operator selections.
    expect_manifest_error(
        root / "specific-crs-default",
        [
            {
                "id": "theme",
                "type": "theme",
                "allow_crs_themes": True,
                "default": "crs:royal",
            }
        ],
    )

    expect_manifest_error(
        root / "no-theme-source",
        [
            {
                "id": "theme",
                "type": "theme",
            }
        ],
    )

    expect_manifest_error(
        root / "bad-allow-crs",
        [
            {
                "id": "theme",
                "type": "theme",
                "allow_crs_themes": "yes",
            }
        ],
    )

    expect_manifest_error(
        root / "duplicate-html-theme-id",
        [
            {
                "id": "theme",
                "type": "theme",
                "themes": [
                    {
                        "id": "default",
                        "label": "First",
                    },
                    {
                        "id": "default",
                        "label": "Second",
                    },
                ],
            }
        ],
    )

    expect_manifest_error(
        root / "unknown-html-default",
        [
            {
                "id": "theme",
                "type": "theme",
                "themes": [
                    {
                        "id": "default",
                        "label": "HTML Default",
                    }
                ],
                "default": "html:missing",
            }
        ],
    )

    # There is one effective Theme source for the scene, so a second
    # Theme selector is invalid even when hidden inside a layout group.
    expect_manifest_error(
        root / "two-theme-controls",
        [
            {
                "id": "theme",
                "type": "theme",
                "allow_crs_themes": True,
            },
            {
                "type": "group",
                "label": "Appearance",
                "controls": [
                    {
                        "id": "alternate_theme",
                        "type": "theme",
                        "themes": [
                            {
                                "id": "default",
                                "label": "HTML Default",
                            }
                        ],
                    }
                ],
            },
        ],
    )

    # Media persistence accepts a specific Host Theme ID as a scene-owned
    # value without changing or requiring the Host Theme library itself.
    library_root = root / "library"
    library = MediaLibrary(library_root)

    media = library.import_html(
        root / "both" / "index.html",
        "Theme Scene",
    )
    updated = library.update_html_scene_values(
        media["id"],
        {
            "theme": "crs:royal",
        },
    )
    assert updated["crs_scene_values"] == {
        "theme": "crs:royal",
    }

    # Bake freezes both the namespaced per-scene selector value and the
    # concrete resolved theme.* values supplied by CRS.
    royal_bake = assemble_html_scene_bake(
        updated,
        effective_theme=DEFAULT_THEMES["royal"],
    )
    assert royal_bake["controls"]["theme"] == "crs:royal"
    assert royal_bake["resolved_uses"] == {
        "theme.primary": "#4C285D",
        "theme.accent": "#C3A15C",
        "theme.text_primary": "#FFF5DF",
    }

    # An HTML-owned preset remains the control value delivered to the
    # package. Passive theme.* uses still have a deterministic CRS source;
    # the package decides to ignore them while its HTML preset is active.
    updated = library.update_html_scene_values(
        media["id"],
        {
            "theme": "html:parchment",
        },
    )
    html_bake = assemble_html_scene_bake(
        updated,
        effective_theme=DEFAULT_THEMES["sanctuary"],
    )
    assert html_bake["controls"]["theme"] == "html:parchment"
    assert set(html_bake["resolved_uses"]) == {
        "theme.primary",
        "theme.accent",
        "theme.text_primary",
    }


print("CRS HTML Theme control contract tests passed.")
