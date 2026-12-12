from __future__ import annotations

import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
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


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    # --------------------------------------------------------
    # Build one standalone portable baked HTML record.
    #
    # There is deliberately NO editable CRS source record and NO
    # crs-scene.json. This represents what a foreign .chirho carries.
    # --------------------------------------------------------
    source_library = MediaLibrary(
        root / "source-media"
    )

    baked_tree = root / "foreign-baked-tree"
    baked_tree.mkdir()

    baked_entry = baked_tree / "index.html"
    baked_entry.write_text(
        """<!doctype html>
<html>
<body>
  <main id="scene">
    Foreign Church — Give Online — #123456
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )

    bake_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256="11" * 32,
        entry_point="index.html",
        controls={
            "headline": "Give Online",
        },
        resolved_uses={
            "church.name": "Foreign Church",
            "theme.accent": "#123456",
        },
    )

    baked = source_library.import_packaged_html(
        baked_entry,
        metadata={
            "crs_scene_bake": bake_snapshot,
        },
        preferred_id="foreign-baked",
        title="Foreign Baked",
    )

    assert baked["kind"] == "html"
    assert baked["crs_scene_bake"] == bake_snapshot

    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_baked_media_id",
        "crs_scene_source_media_id",
    ):
        assert key not in baked

    assert not source_library.has_editable_source_pair(
        baked["id"]
    )

    # --------------------------------------------------------
    # Package only the standalone Bake into a .chirho.
    # --------------------------------------------------------
    baked_url = source_library.source_url(
        baked
    )

    queue_item = {
        "type": "media",
        "reference": "Foreign Baked",
        "translation": "",
        "direction": "ltr",
        "verses": [],
        "media_id": baked["id"],
        "media_kind": "html",
        "media_url": baked_url,
        "html_url": baked_url,
        "source_snapshot": baked["source"],
    }

    plan_path = root / "foreign-baked.chirho"

    saved = save_service_plan(
        plan_path,
        name="Foreign Baked",
        queue=[queue_item],
        app_version="test",
        media_library=source_library,
    )

    assert saved["asset_count"] == 1

    # --------------------------------------------------------
    # Restore the package exactly where Full Guest restores Media:
    # an isolated temporary Guest MediaLibrary with its own URL prefix.
    # --------------------------------------------------------
    guest_root = (
        root
        / "served"
        / ".guest-session"
        / "session-a"
    )

    guest_library = MediaLibrary(
        guest_root,
        url_prefix=".guest-session/session-a",
    )

    loaded = load_service_plan(
        plan_path,
        media_library=guest_library,
    )

    assert len(loaded["queue"]) == 1
    assert len(guest_library.list_items()) == 1

    loaded_item = loaded["queue"][0]

    guest_baked = guest_library.get(
        loaded_item["media_id"]
    )
    assert guest_baked is not None

    # Guest receives ordinary HTML plus portable Bake provenance.
    assert guest_baked["kind"] == "html"
    assert (
        guest_baked["crs_scene_bake"]
        == bake_snapshot
    )

    # No editable CRS source or manifest is required or reconstructed.
    for key in (
        "crs_scene_manifest",
        "crs_scene_values",
        "crs_scene_baked_media_id",
        "crs_scene_source_media_id",
    ):
        assert key not in guest_baked

    assert not guest_library.has_editable_source_pair(
        guest_baked["id"]
    )

    resolved_source = (
        guest_library.editable_source_for(
            guest_baked["id"]
        )
    )
    assert resolved_source is not None
    assert (
        resolved_source["id"]
        == guest_baked["id"]
    )

    guest_entry = guest_library.source_path(
        guest_baked
    )
    assert guest_entry.is_file()

    guest_html = guest_entry.read_text(
        encoding="utf-8"
    )

    # The already-resolved foreign Bake remains the document Guest runs.
    # There is no Guest Theme/Church Identity substitution step here.
    assert "Foreign Church" in guest_html
    assert "Give Online" in guest_html
    assert "#123456" in guest_html

    guest_url = guest_library.source_url(
        guest_baked
    )

    assert guest_url.startswith(
        "/user-assets/.guest-session/session-a/"
    )
    assert (
        loaded_item["html_url"]
        == guest_url
    )
    assert (
        loaded_item["media_url"]
        == guest_url
    )


# ------------------------------------------------------------
# MainWindow Guest routing contract.
# ------------------------------------------------------------
guest_open = method_body(
    MAIN_WINDOW_SOURCE,
    "_open_guest_service_plan_path",
)

# Full Guest creates an isolated Media Library and restores packaged Media
# there instead of into the permanent Host library.
assert "guest_library = MediaLibrary(" in guest_open
assert "url_prefix=relative_root.as_posix()" in guest_open
assert "media_library=guest_library" in guest_open
assert 'restore_media=(mode == "full")' in guest_open

# Restored foreign Media occurrences are explicitly Guest-owned, protecting
# Host lookup from same-ID collisions.
assert 'item["_guest_media"] = True' in guest_open

# ------------------------------------------------------------
# Settings Media type contract.
# ------------------------------------------------------------
media_type = method_body(
    MAIN_WINDOW_SOURCE,
    "_settings_media_type_key",
)

# A foreign/Guest Bake carries provenance but no editable CRS source.
# It therefore remains ordinary HTML in Settings. Only an actual manifest
# or a Host Bake linked back to a manifest-bearing source is CRS HTML.
assert 'media.get("crs_scene_manifest")' in media_type
assert (
    'str(source).strip().casefold() == "host"'
    in media_type
)
assert "editable_source_for(" in media_type
assert (
    'media.get("crs_scene_bake")'
    not in media_type
)


# ------------------------------------------------------------
# Settings Details contract.
# ------------------------------------------------------------
details = method_body(
    MAIN_WINDOW_SOURCE,
    "_settings_show_media_details",
)

# Church Identity / Theme / control state is manufactured only for editable
# CRS HTML carrying an actual scene manifest. A standalone Bake has none.
assert (
    'manifest = media.get("crs_scene_manifest")'
    in details
)
assert (
    'if kind == "html" and isinstance(manifest, dict):'
    in details
)

manifest_gate = details.find(
    'if kind == "html" and isinstance(manifest, dict):'
)
church_resolver = details.find(
    "resolve_html_scene_church_uses(",
    manifest_gate,
)
theme_resolver = details.find(
    "resolve_html_scene_theme_uses(",
    manifest_gate,
)
scene_state = details.find(
    'preview_state["crs_scene_state"]',
    manifest_gate,
)

assert manifest_gate >= 0
assert church_resolver > manifest_gate
assert theme_resolver > manifest_gate
assert scene_state > manifest_gate

# Guest Details receives neither Bake status nor Bake action callbacks.
assert (
    'if source_key != "host":'
    in details
)
assert (
    'scene_bake_status_provider=('
    in details
)
assert (
    'bake_status_for'
    in details
)
assert (
    'if source_key == "host"'
    in details
)
assert (
    'scene_bake_callback=('
    in details
)
assert (
    'bake_current'
    in details
)

# The dialog-level Bake UI also requires both a CRS manifest and providers.
refresh_bake = method_body(
    MAIN_WINDOW_SOURCE,
    "_refresh_scene_bake_state",
)

assert (
    'manifest = self.media.get("crs_scene_manifest")'
    in refresh_bake
)
assert (
    'self.media.get("kind") == "html"'
    in refresh_bake
)
assert (
    "and isinstance(manifest, dict)"
    in refresh_bake
)
assert (
    "and self._scene_bake_status_provider is not None"
    in refresh_bake
)
assert (
    "and self._scene_bake_callback is not None"
    in refresh_bake
)

print(
    "CRS HTML Guest baked-scene behavior contract tests passed."
)
