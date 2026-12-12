from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_scene_artifact import (
    _artifact_tree_sha256,
    build_html_scene_baked_entry,
    build_html_scene_baked_tree,
)
from chi_rho_studio.html_scene_bake import (
    HtmlSceneBakeError,
    assemble_html_scene_bake,
    normalize_html_scene_bake,
)
from chi_rho_studio.html_scene_manifest import (
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_state import (
    HtmlSceneStateError,
    build_html_scene_state,
)
from chi_rho_studio.html_scene_values import resolve_html_scene_control_values
from chi_rho_studio.theme_data import DEFAULT_THEMES
from chi_rho_studio.media_library import _html_scene_value_is_valid


manifest_source = {
    "schema": "chi-rho-studio.scene",
    "version": 1,
    "uses": ["theme.background", "theme.accent", "theme.text_primary"],
    "controls": [
        {
            "id": "theme", "type": "theme", "label": "Global Theme",
            "themes": [{"id": "default", "label": "HTML Default"}],
            "allow_crs_themes": True, "default": "html:default",
        },
        {
            "id": "slides", "type": "repeatable", "label": "Slides",
            "min_items": 1, "max_items": 10,
            "controls": [
                {"id": "title", "type": "text", "label": "Title"},
                {
                    "id": "slide_theme", "type": "theme_override",
                    "label": "Slide Theme",
                    "themes": [{"id": "default", "label": "HTML Default"}],
                    "allow_crs_themes": True, "default": "inherit",
                },
            ],
        },
    ],
}

with TemporaryDirectory() as temporary:
    root = Path(temporary)
    (root / "crs-scene.json").write_text(json.dumps(manifest_source))
    manifest = load_html_scene_manifest(root)
    assert manifest is not None

    old_values = {"slides": [{"title": "Old slide"}]}
    resolved_old = resolve_html_scene_control_values(manifest, old_values)
    assert resolved_old["slides"][0]["slide_theme"] == "inherit"

    slides_control = next(
        control for control in manifest["controls"]
        if control.get("id") == "slides"
    )
    assert _html_scene_value_is_valid(slides_control, resolved_old["slides"])
    assert _html_scene_value_is_valid(slides_control, [
        {"title": "Custom", "slide_theme": "crs:church_custom"}
    ])
    assert not _html_scene_value_is_valid(slides_control, [
        {"title": "Invalid", "slide_theme": "html:missing"}
    ])

    values = {
        "theme": "crs:media",
        "slides": [
            {"title": "Global", "slide_theme": "inherit"},
            {"title": "Custom", "slide_theme": "crs:church_custom"},
            {"title": "HTML", "slide_theme": "html:default"},
        ],
    }
    record = {
        "kind": "html", "crs_scene_manifest": manifest,
        "crs_scene_values": values,
        "package_checksum_sha256": "a" * 64,
        "source": {"entry_point": "index.html"},
    }
    custom = dict(DEFAULT_THEMES["harvest"], id="church_custom")
    media = DEFAULT_THEMES["sanctuary"]
    snapshot = assemble_html_scene_bake(
        record,
        effective_theme=media,
        media_theme=media,
        theme_profiles={"church_custom": custom},
    )
    palettes = snapshot["resolved_theme_overrides"]["slides.slide_theme"]
    assert palettes[0] is None
    assert palettes[1]["theme.accent"] == custom["accent"]
    assert palettes[2] is None
    assert snapshot["controls"]["slides"][1]["slide_theme"] == "crs:church_custom"

    state = build_html_scene_state(
        controls=snapshot["controls"],
        resolved_uses=snapshot["resolved_uses"],
        resolved_theme_overrides=snapshot["resolved_theme_overrides"],
    )
    assert state["resolved_theme_overrides"] == snapshot["resolved_theme_overrides"]
    baked_html = build_html_scene_baked_entry(
        "<!doctype html><html><body></body></html>", snapshot,
    )
    assert '"resolved_theme_overrides"' in baked_html
    assert custom["accent"] in baked_html

    (root / "index.html").write_text(
        "<!doctype html><html><body></body></html>"
    )
    portable_record = dict(
        record,
        package_checksum_sha256=_artifact_tree_sha256(root),
    )
    portable_snapshot = assemble_html_scene_bake(
        portable_record, effective_theme=media, media_theme=media,
        theme_profiles={"church_custom": custom},
    )
    with TemporaryDirectory() as published:
        user_assets = Path(published) / "assets"
        user_assets.mkdir()
        artifact = Path(published) / "artifact"
        portable = build_html_scene_baked_tree(
            root, portable_snapshot,
            user_assets_dir=user_assets,
            artifact_root=artifact,
        )
        assert portable["resolved_theme_overrides"] == (
            portable_snapshot["resolved_theme_overrides"]
        )
        assert not (artifact / "crs-scene.json").exists()
        assert custom["accent"] in (artifact / "index.html").read_text()

    removed_theme = assemble_html_scene_bake(
        record, effective_theme=media, media_theme=media, theme_profiles={},
    )
    assert removed_theme["resolved_theme_overrides"]["slides.slide_theme"][1] is None

    invalid = copy.deepcopy(snapshot)
    invalid["resolved_theme_overrides"]["slides.slide_theme"][1] = {
        "arbitrary.use": "#123456"
    }
    try:
        normalize_html_scene_bake(invalid)
    except HtmlSceneBakeError:
        pass
    else:
        raise AssertionError("Bake accepted an undeclared slide Theme use")

    invalid_state = copy.deepcopy(state)
    invalid_state["resolved_theme_overrides"]["slides.slide_theme"] = [
        {"theme.accent": ""}
    ]
    try:
        build_html_scene_state(
            controls=invalid_state["controls"],
            resolved_uses=invalid_state["resolved_uses"],
            resolved_theme_overrides=invalid_state["resolved_theme_overrides"],
        )
    except HtmlSceneStateError:
        pass
    else:
        raise AssertionError("Scene state accepted an empty slide Theme value")

    invalid_manifest = copy.deepcopy(manifest_source)
    invalid_manifest["controls"].append(
        {"id": "outside", "type": "theme_override", "label": "Wrong scope",
         "allow_crs_themes": True}
    )
    (root / "crs-scene.json").write_text(json.dumps(invalid_manifest))
    try:
        load_html_scene_manifest(root)
    except HtmlSceneManifestError:
        pass
    else:
        raise AssertionError("Manifest accepted a row Theme at top level")

print("HTML slide Theme override contract tests passed.")
