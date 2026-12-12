from __future__ import annotations

import copy
import json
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
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)
from chi_rho_studio.theme_data import (
    DEFAULT_THEMES,
)


def scene_manifest() -> dict:
    return {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": [
            "church.name",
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
    root = Path(temporary)

    host_library = MediaLibrary(
        root / "host-media"
    )

    user_assets = root / "user-assets"
    user_assets.mkdir()

    source_tree = root / "tithes-source"
    source_tree.mkdir()

    source_entry = source_tree / "index.html"
    source_entry.write_text(
        """<!doctype html>
<html>
<body>
  <main id="scene">Editable CRS source</main>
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

    source = host_library.import_html(
        source_entry,
        "Tithes",
    )

    source = host_library.update_html_scene_values(
        source["id"],
        {
            "headline": "Give Online",
        },
    )

    baked = bake_html_scene_media(
        host_library,
        source["id"],
        user_assets_dir=user_assets,
        church_identity={
            "name": "Example Church",
        },
        effective_theme=copy.deepcopy(
            DEFAULT_THEMES["royal"]
        ),
    )

    source_after_bake = host_library.get(
        source["id"]
    )
    assert source_after_bake is not None

    baked_id = str(
        source_after_bake[
            "crs_scene_baked_media_id"
        ]
    )
    assert baked["id"] == baked_id

    # Host-local editable state remains on the source.
    assert isinstance(
        source_after_bake.get(
            "crs_scene_manifest"
        ),
        dict,
    )
    assert source_after_bake[
        "crs_scene_values"
    ] == {
        "headline": "Give Online",
    }

    # The presentation artifact itself is ordinary HTML.
    assert baked["kind"] == "html"
    assert isinstance(
        baked.get("crs_scene_bake"),
        dict,
    )

    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_baked_media_id",
        "crs_scene_source_media_id",
    ):
        assert key not in baked

    baked_root = (
        host_library.root
        / baked["source"]["root"]
    ).resolve()

    assert not (
        baked_root
        / CRS_SCENE_MANIFEST_FILENAME
    ).exists()

    # Queue the published artifact, never the editable CRS source.
    baked_url = host_library.source_url(baked)
    queue_item = {
        "type": "media",
        "reference": "Tithes",
        "translation": "",
        "direction": "ltr",
        "verses": [],
        "media_id": baked_id,
        "media_kind": "html",
        "media_url": baked_url,
        "html_url": baked_url,
        "source_snapshot": copy.deepcopy(
            baked["source"]
        ),
    }

    plan_path = root / "baked-scene.chirho"

    saved = save_service_plan(
        plan_path,
        name="Baked Scene",
        queue=[queue_item],
        app_version="test",
        media_library=host_library,
    )

    assert saved["asset_count"] == 1

    with zipfile.ZipFile(
        plan_path,
        "r",
    ) as archive:
        manifest = json.loads(
            archive.read(
                "manifest.json"
            ).decode("utf-8")
        )
        queue_payload = json.loads(
            archive.read(
                "queue.json"
            ).decode("utf-8")
        )

        assets = manifest["assets"]
        assert len(assets) == 1

        asset = assets[0]
        assert asset["kind"] == "html"
        assert asset["media_id"] == baked_id

        packaged_record = asset["record"]

        # Service Plan packaging carries the portable Bake itself, not the
        # Host-local editable CRS source or its source->Bake relationship.
        assert packaged_record["id"] == baked_id
        assert packaged_record["kind"] == "html"
        assert (
            packaged_record["crs_scene_bake"]
            == baked["crs_scene_bake"]
        )

        for key in (
            "crs_scene_manifest",
            "crs_scene_values",
            "crs_scene_baked_media_id",
            "crs_scene_source_media_id",
        ):
            assert key not in packaged_record

        saved_queue_item = queue_payload[
            "queue"
        ][0]

        assert (
            saved_queue_item["media_id"]
            == baked_id
        )
        assert (
            saved_queue_item["media_kind"]
            == "html"
        )
        assert saved_queue_item[
            "portable_media_asset"
        ] == asset["asset_id"]

        archive_root = str(
            asset["archive_root"]
        ).rstrip("/")

        members = set(
            archive.namelist()
        )

        assert (
            f"{archive_root}/"
            f"{CRS_SCENE_MANIFEST_FILENAME}"
            not in members
        )

        assert (
            f"{archive_root}/"
            f"{asset['entry_point']}"
            in members
        )

        # There is exactly one packaged Media asset: the queued Bake.
        # The editable source record is not separately packaged.
        assert all(
            entry.get("media_id")
            != source["id"]
            for entry in assets
        )

    # Restore the .chirho into a completely fresh Media Library.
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

    loaded_item = loaded["queue"][0]

    restored = restored_library.get(
        loaded_item["media_id"]
    )
    assert restored is not None

    assert restored["kind"] == "html"
    assert (
        restored["id"]
        == loaded_item["media_id"]
    )
    assert (
        restored["crs_scene_bake"]
        == baked["crs_scene_bake"]
    )

    # import_packaged_html() re-inspects the actual tree. Because a Bake has
    # no crs-scene.json, no editable scene contract is recreated on restore.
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

    assert (
        restored_library.source_path(
            restored
        )
    ).is_file()

    restored_url = (
        restored_library.source_url(
            restored
        )
    )

    assert (
        loaded_item["media_kind"]
        == "html"
    )
    assert (
        loaded_item["media_url"]
        == restored_url
    )
    assert (
        loaded_item["html_url"]
        == restored_url
    )
    assert (
        loaded_item["source_snapshot"]
        == restored["source"]
    )
    assert (
        "portable_media_asset"
        not in loaded_item
    )

    # A CRS source + Bake removed from Settings while its Bake remains queued
    # must stay archiveable from the Host detached-Media journal. Capture both
    # logical records before Library removal, retain their managed trees, and
    # verify that .chirho still packages only the queued Bake.
    logical_ids = host_library.logical_item_ids(
        baked_id
    )
    assert logical_ids == (
        str(source["id"]),
        baked_id,
    )

    detached_records = {
        media_id: record
        for media_id in logical_ids
        if (
            record
            := host_library.get(
                media_id
            )
        )
    }
    assert set(detached_records) == set(
        logical_ids
    )

    detached_source_record = detached_records[
        str(source["id"])
    ]
    detached_baked_record = detached_records[
        baked_id
    ]

    detached_source_root = (
        host_library.root
        / detached_source_record[
            "source"
        ]["root"]
    ).resolve()
    detached_baked_root = (
        host_library.root
        / detached_baked_record[
            "source"
        ]["root"]
    ).resolve()

    assert detached_source_root.is_dir()
    assert detached_baked_root.is_dir()

    assert host_library.remove_logical_item(
        baked_id,
        delete_files=False,
    )

    assert host_library.get(
        str(source["id"])
    ) is None
    assert host_library.get(
        baked_id
    ) is None

    # Queue protection retains both halves of the logical Settings item.
    assert detached_source_root.is_dir()
    assert detached_baked_root.is_dir()

    detached_plan_path = (
        root
        / "detached-baked-scene.chirho"
    )

    detached_saved = save_service_plan(
        detached_plan_path,
        name="Detached Baked Scene",
        queue=[queue_item],
        app_version="test",
        media_library=host_library,
        detached_media_records=detached_records,
    )

    assert detached_saved[
        "asset_count"
    ] == 1
    assert detached_saved[
        "missing_assets"
    ] == []

    with zipfile.ZipFile(
        detached_plan_path,
        "r",
    ) as archive:
        detached_manifest = json.loads(
            archive.read(
                "manifest.json"
            ).decode("utf-8")
        )
        detached_queue_payload = json.loads(
            archive.read(
                "queue.json"
            ).decode("utf-8")
        )

        detached_assets = detached_manifest[
            "assets"
        ]
        assert len(detached_assets) == 1

        detached_asset = detached_assets[0]

        assert (
            detached_asset["media_id"]
            == baked_id
        )
        assert (
            detached_asset["record"]["id"]
            == baked_id
        )
        assert (
            detached_asset["record"][
                "crs_scene_bake"
            ]
            == baked["crs_scene_bake"]
        )

        # The editable CRS source is retained only as workspace lifecycle
        # ownership. It is never independently embedded into the Service Plan.
        assert all(
            asset.get("media_id")
            != str(source["id"])
            for asset in detached_assets
        )

        detached_saved_queue_item = (
            detached_queue_payload[
                "queue"
            ][0]
        )
        assert (
            detached_saved_queue_item[
                "media_id"
            ]
            == baked_id
        )
        assert (
            detached_saved_queue_item[
                "portable_media_asset"
            ]
            == detached_asset["asset_id"]
        )

        detached_archive_root = str(
            detached_asset[
                "archive_root"
            ]
        ).rstrip("/")
        detached_members = set(
            archive.namelist()
        )

        assert (
            f"{detached_archive_root}/"
            f"{CRS_SCENE_MANIFEST_FILENAME}"
            not in detached_members
        )
        assert (
            f"{detached_archive_root}/"
            f"{detached_asset['entry_point']}"
            in detached_members
        )


print(
    "CRS HTML scene Service Plan contract tests passed."
)
