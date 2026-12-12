from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .theme_data import DEFAULT_THEMES


VISUAL_THUMBNAIL_CACHE_VERSION = 11
VISUAL_THUMBNAIL_JOB_PREFIX = "visual-thumbnail"


def card_thumbnail_appearance(component: dict) -> dict:
    """App-owned representative appearance, independent of saved defaults.

    Creators may override supported appearance controls only. Keep arbitrary
    manifest fields out of renderer state, including geometry and asset URLs.
    """
    raw = component.get("thumbnail_values", {})
    raw = raw if isinstance(raw, dict) else {}
    capabilities = component.get("capabilities", {})
    capabilities = capabilities if isinstance(capabilities, dict) else {}
    result = {}
    for key in ("blur", "frost", "ice_coverage"):
        value = 50
        if capabilities.get(key) and key in raw:
            try:
                value = int(raw[key])
            except (TypeError, ValueError, OverflowError):
                value = 50
        result[f"card_{key}"] = max(0, min(100, value))
    return result


def card_thumbnail_theme() -> dict:
    """Use the built-in Still Waters palette, independent of saved themes."""
    return dict(DEFAULT_THEMES["still_waters"])


def scene_visual_is_animated(component: dict) -> bool:
    capabilities = component.get("capabilities", {})
    if not isinstance(capabilities, dict):
        return False
    return bool(capabilities.get("animation", False))


def visual_thumbnail_cache_root(
    thumbnails_root: Path,
) -> Path:
    return (
        Path(thumbnails_root)
        / "visuals"
        / f"v{VISUAL_THUMBNAIL_CACHE_VERSION}"
    )


def visual_thumbnail_cache_marker(
    thumbnails_root: Path,
) -> Path:
    return (
        visual_thumbnail_cache_root(thumbnails_root)
        / ".initialized.json"
    )


def visual_thumbnail_cache_initialized(
    thumbnails_root: Path,
) -> bool:
    marker = visual_thumbnail_cache_marker(thumbnails_root)
    try:
        payload = json.loads(
            marker.read_text(encoding="utf-8")
        )
    except (
        OSError,
        ValueError,
        json.JSONDecodeError,
        AttributeError,
    ):
        return False

    return (
        int(payload.get("version", 0))
        == VISUAL_THUMBNAIL_CACHE_VERSION
    )


def mark_visual_thumbnail_cache_initialized(
    thumbnails_root: Path,
) -> None:
    marker = visual_thumbnail_cache_marker(thumbnails_root)
    marker.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "format": "chi-rho-scene-visual-thumbnails",
        "version": VISUAL_THUMBNAIL_CACHE_VERSION,
    }

    temporary = marker.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )
    temporary.replace(marker)


def invalidate_visual_thumbnail_cache(
    thumbnails_root: Path,
) -> None:
    try:
        visual_thumbnail_cache_marker(
            thumbnails_root
        ).unlink()
    except OSError:
        pass


def scene_visual_thumbnail_job_id(
    package_type: str,
    component_id: str,
) -> str:
    return (
        f"{VISUAL_THUMBNAIL_JOB_PREFIX}:"
        f"{str(package_type)}:{str(component_id)}"
    )


def scene_visual_thumbnail_path(
    thumbnails_root: Path,
    package_type: str,
    component_id: str,
) -> Path:
    package_type = str(package_type).strip().casefold()
    component_id = str(component_id).strip()

    if package_type not in {"background", "card"}:
        raise ValueError(
            "Visual thumbnails support background/card packages only."
        )
    if not component_id:
        raise ValueError("Component id is required.")

    slug = re.sub(
        r"[^a-zA-Z0-9._-]+",
        "_",
        component_id,
    ).strip("._-") or "visual"

    digest = hashlib.sha256(
        f"{package_type}\0{component_id}".encode("utf-8")
    ).hexdigest()[:10]

    return (
        visual_thumbnail_cache_root(thumbnails_root)
        / package_type
        / f"{slug}-{digest}.png"
    )
