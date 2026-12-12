from __future__ import annotations

import copy
import json
import tempfile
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


PROJECT_ROOT = Path(__file__).resolve().parents[1]

MAIN_WINDOW_SOURCE = (
    PROJECT_ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def method_body(
    source: str,
    name: str,
) -> str:
    marker = f"    def {name}("
    start = source.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(source)

    return source[start:end]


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

    # --------------------------------------------------------
    # Foreign workspace: create a real editable CRS scene and Bake it.
    # --------------------------------------------------------
    foreign_library = MediaLibrary(
        root / "foreign-media"
    )

    user_assets = root / "foreign-user-assets"
    user_assets.mkdir()

    source_tree = root / "foreign-source"
    source_tree.mkdir()

    source_entry = source_tree / "index.html"
    source_entry.write_text(
        """<!doctype html>
<html>
<body>
  <main>Foreign editable CRS scene</main>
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

    source = foreign_library.import_html(
        source_entry,
        "Foreign Tithes",
    )

    source = (
        foreign_library.update_html_scene_values(
            source["id"],
            {
                "headline": "Foreign Give Online",
            },
        )
    )

    baked = bake_html_scene_media(
        foreign_library,
        source["id"],
        user_assets_dir=user_assets,
        church_identity={
            "name": "Foreign Church",
        },
        effective_theme=copy.deepcopy(
            DEFAULT_THEMES["royal"]
        ),
    )

    assert baked["kind"] == "html"
    assert isinstance(
        baked.get("crs_scene_bake"),
        dict,
    )

    # Editable bindings/state live only on the foreign source.
    foreign_source = foreign_library.get(
        source["id"]
    )
    assert foreign_source is not None
    assert isinstance(
        foreign_source.get(
            "crs_scene_manifest"
        ),
        dict,
    )
    assert foreign_source[
        "crs_scene_values"
    ] == {
        "headline": "Foreign Give Online",
    }

    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_baked_media_id",
        "crs_scene_source_media_id",
    ):
        assert key not in baked

    # --------------------------------------------------------
    # Foreign Service Plan queues only the published Bake.
    # --------------------------------------------------------
    baked_url = foreign_library.source_url(
        baked
    )

    queue_item = {
        "type": "media",
        "reference": "Foreign Tithes",
        "translation": "",
        "direction": "ltr",
        "verses": [],
        "media_id": baked["id"],
        "media_kind": "html",
        "media_url": baked_url,
        "html_url": baked_url,
        "source_snapshot": copy.deepcopy(
            baked["source"]
        ),
    }

    plan_path = root / "foreign-local.chirho"

    saved = save_service_plan(
        plan_path,
        name="Foreign Local",
        queue=[queue_item],
        app_version="test",
        media_library=foreign_library,
    )

    assert saved["asset_count"] == 1

    # --------------------------------------------------------
    # Permanent Host workspace.
    #
    # This is the destination selected by Open as Local Service.
    # --------------------------------------------------------
    host_library = MediaLibrary(
        root / "host-media"
    )

    host_plain_tree = root / "host-plain"
    host_plain_tree.mkdir()

    host_plain_entry = (
        host_plain_tree / "index.html"
    )
    host_plain_entry.write_text(
        "<!doctype html><body>Existing Host HTML</body>",
        encoding="utf-8",
    )

    host_plain = host_library.import_html(
        host_plain_entry,
        "Existing Host HTML",
    )

    host_ids_before = {
        item["id"]
        for item in host_library.list_items()
    }
    assert host_ids_before == {
        host_plain["id"],
    }

    loaded = load_service_plan(
        plan_path,
        media_library=host_library,
    )

    assert len(loaded["queue"]) == 1

    loaded_item = loaded["queue"][0]

    adopted = host_library.get(
        loaded_item["media_id"]
    )
    assert adopted is not None

    # The foreign Bake is now permanent Host-owned ordinary HTML.
    assert adopted["kind"] == "html"
    assert isinstance(
        adopted.get("crs_scene_bake"),
        dict,
    )
    assert (
        adopted["crs_scene_bake"]
        == baked["crs_scene_bake"]
    )

    adopted_url = host_library.source_url(
        adopted
    )

    assert adopted_url.startswith(
        "/user-assets/"
    )
    assert ".guest-session" not in adopted_url

    assert (
        loaded_item["media_url"]
        == adopted_url
    )
    assert (
        loaded_item["html_url"]
        == adopted_url
    )
    assert (
        loaded_item["source_snapshot"]
        == adopted["source"]
    )
    assert (
        "_guest_media"
        not in loaded_item
    )

    # The Host does NOT receive the foreign editable source scene or its
    # workspace-local bindings/controls/reusable values.
    assert host_library.get(
        source["id"]
    ) is None

    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_baked_media_id",
        "crs_scene_source_media_id",
    ):
        assert key not in adopted

    assert not host_library.has_editable_source_pair(
        adopted["id"]
    )

    adopted_root = (
        host_library.root
        / adopted["source"]["root"]
    ).resolve()

    assert not (
        adopted_root
        / CRS_SCENE_MANIFEST_FILENAME
    ).exists()

    # Portable Bake provenance may retain the already-resolved controls and
    # uses. Those are fixed Bake data, not imported editable Host bindings.
    portable_bake = adopted[
        "crs_scene_bake"
    ]

    assert portable_bake["controls"] == {
        "headline": "Foreign Give Online",
    }
    assert portable_bake[
        "resolved_uses"
    ]["church.name"] == "Foreign Church"

    # Existing Host Media remains intact while the adopted Bake is added.
    host_ids_after = {
        item["id"]
        for item in host_library.list_items()
    }

    assert host_plain["id"] in host_ids_after
    assert adopted["id"] in host_ids_after
    assert len(host_ids_after) == 2


# ------------------------------------------------------------
# MainWindow routing contract for Open as Local Service.
# ------------------------------------------------------------
local_open = method_body(
    MAIN_WINDOW_SOURCE,
    "_open_foreign_service_plan_as_local_path",
)

reader = method_body(
    MAIN_WINDOW_SOURCE,
    "_read_service_plan_in_background",
)

# Local adoption first leaves all temporary Guest ownership behind.
assert "self._clear_guest_plan_state()" in local_open
assert (
    "self.template_manager.set_guest_root(None)"
    in local_open
)
assert (
    "self.server.set_guest_components_root(None)"
    in local_open
)

# Full Local uses ordinary Media restoration.
assert (
    'restore_media=(mode == "full")'
    in local_open
)

# Local deliberately does not supply a Guest/alternate MediaLibrary.
# The reader therefore selects the permanent Host self.media_library.
read_call_start = local_open.find(
    "self._read_service_plan_in_background("
)
assert read_call_start >= 0

read_call_end = local_open.find(
    ")\n",
    read_call_start,
)
assert read_call_end > read_call_start

read_call = local_open[
    read_call_start:read_call_end
]

assert "media_library=" not in read_call

compact_reader = "".join(reader.split())

assert (
    "media_library"
    "ifmedia_libraryisnotNone"
    "elseself.media_library"
    in compact_reader
)

assert (
    "target_media_library.reload()"
    in reader
)

# Unlike Guest open, Local queue occurrences are not marked Guest-owned.
assert (
    'item["_guest_media"] = True'
    not in local_open
)

# The adopted service enters the normal unsaved Host lifecycle.
assert (
    "self.current_service_plan_path = None"
    in local_open
)
assert (
    "self.template_edit_path = None"
    in local_open
)
assert (
    "self._unsaved_local_service_plan = True"
    in local_open
)
assert (
    "self._refresh_media_library("
    in local_open
)

print(
    "CRS HTML Local baked-scene adoption contract tests passed."
)
