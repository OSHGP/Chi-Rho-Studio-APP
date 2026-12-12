from __future__ import annotations

import json
import tempfile
from pathlib import Path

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


with tempfile.TemporaryDirectory() as temporary:
    workspace = Path(temporary)

    # In the real application MediaLibrary.root is the /user-assets root.
    media_root = workspace / "media"
    library = MediaLibrary(media_root)

    source_root = workspace / "scene-source"
    source_root.mkdir()

    entry = source_root / "index.html"
    entry.write_text(
        "<!doctype html><html><body>Image Bake Status</body></html>",
        encoding="utf-8",
    )

    (
        source_root / CRS_SCENE_MANIFEST_FILENAME
    ).write_text(
        json.dumps(
            {
                "schema": CRS_SCENE_SCHEMA,
                "version": CRS_SCENE_VERSION,
                "uses": [],
                "controls": [
                    {
                        "id": "hero_image",
                        "type": "image",
                        "label": "Hero Image",
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    source = library.import_html(
        entry,
        "Image Bake Status",
    )

    selected = workspace / "selected.png"
    original_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"CRS-IMAGE-BAKE-STATUS"
    )
    selected.write_bytes(
        original_bytes
    )

    managed_url = (
        library.install_html_scene_image_asset(
            source["id"],
            selected,
        )
    )

    source = library.update_html_scene_values(
        source["id"],
        {
            "hero_image": managed_url,
        },
    )

    managed_path = (
        library.resolve_html_scene_image_asset(
            source["id"],
            managed_url,
        )
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=media_root,
            church_identity={},
            effective_theme={},
        )
        == HTML_SCENE_BAKE_STATUS_UNBAKED
    )

    baked = bake_html_scene_media(
        library,
        source["id"],
        user_assets_dir=media_root,
        church_identity={},
        effective_theme={},
    )

    assert baked["crs_scene_bake"]["controls"][
        "hero_image"
    ].startswith(
        "crs-bake-assets/scene-image-"
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=media_root,
            church_identity={},
            effective_theme={},
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # Changing only the bytes behind the same editable managed URL
    # must mark the published Bake stale.
    managed_path.write_bytes(
        original_bytes
        + b"-changed"
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=media_root,
            church_identity={},
            effective_theme={},
        )
        == HTML_SCENE_BAKE_STATUS_STALE
    )

    # Returning the exact bytes restores the exact content-addressed
    # Bake signature.
    managed_path.write_bytes(
        original_bytes
    )

    assert (
        html_scene_bake_status(
            library,
            source["id"],
            user_assets_dir=media_root,
            church_identity={},
            effective_theme={},
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )

    # The visible baked logical Media ID follows the same status contract.
    assert (
        html_scene_bake_status(
            library,
            baked["id"],
            user_assets_dir=media_root,
            church_identity={},
            effective_theme={},
        )
        == HTML_SCENE_BAKE_STATUS_CURRENT
    )


print(
    "CRS HTML scene image Bake-status contract tests passed."
)
