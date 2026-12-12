from __future__ import annotations

import copy
import json

from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.html_scene_bake import (
    CRS_SCENE_BAKE_SCHEMA,
    CRS_SCENE_BAKE_VERSION,
    HtmlSceneBakeError,
    build_html_scene_bake_snapshot,
    normalize_html_scene_bake,
)


CHECKSUM = "A1" * 32


def expect_error(value: object) -> None:
    try:
        normalize_html_scene_bake(value)
    except HtmlSceneBakeError:
        return
    raise AssertionError(
        f"Invalid Bake snapshot was accepted: {value!r}"
    )


snapshot = build_html_scene_bake_snapshot(
    package_checksum_sha256=CHECKSUM,
    entry_point=r"slides\index.html",
    controls={
        "headline": "Sunday Worship",
        "show_phone": True,
        "layout": "Classic",
        "opacity": 0.65,
    },
    resolved_uses={
        "church.name": "Example Church",
        "theme.accent": "#C3A15C",
        "theme.display_font_family": (
            "'Palatino Linotype', Palatino, Georgia, serif"
        ),
    },
)

assert snapshot == {
    "schema": CRS_SCENE_BAKE_SCHEMA,
    "version": CRS_SCENE_BAKE_VERSION,
    "source": {
        "package_checksum_sha256": CHECKSUM.lower(),
        "entry_point": "slides/index.html",
    },
    "controls": {
        "headline": "Sunday Worship",
        "show_phone": True,
        "layout": "Classic",
        "opacity": 0.65,
    },
    "resolved_uses": {
        "church.name": "Example Church",
        "theme.accent": "#C3A15C",
        "theme.display_font_family": (
            "'Palatino Linotype', Palatino, Georgia, serif"
        ),
    },
    "assets": {},
}

# Snapshot is ordinary portable JSON data.
assert json.loads(json.dumps(snapshot)) == snapshot

# Re-normalization is deterministic.
assert normalize_html_scene_bake(snapshot) == snapshot

# The exact HTML package tree and entry document form source identity.
for bad_checksum in (
    "",
    "1234",
    "G1" * 32,
):
    invalid = copy.deepcopy(snapshot)
    invalid["source"]["package_checksum_sha256"] = bad_checksum
    expect_error(invalid)

for bad_entry in (
    "",
    "../index.html",
    "/index.html",
    r"C:\scene\index.html",
    "index.txt",
):
    invalid = copy.deepcopy(snapshot)
    invalid["source"]["entry_point"] = bad_entry
    expect_error(invalid)

# Runtime/browser/cache information is not part of the portable contract.
invalid = copy.deepcopy(snapshot)
invalid["runtime_url"] = "/user-assets/example/index.html"
expect_error(invalid)

invalid = copy.deepcopy(snapshot)
invalid["source"]["media_id"] = "workspace-specific-id"
expect_error(invalid)

# Current CRS scene controls bake only scalar values.
for bad_control in (
    None,
    ["not", "scalar"],
    {"not": "scalar"},
    float("inf"),
    float("nan"),
):
    invalid = copy.deepcopy(snapshot)
    invalid["controls"]["headline"] = bad_control
    expect_error(invalid)

invalid = copy.deepcopy(snapshot)
invalid["controls"]["not a valid id"] = "value"
expect_error(invalid)

# Only currently supported passive uses may enter a completed Bake snapshot.
invalid = copy.deepcopy(snapshot)
invalid["resolved_uses"]["future.capability"] = "future"
expect_error(invalid)

invalid = copy.deepcopy(snapshot)
invalid["resolved_uses"]["church.address"] = ""
expect_error(invalid)

# Required Bake assets are explicit portable provenance, not runtime URLs.
invalid = copy.deepcopy(snapshot)
invalid["assets"]["future.asset"] = {
    "package_path": "assets/future.png",
    "checksum_sha256": "11" * 32,
    "mime_type": "image/png",
}
expect_error(invalid)

invalid = copy.deepcopy(snapshot)
invalid["assets"]["church.logo"] = {
    "package_path": "../church-logo.png",
    "checksum_sha256": "11" * 32,
    "mime_type": "image/png",
}
invalid["resolved_uses"]["church.logo"] = "church-logo.png"
expect_error(invalid)

# Asset metadata cannot disguise a remaining remote/runtime dependency.
invalid = copy.deepcopy(snapshot)
invalid["resolved_uses"]["church.logo"] = (
    "https://example.invalid/logo.png"
)
invalid["assets"]["church.logo"] = {
    "package_path": "crs-bake-assets/church-logo.png",
    "checksum_sha256": "11" * 32,
    "mime_type": "image/png",
}
expect_error(invalid)

# The portable resolved use and package path must identify the same file
# relative to the HTML entry point.
invalid = build_html_scene_bake_snapshot(
    package_checksum_sha256=CHECKSUM,
    entry_point="slides/index.html",
    resolved_uses={
        "church.logo": "crs-bake-assets/church-logo.png",
    },
)
invalid["assets"]["church.logo"] = {
    "package_path": "slides/somewhere-else/church-logo.png",
    "checksum_sha256": "11" * 32,
    "mime_type": "image/png",
}
expect_error(invalid)

# Bake provenance belongs to the baked HTML Media artifact, not to a queue
# occurrence. Media normalization preserves the portable snapshot unchanged.
artifact_record = {
    "id": "baked-scene",
    "title": "Baked Scene",
    "kind": "html",
    "source": {
        "type": "local_html",
        "root": "items/baked-scene",
        "entry_point": "index.html",
    },
    "package_checksum_sha256": "C3" * 32,
    "crs_scene_bake": copy.deepcopy(snapshot),
}

normalized_artifact = MediaLibrary._normalize_item(artifact_record)

assert normalized_artifact["crs_scene_bake"] == snapshot

# Workspace-local Media identity and renderer/runtime state remain outside the
# portable Bake snapshot itself.
assert "media_id" not in snapshot
assert "runtime_url" not in snapshot
assert "root" not in snapshot["source"]

# Re-Bake provenance changes deterministically when a resolved input changes.
rebaked_snapshot = copy.deepcopy(snapshot)
rebaked_snapshot["controls"]["headline"] = "Evening Worship"

assert normalize_html_scene_bake(rebaked_snapshot) != snapshot

print("CRS HTML scene Bake contract tests passed.")
