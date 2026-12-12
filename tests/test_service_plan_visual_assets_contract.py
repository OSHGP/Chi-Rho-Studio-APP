from pathlib import Path
import json
import tempfile
import zipfile

from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)

ROOT = Path(__file__).resolve().parents[1]

MAIN_SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)

    card_root = root / "custom-card"
    card_root.mkdir()
    (card_root / "style.css").write_text(
        ".card { width: 100%; }\n",
        encoding="utf-8",
    )
    (card_root / "manifest.json").write_text(
        json.dumps(
            {
                "format_version": 1,
                "package_type": "card",
                "id": "guest_lower_third",
                "name": "Guest Lower Third",
                "stylesheet": "style.css",
            }
        ),
        encoding="utf-8",
    )

    image = root / "guest-background.png"
    image.write_bytes(b"portable-image-test")

    plan = root / "visual-test.chirho"

    result = save_service_plan(
        plan,
        name="Visual Test",
        queue=[
            {
                "type": "bible",
                "reference": "John 3:16",
                "translation": "KJV",
                "scene_card_id": "guest_lower_third",
                "scene_background_image_id": (
                    "background_image.guest.test"
                ),
            }
        ],
        app_version="test",
        media_library=None,
        presentation={
            "scene_styles": {
                "bible": {
                    "card_id": "guest_lower_third",
                    "background_id": "transparent",
                }
            }
        },
        visual_resources={
            "components": [
                {
                    "package_type": "card",
                    "id": "guest_lower_third",
                    "root": str(card_root),
                    "metadata": {
                        "name": "Guest Lower Third",
                        "author": "Guest Church",
                        "keywords": ["Guest"],
                        "enabled": True,
                    },
                }
            ],
            "images": [
                {
                    "package_type": "background_image",
                    "id": "background_image.guest.test",
                    "source_path": str(image),
                    "record": {
                        "name": "Guest Background",
                        "author": "Guest Church",
                        "keywords": ["Guest"],
                        "order": 1,
                        "enabled": True,
                    },
                }
            ],
        },
    )

    assert result["presentation_asset_count"] == 2

    with zipfile.ZipFile(plan, "r") as archive:
        names = set(archive.namelist())
        manifest = json.loads(
            archive.read("manifest.json").decode("utf-8")
        )

        assert (
            manifest["presentation_assets_root"]
            == "assets/presentation"
        )
        assert manifest["presentation_asset_count"] == 2

        assert (
            "assets/presentation/cards/"
            "guest_lower_third/manifest.json"
            in names
        )
        assert (
            "assets/presentation/cards/"
            "guest_lower_third/style.css"
            in names
        )
        assert (
            "assets/presentation/image_assets/"
            "background_image/"
            "background_image.guest.test.png"
            in names
        )
        assert (
            "assets/presentation/image_library.json"
            in names
        )
        assert (
            "assets/presentation/"
            "guest_component_metadata.json"
            in names
        )

    extracted = root / "extracted-visuals"

    loaded = load_service_plan(
        plan,
        media_library=None,
        restore_media=False,
        visual_assets_root=extracted,
    )

    assert loaded["visual_assets_root"] == extracted.resolve()

    assert (
        extracted
        / "cards"
        / "guest_lower_third"
        / "manifest.json"
    ).is_file()

    assert (
        extracted
        / "image_assets"
        / "background_image"
        / "background_image.guest.test.png"
    ).is_file()

    image_library = json.loads(
        (extracted / "image_library.json").read_text(
            encoding="utf-8"
        )
    )
    assert image_library["items"][0]["id"] == (
        "background_image.guest.test"
    )


# MainWindow must derive the dependency set from both authored Scene settings
# and exact occurrence-owned Output Visual overrides.
assert "def _service_plan_visual_resource_snapshot(" in MAIN_SOURCE
assert '"scene_card_id"' in MAIN_SOURCE
assert '"scene_background_id"' in MAIN_SOURCE
assert '"scene_card_image_id"' in MAIN_SOURCE
assert '"scene_background_image_id"' in MAIN_SOURCE
assert "visual_resources=visual_resources_snapshot" in MAIN_SOURCE
assert "visual_assets_root=visual_assets_root" in MAIN_SOURCE

print("Service Plan portable visual asset contract tests passed.")
