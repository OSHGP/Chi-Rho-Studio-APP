from __future__ import annotations

import copy

from chi_rho_studio.html_scene_bake import (
    CRS_SCENE_BAKE_SCHEMA,
    CRS_SCENE_BAKE_VERSION,
    HtmlSceneBakeError,
    assemble_html_scene_bake,
)
from chi_rho_studio.html_scene_values import (
    resolve_html_scene_control_values,
)
from chi_rho_studio.theme_data import DEFAULT_THEMES, normalize_theme


CHECKSUM = "B2" * 32


def expect_assembly_error(
    media: dict,
    *,
    church_identity: dict | None = None,
    effective_theme: dict | None = None,
    contains: str | None = None,
) -> None:
    try:
        assemble_html_scene_bake(
            media,
            church_identity=church_identity,
            effective_theme=effective_theme,
        )
    except HtmlSceneBakeError as error:
        if contains is not None:
            assert contains in str(error), str(error)
        return
    raise AssertionError("Invalid Bake assembly was accepted")


manifest = {
    "uses": [
        "church.name",
        "church.phone",
        "theme.accent",
        "theme.text_dark",
    ],
    "controls": [
        {
            "id": "headline",
            "type": "text",
            "default": "Welcome",
            "church_identity": True,
        },
        {
            "id": "giving_url",
            "type": "text",
            "church_identity": True,
        },
        {
            "id": "show_clock",
            "type": "checkbox",
            "default": True,
        },
        {
            "id": "layout",
            "type": "choice",
            "options": ["Classic", "Modern"],
            "default": "Modern",
        },
        {
            "id": "opacity",
            "type": "slider",
            "min": 0.2,
            "max": 1.0,
            "step": 0.05,
            "default": 0.75,
        },
        {
            "id": "subtitle",
            "type": "text",
        },
        {
            "id": "show_phone",
            "type": "checkbox",
        },
        {
            "id": "alignment",
            "type": "choice",
            "options": ["Left", "Center", "Right"],
        },
        {
            "id": "scale",
            "type": "slider",
            "min": 1,
            "max": 5,
        },
    ],
}

stored_values = {
    "headline": "Welcome to {CID.Name}",
    "giving_url": "{CID.Link.Giving.Offering}",
    # Missing checkbox uses its explicit default.
    "layout": "Not A Declared Option",
    "opacity": 99,
    # Unknown stale IDs are ignored.
    "retired_control": "old value",
}

expected_controls = {
    "headline": "Welcome to {CID.Name}",
    "giving_url": "{CID.Link.Giving.Offering}",
    "show_clock": True,
    "layout": "Modern",
    "opacity": 0.75,
    "subtitle": "",
    "show_phone": False,
    "alignment": "Left",
    "scale": 1,
}

assert resolve_html_scene_control_values(
    manifest,
    stored_values,
) == expected_controls

media = {
    "id": "workspace-local-id",
    "kind": "html",
    "title": "Sunday Scene",
    "source": {
        "type": "local_html",
        "root": "items/sunday-scene",
        "entry_point": "index.html",
    },
    "package_checksum_sha256": CHECKSUM,
    "crs_scene_manifest": copy.deepcopy(manifest),
    "crs_scene_values": copy.deepcopy(stored_values),
}

church_identity = {
    "name": "Example Church",
    "logo_url": "/user-assets/church_logo.png",
    "address": "",
    "phone": "555-0100",
    "bible_verse": "",
    "saying": "",
    "links": [
        {
            "id": "internal-giving-id",
            "name": "Offering",
            "type": "donation",
            "url": "https://example.test/give",
        },
    ],
}

effective_theme = dict(DEFAULT_THEMES["royal"])

media_before = copy.deepcopy(media)
church_before = copy.deepcopy(church_identity)
theme_before = copy.deepcopy(effective_theme)

snapshot = assemble_html_scene_bake(
    media,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

normalized_theme = normalize_theme(effective_theme)

expected_baked_controls = {
    **expected_controls,
    "headline": "Welcome to Example Church",
    "giving_url": "https://example.test/give",
}

assert snapshot == {
    "schema": CRS_SCENE_BAKE_SCHEMA,
    "version": CRS_SCENE_BAKE_VERSION,
    "source": {
        "package_checksum_sha256": CHECKSUM.lower(),
        "entry_point": "index.html",
    },
    "controls": expected_baked_controls,
    "resolved_uses": {
        "church.name": "Example Church",
        "church.phone": "555-0100",
        "theme.accent": normalized_theme["accent"],
        "theme.text_dark": normalized_theme["text_dark"],
    },
    "assets": {},
}

# Assembly is pure.
assert media == media_before
assert church_identity == church_before
assert effective_theme == theme_before
assert media["crs_scene_values"]["headline"] == (
    "Welcome to {CID.Name}"
)
assert media["crs_scene_values"]["giving_url"] == (
    "{CID.Link.Giving.Offering}"
)

# media_id/root/title are intentionally not part of the portable Bake identity.
assert "workspace-local-id" not in repr(snapshot)
assert "items/sunday-scene" not in repr(snapshot)
assert "Sunday Scene" not in repr(snapshot)

# Neutral scene-value resolution errors remain behind the Bake API boundary.
# A malformed control should surface as HtmlSceneBakeError from assembly,
# never leak HtmlSceneValueError to a Bake caller.
malformed_controls = copy.deepcopy(media)
malformed_layout = next(
    control
    for control in malformed_controls[
        "crs_scene_manifest"
    ]["controls"]
    if control.get("id") == "layout"
)
malformed_layout["options"] = []
expect_assembly_error(
    malformed_controls,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

malformed_cid = copy.deepcopy(media)
malformed_cid["crs_scene_values"]["headline"] = (
    "{CID.SomethingElse}"
)
expect_assembly_error(
    malformed_cid,
    church_identity=church_identity,
    effective_theme=effective_theme,
    contains=(
        "Bake could not resolve Church Identity references:"
    ),
)

missing_cid_value = copy.deepcopy(church_identity)
missing_cid_value["name"] = ""
expect_assembly_error(
    media,
    church_identity=missing_cid_value,
    effective_theme=effective_theme,
    contains="has no value",
)

stale_cid_link = copy.deepcopy(media)
stale_cid_link["crs_scene_values"]["giving_url"] = (
    "{CID.Link.Giving.Missing}"
)
expect_assembly_error(
    stale_cid_link,
    church_identity=church_identity,
    effective_theme=effective_theme,
    contains="does not match a saved link",
)

# An unsupported declared capability must fail before live presentation.
unsupported = copy.deepcopy(media)
unsupported["crs_scene_manifest"]["uses"].append(
    "church.future_value"
)
expect_assembly_error(
    unsupported,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

# A supported capability explicitly requested by the scene must resolve.
missing_church = copy.deepcopy(church_identity)
missing_church["phone"] = ""
expect_assembly_error(
    media,
    church_identity=missing_church,
    effective_theme=effective_theme,
)

expect_assembly_error(
    media,
    church_identity=church_identity,
    effective_theme=None,
)

# Ordinary HTML without a CRS scene manifest is not silently baked.
ordinary_html = copy.deepcopy(media)
ordinary_html.pop("crs_scene_manifest")
expect_assembly_error(
    ordinary_html,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

# Bake is HTML-only.
not_html = copy.deepcopy(media)
not_html["kind"] = "image"
expect_assembly_error(
    not_html,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

# Source identity remains mandatory.
missing_checksum = copy.deepcopy(media)
missing_checksum["package_checksum_sha256"] = ""
expect_assembly_error(
    missing_checksum,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

missing_entry = copy.deepcopy(media)
missing_entry["source"]["entry_point"] = ""
expect_assembly_error(
    missing_entry,
    church_identity=church_identity,
    effective_theme=effective_theme,
)

print("CRS HTML scene Bake assembly contract tests passed.")
