from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.html_scene_publish import (
    bake_html_scene_media,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
)
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    # --------------------------------------------------------
    # Host editable CRS scene.
    # --------------------------------------------------------

    host_library = MediaLibrary(
        root / "host-media"
    )

    source_tree = (
        root / "scene-source"
    )
    source_tree.mkdir()

    source_entry = (
        source_tree / "index.html"
    )
    source_entry.write_text(
        """<!doctype html>
<html>
<body>
<div id="scene">Portable image scene</div>
<script>
window.addEventListener("message", (event) => {
    window.latestSceneState = event.data;
});
</script>
</body>
</html>
""",
        encoding="utf-8",
    )

    (
        source_tree
        / CRS_SCENE_MANIFEST_FILENAME
    ).write_text(
        json.dumps(
            {
                "schema": (
                    CRS_SCENE_SCHEMA
                ),
                "version": (
                    CRS_SCENE_VERSION
                ),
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

    source = host_library.import_html(
        source_entry,
        "Portable Image Scene",
    )

    selected_image = (
        root / "selected.png"
    )
    image_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"CRS-PORTABLE-SCENE-IMAGE"
    )
    selected_image.write_bytes(
        image_bytes
    )

    managed_url = (
        host_library
        .install_html_scene_image_asset(
            source["id"],
            selected_image,
        )
    )

    managed_path = (
        host_library
        .resolve_html_scene_image_asset(
            source["id"],
            managed_url,
        )
    )

    host_library.update_html_scene_values(
        source["id"],
        {
            "hero_image": managed_url,
        },
    )

    # --------------------------------------------------------
    # Bake owns a portable copy inside its HTML tree.
    # --------------------------------------------------------

    baked = bake_html_scene_media(
        host_library,
        source["id"],
        user_assets_dir=host_library.root,
        church_identity={},
        effective_theme={},
    )

    baked_image = (
        baked["crs_scene_bake"][
            "controls"
        ]["hero_image"]
    )

    assert baked_image.startswith(
        "crs-bake-assets/"
        "scene-image-"
    )
    assert baked_image.endswith(
        ".png"
    )

    baked_root = (
        host_library.root
        / baked["source"]["root"]
    ).resolve()

    baked_image_path = (
        baked_root
        / baked_image
    )

    assert (
        baked_image_path.read_bytes()
        == image_bytes
    )

    baked_html = (
        host_library.source_path(
            baked
        ).read_text(
            encoding="utf-8",
        )
    )

    assert baked_image in baked_html
    assert (
        "/user-assets/"
        "html-scene-assets/"
        not in baked_html
    )

    # --------------------------------------------------------
    # Queue only the published ordinary HTML artifact.
    # --------------------------------------------------------

    baked_url = (
        host_library.source_url(
            baked
        )
    )

    queue_item = {
        "type": "media",
        "reference": (
            "Portable Image Scene"
        ),
        "translation": "",
        "direction": "ltr",
        "verses": [],
        "media_id": baked["id"],
        "media_kind": "html",
        "media_url": baked_url,
        "html_url": baked_url,
        "source_snapshot": dict(
            baked["source"]
        ),
    }

    plan_path = (
        root
        / "portable-image-scene.chirho"
    )

    saved = save_service_plan(
        plan_path,
        name="Portable Image Scene",
        queue=[queue_item],
        app_version="test",
        media_library=host_library,
    )

    assert saved["asset_count"] == 1

    # --------------------------------------------------------
    # The .chirho owns the baked image as part of the HTML tree.
    # --------------------------------------------------------

    with zipfile.ZipFile(
        plan_path,
        "r",
    ) as archive:
        manifest = json.loads(
            archive.read(
                "manifest.json"
            ).decode(
                "utf-8"
            )
        )

        assets = manifest[
            "assets"
        ]
        assert len(assets) == 1

        asset = assets[0]
        assert asset["kind"] == "html"
        assert (
            asset["media_id"]
            == baked["id"]
        )

        packaged_record = asset[
            "record"
        ]

        assert (
            packaged_record[
                "crs_scene_bake"
            ]
            == baked[
                "crs_scene_bake"
            ]
        )

        # A Bake remains ordinary HTML. No editable CRS scene
        # contract is shipped with the foreign presentation asset.
        for key in (
            "crs_scene_manifest",
            "crs_scene_values",
            "crs_scene_baked_media_id",
            "crs_scene_source_media_id",
        ):
            assert (
                key
                not in packaged_record
            )

        archive_root = str(
            asset[
                "archive_root"
            ]
        ).rstrip("/")

        image_member = (
            f"{archive_root}/"
            f"{baked_image}"
        )

        members = set(
            archive.namelist()
        )

        assert image_member in members

        assert (
            archive.read(
                image_member
            )
            == image_bytes
        )

        # The Host-only editable managed asset is not a second
        # Service Plan Media asset.
        assert all(
            entry.get(
                "media_id"
            )
            != source["id"]
            for entry in assets
        )

        assert not any(
            "html-scene-assets"
            in member
            for member in members
        )

    # --------------------------------------------------------
    # Destroy the Host editable selected-image storage.
    #
    # The saved plan must remain completely self-contained.
    # --------------------------------------------------------

    shutil.rmtree(
        host_library.root
        / "html-scene-assets"
    )

    assert not managed_path.exists()

    # --------------------------------------------------------
    # Restore into a completely fresh Media Library.
    # --------------------------------------------------------

    restored_library = MediaLibrary(
        root / "restored-media"
    )

    loaded = load_service_plan(
        plan_path,
        media_library=restored_library,
    )

    assert len(
        restored_library.list_items()
    ) == 1

    loaded_item = (
        loaded["queue"][0]
    )

    restored = (
        restored_library.get(
            loaded_item[
                "media_id"
            ]
        )
    )

    assert restored is not None
    assert restored["kind"] == "html"

    # The restored Bake is still ordinary HTML, not an editable
    # CRS source.
    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_baked_media_id",
        "crs_scene_source_media_id",
    ):
        assert key not in restored

    restored_root = (
        restored_library.root
        / restored["source"]["root"]
    ).resolve()

    assert not (
        restored_root
        / CRS_SCENE_MANIFEST_FILENAME
    ).exists()

    restored_image = (
        restored_root
        / baked_image
    )

    assert restored_image.is_file()
    assert (
        restored_image.read_bytes()
        == image_bytes
    )

    restored_html = (
        restored_library
        .source_path(
            restored
        )
        .read_text(
            encoding="utf-8"
        )
    )

    assert baked_image in restored_html
    assert (
        "/user-assets/"
        "html-scene-assets/"
        not in restored_html
    )

    restored_url = (
        restored_library.source_url(
            restored
        )
    )

    assert (
        loaded_item[
            "media_url"
        ]
        == restored_url
    )
    assert (
        loaded_item[
            "html_url"
        ]
        == restored_url
    )

    assert (
        "portable_media_asset"
        not in loaded_item
    )


print(
    "CRS HTML scene image Service Plan portability "
    "contract tests passed."
)
