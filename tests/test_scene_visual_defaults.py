from __future__ import annotations

import json
import tempfile
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.template_manager import TemplateManager


ROOT = Path(__file__).resolve().parents[1]
BUNDLED = (
    ROOT
    / "chi_rho_studio"
    / "component_packages"
    / "bundled"
)

with tempfile.TemporaryDirectory() as temporary:
    installed = (
        Path(temporary)
        / "component_packages"
        / "installed"
    )

    manager = TemplateManager(installed, BUNDLED)

    manifest = (
        BUNDLED
        / "backgrounds"
        / "gentle_rain"
        / "manifest.json"
    )
    manifest_before = manifest.read_bytes()

    rain = manager.get_background("gentle_rain")
    defaults = rain["visual_defaults"]

    assert defaults["animate"] is True
    assert defaults["motion_mode"] == "scroll"
    assert defaults["motion_direction"] == "up_to_down"
    assert defaults["motion_angle"] == 15
    assert defaults["motion_speed"] == 25
    assert defaults["motion_travel"] == 50
    assert defaults["reduced_motion"] is False
    assert defaults["intensity"] == 45

    updated = manager.update_component_visual_defaults(
        "background",
        "gentle_rain",
        {
            "animate": False,
            "motion_mode": "orbital",
            "motion_direction": "clockwise",
            "motion_angle": 99,
            "motion_speed": 0,
            "motion_travel": 999,
            "reduced_motion": True,
            "intensity": 101,
        },
    )

    saved = updated["visual_defaults"]

    assert saved["animate"] is False

    # Gentle Rain declares Scroll / Up-to-Down only.
    assert saved["motion_mode"] == "scroll"
    assert saved["motion_direction"] == "up_to_down"

    # Existing CRS UI ranges.
    assert saved["motion_angle"] == 45
    assert saved["motion_speed"] == 1
    assert saved["motion_travel"] == 100
    assert saved["reduced_motion"] is True
    assert saved["intensity"] == 100

    payload = json.loads(
        manager.library_metadata_path.read_text(
            encoding="utf-8"
        )
    )
    entry = payload["items"]["background:gentle_rain"]

    assert entry["visual_defaults"] == saved

    partial = manager.update_component_visual_defaults(
        "background",
        "gentle_rain",
        {"motion_speed": 77},
    )

    assert partial["visual_defaults"]["motion_speed"] == 77
    assert partial["visual_defaults"]["animate"] is False
    assert partial["visual_defaults"]["motion_travel"] == 100

    manager2 = TemplateManager(installed, BUNDLED)
    reloaded = manager2.get_background("gentle_rain")

    assert (
        reloaded["visual_defaults"]
        == partial["visual_defaults"]
    )

    # Local defaults must never modify bundled creator files.
    assert manifest.read_bytes() == manifest_before

print("Scene Visual default persistence tests passed.")
