from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


def write_scene(root: Path) -> Path:
    root.mkdir(
        parents=True,
        exist_ok=True,
    )

    entry = root / "index.html"
    entry.write_text(
        "<!doctype html><title>Image asset test</title>",
        encoding="utf-8",
    )

    (
        root / CRS_SCENE_MANIFEST_FILENAME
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

    return entry


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    media_root = root / "media"
    library = MediaLibrary(media_root)

    scene_a = library.import_html(
        write_scene(root / "scene-a"),
        "Scene A",
    )

    scene_b = library.import_html(
        write_scene(root / "scene-b"),
        "Scene B",
    )

    source_image = root / "picnic.png"
    source_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"CRS-managed-scene-image-test"
    )
    source_image.write_bytes(
        source_bytes
    )

    # Installing an operator-selected image copies it into CRS-managed
    # per-Media-instance storage and returns a renderer-safe URL.
    asset_url = (
        library.install_html_scene_image_asset(
            scene_a["id"],
            source_image,
        )
    )

    prefix = (
        "/user-assets/html-scene-assets/"
        f"{scene_a['id']}/"
    )

    assert asset_url.startswith(prefix)
    assert asset_url.endswith(".png")

    asset_path = (
        library.resolve_html_scene_image_asset(
            scene_a["id"],
            asset_url,
        )
    )

    assert asset_path.is_file()
    assert asset_path.read_bytes() == source_bytes
    assert (
        asset_path.parent
        == media_root
        / "html-scene-assets"
        / scene_a["id"]
    )

    # Managed scene images do not mutate the installed HTML package tree.
    assert (
        library.source_path(scene_a)
        .parent
        .joinpath("picnic.png")
        .exists()
        is False
    )

    # Every selection receives its own stable asset identity. Re-selecting
    # the same bytes does not overwrite the earlier asset; the old one may
    # later become an orphan if no scene value references it.
    second_url = (
        library.install_html_scene_image_asset(
            scene_a["id"],
            source_image,
        )
    )

    assert second_url != asset_url
    assert asset_path.is_file()

    second_path = (
        library.resolve_html_scene_image_asset(
            scene_a["id"],
            second_url,
        )
    )
    assert second_path.is_file()
    assert second_path != asset_path
    assert second_path.read_bytes() == source_bytes

    # Scene values persist the CRS-managed URL.
    updated = library.update_html_scene_values(
        scene_a["id"],
        {
            "hero_image": second_url,
        },
    )

    assert updated["crs_scene_values"] == {
        "hero_image": second_url,
    }

    reloaded = MediaLibrary(media_root)
    assert (
        reloaded.get(scene_a["id"])[
            "crs_scene_values"
        ]
        == {
            "hero_image": second_url,
        }
    )

    # Asset ownership is per installed Media instance. A URL owned by
    # Scene A cannot be assigned to Scene B.
    try:
        library.update_html_scene_values(
            scene_b["id"],
            {
                "hero_image": second_url,
            },
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "A scene image owned by another HTML Media "
            "instance was accepted."
        )

    try:
        library.resolve_html_scene_image_asset(
            scene_b["id"],
            second_url,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Cross-instance scene image resolution was accepted."
        )

    # The first image implementation deliberately excludes GIF because
    # the current Bake artifact image pipeline supports PNG/JPEG/WebP/SVG.
    gif_image = root / "animated.gif"
    gif_image.write_bytes(
        b"GIF89a"
    )

    try:
        library.install_html_scene_image_asset(
            scene_a["id"],
            gif_image,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Unsupported HTML scene GIF asset was accepted."
        )


print(
    "CRS HTML scene image-asset storage contract tests passed."
)
