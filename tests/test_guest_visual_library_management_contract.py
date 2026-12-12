from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.template_manager import TemplateManager

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
TM_SOURCE = (ROOT / "chi_rho_studio" / "template_manager.py").read_text(encoding="utf-8")
EN = json.loads((ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
RU = json.loads((ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8"))

assert '"settings.templates.guest_visual_label"' in SOURCE
assert 'not built_in\n                and (not self.guest_mode or guest)' in SOURCE
assert "self.template_manager.remove_guest(" in SOURCE
assert "def remove_guest(" in TM_SOURCE

for locale in (EN, RU):
    assert locale["settings"]["templates"]["guest_visual_label"]
    assert locale["settings"]["templates"]["guest_host_remove_blocked_tooltip"]

# A same-ID Guest package removal must never delete the Host package.
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    installed = root / "installed"
    bundled = root / "bundled"
    guest = root / "guest"

    manager = TemplateManager(installed, bundled)
    manager.set_guest_root(guest)

    host_package = installed / "backgrounds" / "shared.id"
    guest_package = guest / "backgrounds" / "shared.id"
    host_package.mkdir(parents=True)
    guest_package.mkdir(parents=True)
    (host_package / "host.txt").write_text("host", encoding="utf-8")
    (guest_package / "guest.txt").write_text("guest", encoding="utf-8")

    manager.remove_guest("background", "shared.id")

    assert host_package.is_dir()
    assert (host_package / "host.txt").is_file()
    assert not guest_package.exists()

# Same protection for Guest image-library entries.
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    manager = TemplateManager(root / "installed", root / "bundled")
    guest = root / "guest"
    manager.set_guest_root(guest)

    host_file = manager.installed_root / "host-image.png"
    host_file.parent.mkdir(parents=True, exist_ok=True)
    host_file.write_bytes(b"host")

    guest_file = guest / "image_assets" / "background_image" / "shared.png"
    guest_file.parent.mkdir(parents=True, exist_ok=True)
    guest_file.write_bytes(b"guest")

    (guest / "image_library.json").write_text(
        json.dumps(
            {
                "format_version": 1,
                "items": [
                    {
                        "id": "shared.image",
                        "package_type": "background_image",
                        "name": "Shared",
                        "author": "",
                        "description": "",
                        "keywords": [],
                        "order": 1,
                        "enabled": True,
                        "image_file": "image_assets/background_image/shared.png",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    manager.remove_guest("background_image", "shared.image")

    assert host_file.is_file()
    assert not guest_file.exists()
    payload = json.loads(
        (guest / "image_library.json").read_text(encoding="utf-8")
    )
    assert payload["items"] == []

print("Guest visual library management contract tests passed.")
