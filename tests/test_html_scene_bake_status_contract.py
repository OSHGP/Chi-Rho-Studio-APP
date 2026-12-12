from __future__ import annotations

import base64
import copy
import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_artifact import (
    build_html_scene_bake_signature,
)
from chi_rho_studio.html_scene_bake import (
    assemble_html_scene_bake,
)
from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.html_scene_publish import (
    HTML_SCENE_BAKE_STATUS_CURRENT,
    HTML_SCENE_BAKE_STATUS_STALE,
    HTML_SCENE_BAKE_STATUS_UNBAKED,
    bake_html_scene_media,
    html_scene_bake_status,
)
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.theme_data import (
    DEFAULT_THEMES,
)


def scene_manifest() -> dict:
    return {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": [
            "church.name",
            "church.logo",
            "theme.accent",
        ],
        "controls": [
            {
                "id": "headline",
                "type": "text",
                "default": "Give",
            }
        ],
    }


with tempfile.TemporaryDirectory() as temporary:
    workspace = Path(temporary)

    library = MediaLibrary(
        workspace / "media-library"
    )

    user_assets = workspace / "user-assets"
    user_assets.mkdir()

    logo_bytes = (
        b"\x89PNG\r\n\x1a\nCRS-BAKE-STATUS-LOGO"
    )
    logo_path = user_assets / "church_logo.png"
    logo_path.write_bytes(logo_bytes)

    source_tree = workspace / "tithes-source"
    source_tree.mkdir()

    source_entry = source_tree / "index.html"
    source_entry.write_text(
        "<!doctype html><html><body>Tithes</body></html>",
        encoding="utf-8",
    )

    (
        source_tree / CRS_SCENE_MANIFEST_FILENAME
    ).write_text(
        json.dumps(
            scene_manifest(),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    source = library.import_html(
        source_entry,
        "Tithes",
    )
    source = library.update_html_scene_values(
        source["id"],
        {"headline": "Give Online"},
    )

    church_identity = {
        "name": "Example Church",
        "logo_url": "/user-assets/church_logo.png",
    }
    theme = copy.deepcopy(
        DEFAULT_THEMES["royal"]
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_UNBAKED
    )

    first = bake_html_scene_media(
        library,
        source["id"],
        user_assets_dir=user_assets,
        church_identity=church_identity,
        effective_theme=theme,
    )

    # Pure signature calculation must exactly match the provenance produced by
    # a real Bake, without creating another artifact tree.
    current_source = library.get(source["id"])
    snapshot = assemble_html_scene_bake(
        current_source,
        church_identity=church_identity,
        effective_theme=theme,
    )
    managed_source_root = (
        library.root
        / current_source["source"]["root"]
    ).resolve()

    signature = build_html_scene_bake_signature(
        managed_source_root,
        snapshot,
        user_assets_dir=user_assets,
    )

    assert signature == first["crs_scene_bake"]

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # The visible baked logical ID resolves through the same status contract.
    assert (
        html_scene_bake_status(
            library,
            first["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # Changed scene controls make the published Bake stale.
    library.update_html_scene_values(
        source["id"],
        {"headline": "Give Securely"},
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    library.update_html_scene_values(
        source["id"],
        {"headline": "Give Online"},
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # Church Identity and Theme participate in the current Bake signature.
    changed_identity = dict(church_identity)
    changed_identity["name"] = "Another Church"

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=changed_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    changed_theme = copy.deepcopy(theme)
    changed_theme["accent"] = "#123456"

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=changed_theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    # Asset identity is content-based, not merely path-based.
    logo_path.write_bytes(
        b"\x89PNG\r\n\x1a\nCHANGED-LOGO-BYTES"
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    logo_path.write_bytes(logo_bytes)

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # A different representation of identical logo bytes resolves to the same
    # canonical portable Bake signature.
    data_identity = dict(church_identity)
    data_identity["logo_url"] = (
        "data:image/png;base64,"
        + base64.b64encode(
            logo_bytes
        ).decode("ascii")
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=data_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # An unexpected edit to the managed source tree invalidates the current
    # Bake even though the stored Media checksum has not changed.
    managed_entry = library.source_path(
        current_source
    )
    original_html = managed_entry.read_bytes()
    managed_entry.write_text(
        "<!doctype html><html><body>Changed source</body></html>",
        encoding="utf-8",
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    managed_entry.write_bytes(original_html)

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # A source with no published link is genuinely unbaked. Once a link exists,
    # a missing or malformed published record means Needs Re-Bake, not Unbaked.
    source_id = source["id"]
    baked_id = first["id"]

    library._items[source_id].pop(
        "crs_scene_baked_media_id",
        None,
    )
    assert (
        html_scene_bake_status(
            library,
            source_id,
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_UNBAKED
    )

    library._items[source_id][
        "crs_scene_baked_media_id"
    ] = "missing-baked-item"
    assert (
        html_scene_bake_status(
            library,
            source_id,
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    library._items[source_id][
        "crs_scene_baked_media_id"
    ] = baked_id
    original_bake = library._items[baked_id][
        "crs_scene_bake"
    ]
    library._items[baked_id][
        "crs_scene_bake"
    ] = None
    assert (
        html_scene_bake_status(
            library,
            source_id,
            user_assets_dir=user_assets,
            church_identity=church_identity,
            effective_theme=theme,
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )
    library._items[baked_id][
        "crs_scene_bake"
    ] = original_bake

    # Status calculation is read-only: no additional Media record or artifact
    # directory is created.
    assert len(library.list_items()) == 2
    assert {
        path.name
        for path in library.items_root.iterdir()
        if path.is_dir()
    } == {
        source["id"],
        first["id"],
    }


print(
    "CRS HTML scene Bake status contract tests passed."
)
