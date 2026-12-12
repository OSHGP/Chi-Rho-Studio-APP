from pathlib import Path
import json
import tempfile

from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]

SERVER_SOURCE = (
    ROOT / "chi_rho_studio" / "server.py"
).read_text(encoding="utf-8")


def write_package(
    root: Path,
    package_type: str,
    component_id: str,
    title: str,
    *,
    include_render_mode: bool = True,
) -> None:
    package_root = (
        root
        / f"{package_type}s"
        / component_id
    )
    package_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    (package_root / "style.css").write_text(
        ".guest-test { opacity: 1; }\n",
        encoding="utf-8",
    )

    manifest = {
        "format_version": 1,
        "package_type": package_type,
        "id": component_id,
        "name": title,
        "stylesheet": "style.css",
    }
    if include_render_mode:
        manifest["render_mode"] = "html_css"
    (package_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8",
    )


with tempfile.TemporaryDirectory() as directory:
    base = Path(directory)

    installed = base / "installed"
    bundled = base / "bundled"
    guest = base / "guest"

    installed.mkdir()
    bundled.mkdir()
    guest.mkdir()

    # Host and Guest deliberately collide.
    write_package(
        installed,
        "card",
        "shared_card",
        "Host Card",
    )
    write_package(
        guest,
        "card",
        "shared_card",
        "Guest Card",
    )

    # Bundled IDs remain protected even when Guest tries the same ID.
    write_package(
        bundled,
        "background",
        "protected_bg",
        "Bundled Background",
    )
    write_package(
        guest,
        "background",
        "protected_bg",
        "Guest Background",
    )

    # Guest-only package.
    write_package(
        guest,
        "background",
        "guest_bg",
        "Guest Only Background",
    )

    manager = TemplateManager(
        installed,
        bundled,
    )

    invalid_root = base / "invalid"
    write_package(
        invalid_root, "card", "missing_mode", "Missing Mode",
        include_render_mode=False,
    )
    try:
        TemplateManager(invalid_root, bundled).get_card("missing_mode")
    except ValueError as error:
        assert "require render_mode: html_css" in str(error)
    else:
        raise AssertionError("Accepted a CSS Card without its required render mode")

    # With no Guest root mounted, ordinary Host behavior is unchanged.
    assert (
        manager.get_card("shared_card")["name"]
        == "Host Card"
    )

    manager.set_guest_root(guest)

    card = manager.get_card("shared_card")
    assert card["name"] == "Guest Card"
    assert card["source"] == "guest"
    assert card["guest"] is True

    card_urls = manager.component_urls(
        "card",
        "shared_card",
    )
    assert card_urls["stylesheet_url"] == ""
    assert card_urls["fragment_url"] == ""
    assert card_urls["script_url"] == "/component-html/guest/cards/shared_card"

    protected = manager.get_background(
        "protected_bg"
    )
    assert protected["name"] == "Bundled Background"
    assert protected["source"] == "bundled"

    guest_bg = manager.get_background(
        "guest_bg"
    )
    assert guest_bg["source"] == "guest"

    # Guest scene image shadows Host image with the same ID.
    image_id = "card_image.shared.test"

    for root, title in (
        (installed, "Host Image"),
        (guest, "Guest Image"),
    ):
        image_file = (
            root
            / "image_assets"
            / "card_image"
            / f"{image_id}.png"
        )
        image_file.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        image_file.write_bytes(b"not-a-real-png")

        (root / "image_library.json").write_text(
            json.dumps(
                {
                    "format_version": 1,
                    "items": [
                        {
                            "id": image_id,
                            "package_type": "card_image",
                            "name": title,
                            "author": "",
                            "description": "",
                            "keywords": [],
                            "order": 1,
                            "enabled": True,
                            "image_file": (
                                "image_assets/card_image/"
                                f"{image_id}.png"
                            ),
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    image = manager.get_scene_image(
        "card_image",
        image_id,
    )
    assert image["name"] == "Guest Image"
    assert image["source"] == "guest"
    assert manager.scene_image_url(
        "card_image",
        image_id,
    ).startswith(
        "/component-assets/guest/"
    )

    # Unmount restores Host resolution immediately.
    manager.set_guest_root(None)

    assert (
        manager.get_card("shared_card")["name"]
        == "Host Card"
    )

    host_urls = manager.component_urls("card", "shared_card")
    assert host_urls["script_url"] == "/component-html/installed/cards/shared_card"
    assert "guest_bg" not in {item["id"] for item in manager.list_backgrounds()}

    host_image = manager.get_scene_image(
        "card_image",
        image_id,
    )
    assert host_image["name"] == "Host Image"
    assert host_image["source"] == "installed"


# OutputServer exposes a distinct temporary route rather than overloading the
# permanent installed-component route.
assert '"/component-assets/guest/"' in SERVER_SOURCE
assert "guest_components_root" in SERVER_SOURCE
assert "def set_guest_components_root(" in SERVER_SOURCE
assert (
    "self.httpd.guest_components_root = resolved"
    in SERVER_SOURCE
)

print("Guest visual overlay contract tests passed.")
