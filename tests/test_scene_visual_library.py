from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.template_manager import TemplateManager


ROOT = Path(__file__).resolve().parents[1]
BUNDLED = ROOT / "chi_rho_studio" / "component_packages" / "bundled"


def make_manager(root: Path) -> TemplateManager:
    return TemplateManager(
        root / "installed",
        bundled_root=BUNDLED,
    )


def test_package_enable_is_workspace_local() -> None:
    with TemporaryDirectory() as temp:
        root = Path(temp)
        manager = make_manager(root)

        backgrounds = manager.list_backgrounds()
        cards = manager.list_cards()

        assert backgrounds
        assert cards

        background = backgrounds[0]
        card = cards[0]

        # Packages default eligible for Random.
        assert background["enabled"] is True
        assert card["enabled"] is True

        # Built-ins may change local eligibility even though creator metadata
        # remains protected.
        updated_background = manager.update_component_enabled(
            "background",
            background["id"],
            False,
        )
        updated_card = manager.update_component_enabled(
            "card",
            card["id"],
            False,
        )

        assert updated_background["enabled"] is False
        assert updated_card["enabled"] is False

        metadata = json.loads(
            manager.library_metadata_path.read_text(encoding="utf-8")
        )
        assert (
            metadata["items"][f"background:{background['id']}"]["enabled"]
            is False
        )
        assert (
            metadata["items"][f"card:{card['id']}"]["enabled"]
            is False
        )

        # Reloading the manager must retain the local eligibility state.
        reloaded = make_manager(root)
        assert (
            reloaded.get_background(background["id"])["enabled"]
            is False
        )
        assert reloaded.get_card(card["id"])["enabled"] is False


def test_unified_visual_pool_combines_packages_and_images() -> None:
    with TemporaryDirectory() as temp:
        root = Path(temp)
        manager = make_manager(root)

        background = manager.list_backgrounds()[0]

        manager.update_component_keywords(
            "background",
            background["id"],
            ["Christmas", "Light"],
        )

        fake_image = root / "candle.png"
        fake_image.write_bytes(b"visual-library-contract-test")

        image = manager.import_scene_image(
            fake_image,
            "background_image",
            author="Contract Test",
        )
        manager.update_component_keywords(
            "background_image",
            image["id"],
            ["Christmas", "Candle"],
        )

        visuals = manager.list_scene_visuals("background")

        package_visual = next(
            item
            for item in visuals
            if item["package_type"] == "background"
            and item["id"] == background["id"]
        )
        image_visual = next(
            item
            for item in visuals
            if item["package_type"] == "background_image"
            and item["id"] == image["id"]
        )

        assert package_visual["visual_role"] == "background"
        assert package_visual["visual_kind"] == "package"

        assert image_visual["visual_role"] == "background"
        assert image_visual["visual_kind"] == "image"

        christmas = manager.list_scene_visuals(
            "background",
            keyword="Christmas",
        )
        christmas_keys = {
            (item["package_type"], item["id"])
            for item in christmas
        }

        assert ("background", background["id"]) in christmas_keys
        assert ("background_image", image["id"]) in christmas_keys

        keywords = manager.list_scene_visual_keywords("background")
        assert "Christmas" in keywords
        assert "Light" in keywords
        assert "Candle" in keywords


def test_enabled_only_applies_to_packages_and_images() -> None:
    with TemporaryDirectory() as temp:
        root = Path(temp)
        manager = make_manager(root)

        background = manager.list_backgrounds()[0]

        fake_image = root / "background.png"
        fake_image.write_bytes(b"visual-library-contract-test")
        image = manager.import_scene_image(
            fake_image,
            "background_image",
        )

        manager.update_component_enabled(
            "background",
            background["id"],
            False,
        )
        manager.update_component_enabled(
            "background_image",
            image["id"],
            False,
        )

        enabled = manager.list_scene_visuals(
            "background",
            enabled_only=True,
        )
        keys = {
            (item["package_type"], item["id"])
            for item in enabled
        }

        assert ("background", background["id"]) not in keys
        assert ("background_image", image["id"]) not in keys

        # Disabled assets are still present for exact/manual selection.
        all_visuals = manager.list_scene_visuals("background")
        all_keys = {
            (item["package_type"], item["id"])
            for item in all_visuals
        }

        assert ("background", background["id"]) in all_keys
        assert ("background_image", image["id"]) in all_keys


if __name__ == "__main__":
    test_package_enable_is_workspace_local()
    test_unified_visual_pool_combines_packages_and_images()
    test_enabled_only_applies_to_packages_and_images()

    print("Scene Visual library tests passed.")
