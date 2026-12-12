"""Scene-specific recovery for unavailable Background/Card packages."""
from __future__ import annotations

import copy
import json

from .scene_styles import DEFAULT_SCENE_STYLES, DEFAULT_PRESENTATION_APPEARANCE
from .queue_visual_settings import BACKGROUND_FIELDS, CARD_FIELDS, normalized_visual_values


def scene_component_defaults(content_type: str) -> dict:
    if content_type == "presentation":
        return DEFAULT_PRESENTATION_APPEARANCE
    return DEFAULT_SCENE_STYLES.get(content_type, DEFAULT_SCENE_STYLES["bible"])


def resolve_scene_component(manager, style: dict, role: str, content_type: str) -> dict:
    """Resolve one package, repairing only its identity and visual controls.

    Callers pass their own effective/draft style. Queue and Guest source data
    remain untouched. An explicit None/Transparent is a valid package choice.
    Image selections and geometry are not package controls and remain intact.
    """
    defaults = scene_component_defaults(content_type)
    key = f"{role}_id"
    component_id = str(style.get(key, defaults[key]))
    try:
        return manager.component_urls(role, component_id)
    except (KeyError, ValueError, OSError, json.JSONDecodeError):
        fallback_id = defaults[key]
        component = dict(manager.component_urls(role, fallback_id))
        fields = BACKGROUND_FIELDS if role == "background" else CARD_FIELDS
        updates = {key: fallback_id}
        if style.get(f"{role}_source", "component") == "image":
            style.update(updates)
            return component
        values = normalized_visual_values(manager, role, fallback_id)
        for value_key, field in fields.items():
            if value_key in values:
                updates[field] = copy.deepcopy(values[value_key])
            elif field in defaults:
                updates[field] = copy.deepcopy(defaults[field])
        style.update(updates)
        # Live deletion uses these controls without resetting media/layout.
        component["fallback_style"] = updates
        return component


def resolve_scene_components(manager, style: dict, content_type: str) -> tuple[dict, dict]:
    return tuple(resolve_scene_component(manager, style, role, content_type)
                 for role in ("background", "card"))
