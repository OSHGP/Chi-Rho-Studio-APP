from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_artifact import (
    BAKED_SCENE_BOOTSTRAP_ATTRIBUTE,
)
from chi_rho_studio.html_scene_bake import (
    HtmlSceneBakeError,
)
from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.html_scene_publish import (
    bake_html_scene_media,
)
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.theme_data import (
    DEFAULT_THEMES,
    normalize_theme,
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

    # The current logo asset resolver validates the local asset contract and
    # MIME type. Exact image decoding belongs to the renderer, not this test.
    (user_assets / "church_logo.png").write_bytes(
        b"\x89PNG\r\n\x1a\nCRS-TEST-LOGO"
    )

    source_tree = workspace / "tithes-source"
    source_tree.mkdir()

    source_entry = source_tree / "index.html"
    source_entry.write_text(
        """<!doctype html>
<html>
<body>
  <main id="scene">Tithes template</main>
  <script>
    window.addEventListener("message", (event) => {
      if (event.data?.type === "chi-rho-scene-state") {
        window.receivedSceneState = event.data;
      }
    });
  </script>
</body>
</html>
""",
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
        {
            "headline": "Give Online",
        },
    )

    managed_source_entry = library.source_path(
        source
    )
    managed_source_root = (
        library.root / source["source"]["root"]
    ).resolve()

    source_entry_before = (
        managed_source_entry.read_bytes()
    )
    source_manifest_before = (
        managed_source_root
        / CRS_SCENE_MANIFEST_FILENAME
    ).read_bytes()

    theme = copy.deepcopy(
        DEFAULT_THEMES["royal"]
    )
    normalized_theme = normalize_theme(theme)

    first = bake_html_scene_media(
        library,
        source["id"],
        user_assets_dir=user_assets,
        church_identity={
            "name": "Example Church",
            "logo_url": "/user-assets/church_logo.png",
        },
        effective_theme=theme,
    )

    # C2E joins assembly -> tree construction -> stable publication.
    source_after_first = library.get(
        source["id"]
    )
    assert source_after_first is not None

    baked_id = source_after_first[
        "crs_scene_baked_media_id"
    ]

    assert first["id"] == baked_id
    assert len(library.list_items()) == 2

    # Editable source remains editable and byte-for-byte untouched.
    assert (
        managed_source_entry.read_bytes()
        == source_entry_before
    )
    assert (
        managed_source_root
        / CRS_SCENE_MANIFEST_FILENAME
    ).read_bytes() == source_manifest_before

    assert isinstance(
        source_after_first.get(
            "crs_scene_manifest"
        ),
        dict,
    )
    assert source_after_first[
        "crs_scene_values"
    ] == {
        "headline": "Give Online",
    }

    # Published artifact is ordinary HTML and owns portable Bake state.
    assert "crs_scene_manifest" not in first
    assert "crs_scene_values" not in first

    portable_bake = first["crs_scene_bake"]

    assert portable_bake["controls"] == {
        "headline": "Give Online",
    }
    assert portable_bake["resolved_uses"][
        "church.name"
    ] == "Example Church"
    assert portable_bake["resolved_uses"][
        "theme.accent"
    ] == normalized_theme["accent"]

    logo_use = portable_bake["resolved_uses"][
        "church.logo"
    ]

    assert logo_use.startswith(
        "crs-bake-assets/church-logo-"
    )
    assert logo_use.endswith(".png")

    logo_asset = portable_bake["assets"][
        "church.logo"
    ]
    assert logo_asset[
        "package_path"
    ] == logo_use
    assert logo_asset[
        "mime_type"
    ] == "image/png"

    baked_entry = library.source_path(first)
    baked_root = (
        library.root / first["source"]["root"]
    ).resolve()

    assert not (
        baked_root / CRS_SCENE_MANIFEST_FILENAME
    ).exists()

    assert (
        baked_root / logo_use
    ).is_file()

    baked_html = baked_entry.read_text(
        encoding="utf-8"
    )

    marker = (
        f"<script "
        f"{BAKED_SCENE_BOOTSTRAP_ATTRIBUTE}>"
    )
    assert baked_html.count(marker) == 1
    assert '"headline":"Give Online"' in baked_html
    assert (
        '"church.name":"Example Church"'
        in baked_html
    )
    assert (
        normalized_theme["accent"]
        in baked_html
    )
    assert "/user-assets/church_logo.png" not in baked_html

    first_added_at = first["added_at"]
    first_managed_root = first[
        "source"
    ]["root"]

    # Editing Media state does not alter the editable HTML tree checksum, and
    # Re-Bake republishes into the same stable baked Media item.
    library.update_html_scene_values(
        source["id"],
        {
            "headline": "Give Securely Online",
        },
    )

    second = bake_html_scene_media(
        library,
        source["id"],
        user_assets_dir=user_assets,
        church_identity={
            "name": "Updated Church",
            "logo_url": "/user-assets/church_logo.png",
        },
        effective_theme=theme,
    )

    assert second["id"] == baked_id
    assert second["added_at"] == first_added_at
    assert second["source"]["root"] == first_managed_root
    assert len(library.list_items()) == 2

    second_html = library.source_path(
        second
    ).read_text(
        encoding="utf-8"
    )

    assert (
        '"headline":"Give Securely Online"'
        in second_html
    )
    assert (
        '"church.name":"Updated Church"'
        in second_html
    )
    assert '"headline":"Give Online"' not in second_html
    assert (
        '"church.name":"Example Church"'
        not in second_html
    )

    # A failed orchestration attempt does not replace the last good Bake.
    good_record_before_failure = copy.deepcopy(
        second
    )
    good_html_before_failure = (
        library.source_path(second).read_bytes()
    )

    try:
        bake_html_scene_media(
            library,
            source["id"],
            user_assets_dir=user_assets,
            church_identity={
                "name": "",
                "logo_url": "/user-assets/church_logo.png",
            },
            effective_theme=theme,
        )
    except HtmlSceneBakeError:
        pass
    else:
        raise AssertionError(
            "Bake orchestration accepted missing required Church Identity."
        )

    after_failure = library.get(baked_id)

    assert after_failure == good_record_before_failure
    assert (
        library.source_path(
            after_failure
        ).read_bytes()
        == good_html_before_failure
    )

    # Only the editable source and its one stable baked artifact are managed.
    item_directories = {
        path.name
        for path in library.items_root.iterdir()
        if path.is_dir()
    }

    assert item_directories == {
        source["id"],
        baked_id,
    }

    # The local source -> baked relationship and portable Bake provenance
    # survive a normal Media Library reload.
    reloaded = MediaLibrary(library.root)

    reloaded_source = reloaded.get(
        source["id"]
    )
    reloaded_baked = reloaded.get(
        baked_id
    )

    assert reloaded_source is not None
    assert reloaded_baked is not None
    assert (
        reloaded_source[
            "crs_scene_baked_media_id"
        ]
        == baked_id
    )
    assert (
        reloaded_baked["crs_scene_bake"]
        == second["crs_scene_bake"]
    )


print(
    "CRS HTML scene publication orchestration contract tests passed."
)
