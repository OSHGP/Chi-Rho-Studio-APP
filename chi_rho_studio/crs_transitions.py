from __future__ import annotations

from typing import Any


DEFAULT_CRS_TRANSITION = "fade"
DEFAULT_CRS_TRANSITION_DURATION = 1500
MIN_CRS_TRANSITION_DURATION = 50
MAX_CRS_TRANSITION_DURATION = 20_000

# Display labels intentionally match the operator/test wording and common OBS
# transition naming.  The internal ids are stable renderer protocol values.
CRS_TRANSITION_OPTIONS: tuple[tuple[str, str, bool], ...] = (
    ("Cut", "cut", True),
    ("Fade", "fade", False),
    ("Swipe Left", "swipe_left", False),
    ("Swipe Right", "swipe_right", False),
    ("Swipe Up", "swipe_up", False),
    ("Swipe Down", "swipe_down", False),
    ("Slide Left", "slide_left", False),
    ("Slide Right", "slide_right", False),
    ("Slide Up", "slide_up", False),
    ("Slide Down", "slide_down", False),
)

CRS_TRANSITION_IDS = frozenset(option_id for _label, option_id, _fixed in CRS_TRANSITION_OPTIONS)

CRS_TRANSITION_FAMILY_OPTIONS: tuple[tuple[str, str], ...] = (
    ("Cut", "cut"),
    ("Fade", "fade"),
    ("Swipe", "swipe"),
    ("Slide", "slide"),
)
CRS_TRANSITION_DIRECTION_OPTIONS: tuple[tuple[str, str], ...] = (
    ("Left", "left"),
    ("Right", "right"),
    ("Up", "up"),
    ("Down", "down"),
)
CRS_DIRECTIONAL_FAMILIES = frozenset({"swipe", "slide"})
CRS_TRANSITION_DIRECTIONS = frozenset(direction for _label, direction in CRS_TRANSITION_DIRECTION_OPTIONS)


def _canonical_token(value: Any) -> str:
    token = str(value or "").strip().casefold().replace("-", "_").replace(" ", "_")
    while "__" in token:
        token = token.replace("__", "_")
    return token




def split_crs_transition(value: Any) -> tuple[str, str]:
    """Split a CRS renderer transition into family and optional direction.

    Returns ("", "") for OBS-only/custom transition names so callers can
    preserve those names verbatim rather than accidentally treating them as
    Cut.
    """

    token = _canonical_token(value)
    if token in {"cut", "fade"}:
        return token, ""
    for family in CRS_DIRECTIONAL_FAMILIES:
        prefix = f"{family}_"
        if token.startswith(prefix):
            direction = token[len(prefix):]
            if direction in CRS_TRANSITION_DIRECTIONS:
                return family, direction
    return "", ""


def compose_crs_transition(family: Any, direction: Any = "left") -> str:
    family_token = _canonical_token(family)
    if family_token in {"cut", "fade"}:
        return family_token
    if family_token in CRS_DIRECTIONAL_FAMILIES:
        direction_token = _canonical_token(direction)
        if direction_token not in CRS_TRANSITION_DIRECTIONS:
            direction_token = "left"
        return f"{family_token}_{direction_token}"
    return DEFAULT_CRS_TRANSITION


def crs_transition_family_display_name(value: Any) -> str:
    family, _direction = split_crs_transition(value)
    token = family or _canonical_token(value)
    for label, family_id in CRS_TRANSITION_FAMILY_OPTIONS:
        if family_id == token:
            return label
    return "Fade"


def crs_transition_direction_display_name(value: Any) -> str:
    _family, direction = split_crs_transition(value)
    token = direction or _canonical_token(value)
    for label, direction_id in CRS_TRANSITION_DIRECTION_OPTIONS:
        if direction_id == token:
            return label
    return "Left"


def normalize_crs_transition(value: Any, fallback: str = DEFAULT_CRS_TRANSITION) -> str:
    token = _canonical_token(value)
    if token in CRS_TRANSITION_IDS:
        return token
    fallback_token = _canonical_token(fallback)
    return fallback_token if fallback_token in CRS_TRANSITION_IDS else DEFAULT_CRS_TRANSITION


def crs_transition_kind_or_cut(value: Any) -> str:
    """Map a stored scene-exit name to a CRS renderer transition.

    Legacy settings may still contain an OBS-only/custom name from older
    builds. CRS cannot render those names internally, so Cut remains the safe
    deterministic fallback during migration.
    """

    token = _canonical_token(value)
    return token if token in CRS_TRANSITION_IDS else "cut"


def normalize_crs_transition_duration(value: Any) -> int:
    try:
        duration = int(value)
    except (TypeError, ValueError):
        duration = DEFAULT_CRS_TRANSITION_DURATION
    return max(MIN_CRS_TRANSITION_DURATION, min(MAX_CRS_TRANSITION_DURATION, duration))


def crs_transition_display_name(value: Any) -> str:
    transition_id = normalize_crs_transition(value)
    for label, option_id, _fixed in CRS_TRANSITION_OPTIONS:
        if option_id == transition_id:
            return label
    return "Fade"

