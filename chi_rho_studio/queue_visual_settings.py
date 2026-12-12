"""Portable, occurrence-owned Background/Card controls, separate from layout."""
from __future__ import annotations
import copy

QUEUE_VISUAL_SETTINGS = "scene_visual_settings"
BACKGROUND_FIELDS = {
    'gradient_style': 'background_gradient_style',
    'gradient_angle': 'background_gradient_angle',
    'gradient_center_x': 'background_gradient_center_x',
    'gradient_center_y': 'background_gradient_center_y',

    "color_mode": "background_color_mode", "custom_color": "background_custom_color",
    "animate": "background_animate",
    "gradient_phase": "background_gradient_phase",
    "reduced_motion": "background_reduced_motion",
    "intensity": "background_intensity", "flare_intensity": "background_flare_intensity",
    "rotation": "background_rotation", "opening_size": "background_opening_size",
    "motion_mode": "background_motion_mode", "motion_direction": "background_motion_direction",
    "motion_slant": "background_motion_slant",
    "motion_angle": "background_motion_angle", "motion_speed": "background_motion_speed",
    "motion_travel": "background_motion_travel",
}
CARD_FIELDS = {key: f"card_{key}" for key in ("blur", "frost", "ice_coverage")}


def normalized_visual_values(manager, role: str, component_id: str, values=None) -> dict:
    if role not in {"background", "card"}:
        raise ValueError("Unsupported visual role")
    component = (manager.get_background if role == "background" else manager.get_card)(component_id)
    merged = dict(component.get("visual_defaults") or {})
    if isinstance(values, dict):
        merged.update(values)
    normalize = (manager._normalize_background_visual_defaults if role == "background"
                 else manager._normalize_card_visual_defaults)
    return normalize(component, merged)


def queue_visual_values(manager, item: dict, role: str, component_id: str) -> dict | None:
    settings = item.get(QUEUE_VISUAL_SETTINGS)
    entry = settings.get(role) if isinstance(settings, dict) else None
    if not isinstance(entry, dict) or entry.get("component_id") != component_id:
        return None
    if str(item.get(f"scene_{role}_id", "")) != component_id:
        return None
    return normalized_visual_values(manager, role, component_id, entry.get("values"))


def store_queue_visual_values(manager, item: dict, role: str, component_id: str, values) -> None:
    if str(item.get(f"scene_{role}_id", "")) != component_id:
        raise ValueError("The queue item does not explicitly use this visual")
    normalized = normalized_visual_values(manager, role, component_id, values)
    settings = item.get(QUEUE_VISUAL_SETTINGS)
    settings = copy.deepcopy(settings) if isinstance(settings, dict) else {}
    settings[role] = {"component_id": component_id, "values": normalized}
    item[QUEUE_VISUAL_SETTINGS] = settings


def capture_queue_visual_settings(manager, item: dict, *, preserve_existing: bool = True) -> None:
    """Snapshot explicit choices, including built-ins, on the export copy."""
    for role in ("background", "card"):
        component_id = str(item.get(f"scene_{role}_id", "") or "")
        if not component_id:
            continue
        try:
            values = queue_visual_values(manager, item, role, component_id) if preserve_existing else None
            store_queue_visual_values(manager, item, role, component_id, values)
        except (KeyError, OSError, ValueError):
            # A missing visual must not prevent saving the rest of a service.
            continue


def apply_queue_visual_settings(manager, item, style: dict) -> dict:
    effective = dict(style)
    if not isinstance(item, dict):
        return effective
    for role, fields in (("background", BACKGROUND_FIELDS), ("card", CARD_FIELDS)):
        component_id = str(effective.get(f"{role}_id", "") or "")
        if effective.get(f"{role}_source", "component") != "component":
            continue
        try:
            values = queue_visual_values(manager, item, role, component_id)
        except (KeyError, OSError, ValueError):
            continue
        if values is not None:
            effective.update({field: copy.deepcopy(values[key]) for key, field in fields.items()
                              if key in values})
    return effective
