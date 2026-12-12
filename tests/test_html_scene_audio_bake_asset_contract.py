from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_artifact import (
    BAKED_SCENE_BOOTSTRAP_ATTRIBUTE,
    build_html_scene_bake_signature,
    build_html_scene_baked_tree,
)
from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)


def tree_sha256(root: Path) -> str:
    root = Path(root).resolve()
    digest = hashlib.sha256()

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue

        relative = (
            path.relative_to(root)
            .as_posix()
            .encode("utf-8")
        )
        digest.update(
            len(relative).to_bytes(
                8,
                "big",
            )
        )
        digest.update(relative)

        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(
                    1024 * 1024
                ),
                b"",
            ):
                digest.update(chunk)

    return digest.hexdigest()


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    # --------------------------------------------------------
    # Editable CRS HTML source.
    # --------------------------------------------------------

    source_root = root / "source"
    slides_root = source_root / "slides"
    slides_root.mkdir(
        parents=True
    )

    source_entry = (
        slides_root / "index.html"
    )
    source_entry.write_text(
        """<!doctype html>
<html>
<body>
<div id="scene"></div>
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

    manifest = {
        "schema": "chi-rho-studio.scene",
        "version": 1,
        "uses": [],
        "controls": [
            {
                "id": "music",
                "type": "audio",
                "label": "Music",
            },
            {
                "id": "slides",
                "type": "repeatable",
                "label": "Slides",
                "item_label": "Slide",
                "min_items": 0,
                "max_items": 10,
                "controls": [
                    {
                        "id": "background_image",
                        "type": "image",
                        "label": "Background Image",
                    },
                    {
                        "id": "caption",
                        "type": "text",
                        "label": "Caption",
                    },
                ],
            },
        ],
    }

    (
        source_root / "crs-scene.json"
    ).write_text(
        json.dumps(
            manifest,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # --------------------------------------------------------
    # CRS-managed editable scene assets.
    # --------------------------------------------------------

    user_assets = root / "user-assets"

    managed_root = (
        user_assets
        / "html-scene-assets"
        / "scene-a"
    )
    managed_root.mkdir(
        parents=True
    )

    audio_bytes = (
        b"ID3"
        b"CRS-scene-audio"
    )
    background_bytes = (
        b"\xff\xd8\xff"
        b"background-scene-image"
    )

    audio_name = (
        "11111111111111111111111111111111.mp3"
    )
    background_name = (
        "22222222222222222222222222222222.jpg"
    )

    (
        managed_root / audio_name
    ).write_bytes(
        audio_bytes
    )

    (
        managed_root / background_name
    ).write_bytes(
        background_bytes
    )

    audio_url = (
        "/user-assets/html-scene-assets/"
        f"scene-a/{audio_name}"
    )
    background_url = (
        "/user-assets/html-scene-assets/"
        f"scene-a/{background_name}"
    )

    # --------------------------------------------------------
    # Editable Bake snapshot contains managed workspace URLs.
    # --------------------------------------------------------

    source_checksum = tree_sha256(
        source_root
    )

    editable_bake = (
        build_html_scene_bake_snapshot(
            package_checksum_sha256=(
                source_checksum
            ),
            entry_point="slides/index.html",
            controls={
                "music": audio_url,
                "slides": [
                    {
                        "background_image": (
                            background_url
                        ),
                        "caption": "Sunday Service",
                    },
                    {
                        "background_image": "",
                        "caption": "No image",
                    },
                ],
            },
            resolved_uses={},
        )
    )

    # --------------------------------------------------------
    # Signature resolves image-control assets without writing.
    # --------------------------------------------------------

    portable = (
        build_html_scene_bake_signature(
            source_root,
            editable_bake,
            user_assets_dir=user_assets,
        )
    )

    audio_checksum = hashlib.sha256(
        audio_bytes
    ).hexdigest()

    background_checksum = (
        hashlib.sha256(
            background_bytes
        ).hexdigest()
    )

    audio_relative = (
        "crs-bake-assets/"
        f"scene-audio-{audio_checksum}.mp3"
    )
    background_relative = (
        "crs-bake-assets/"
        f"scene-image-{background_checksum}.jpg"
    )

    assert portable["controls"] == {
        "music": audio_relative,
        "slides": [
            {
                "background_image": (
                    background_relative
                ),
                "caption": "Sunday Service",
            },
            {
                "background_image": "",
                "caption": "No image",
            },
        ],
    }

    assert audio_url not in json.dumps(
        portable
    )
    assert background_url not in json.dumps(
        portable
    )

    audio_asset_name = (
        f"scene.audio.{audio_checksum}"
    )
    background_asset_name = (
        f"scene.image.{background_checksum}"
    )

    assert portable["assets"][
        audio_asset_name
    ] == {
        "package_path": (
            "slides/"
            + audio_relative
        ),
        "checksum_sha256": audio_checksum,
        "mime_type": "audio/mpeg",
    }

    assert portable["assets"][
        background_asset_name
    ] == {
        "package_path": (
            "slides/"
            + background_relative
        ),
        "checksum_sha256": (
            background_checksum
        ),
        "mime_type": "image/jpeg",
    }

    # --------------------------------------------------------
    # Building the artifact writes the images into the tree.
    # --------------------------------------------------------

    artifact_root = (
        root / "baked"
    )

    materialized = (
        build_html_scene_baked_tree(
            source_root,
            editable_bake,
            user_assets_dir=user_assets,
            artifact_root=artifact_root,
        )
    )

    assert materialized == portable

    assert (
        artifact_root
        / "slides"
        / audio_relative
    ).read_bytes() == audio_bytes

    assert (
        artifact_root
        / "slides"
        / background_relative
    ).read_bytes() == background_bytes

    baked_entry = (
        artifact_root
        / "slides"
        / "index.html"
    )

    baked_html = baked_entry.read_text(
        encoding="utf-8"
    )

    assert (
        BAKED_SCENE_BOOTSTRAP_ATTRIBUTE
        in baked_html
    )

    assert audio_relative in baked_html
    assert background_relative in baked_html

    assert "/user-assets/html-scene-assets/" not in (
        baked_html
    )

    # Editable source remains immutable.
    assert not (
        source_root
        / "slides"
        / "crs-bake-assets"
    ).exists()

    assert tree_sha256(
        source_root
    ) == source_checksum

    # --------------------------------------------------------
    # Asset bytes participate in Bake signature/staleness.
    # Changing only managed image bytes changes the signature.
    # --------------------------------------------------------

    (
        managed_root / audio_name
    ).write_bytes(
        audio_bytes
        + b"-changed"
    )

    changed = (
        build_html_scene_bake_signature(
            source_root,
            editable_bake,
            user_assets_dir=user_assets,
        )
    )

    assert changed != portable
    assert (
        changed["controls"]["music"]
        != audio_relative
    )


print(
    "CRS HTML scene audio Bake-asset contract tests passed."
)
