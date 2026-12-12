from __future__ import annotations

from typing import Any

DEFAULT_OBS_TRANSITION = "Cut"
DEFAULT_OBS_TRANSITION_DURATION = 300
MIN_OBS_TRANSITION_DURATION = 50
MAX_OBS_TRANSITION_DURATION = 20_000


def normalize_transition_name(value: Any) -> str:
    return str(value or "").strip() or DEFAULT_OBS_TRANSITION


def normalize_transition_duration(value: Any) -> int:
    try:
        duration = int(value)
    except (TypeError, ValueError):
        duration = DEFAULT_OBS_TRANSITION_DURATION
    return max(MIN_OBS_TRANSITION_DURATION, min(MAX_OBS_TRANSITION_DURATION, duration))


def normalize_transition_list(value: Any) -> list[dict[str, Any]]:
    source = value if isinstance(value, list) else []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()

    for item in source:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("transitionName") or "").strip()
            kind = str(item.get("kind") or item.get("transitionKind") or "").strip()
            fixed = bool(item.get("fixed", item.get("transitionFixed", False)))
        else:
            name = str(item or "").strip()
            kind = ""
            fixed = False
        if not name or name in seen:
            continue
        if name.casefold() == DEFAULT_OBS_TRANSITION.casefold() or "cut" in kind.casefold():
            fixed = True
        result.append({"name": name, "kind": kind, "fixed": fixed})
        seen.add(name)

    cut_index = next(
        (
            index
            for index, transition in enumerate(result)
            if transition["name"].casefold() == DEFAULT_OBS_TRANSITION.casefold()
            or "cut" in str(transition.get("kind", "")).casefold()
        ),
        -1,
    )
    if cut_index < 0:
        result.insert(
            0,
            {"name": DEFAULT_OBS_TRANSITION, "kind": "cut_transition", "fixed": True},
        )
    elif cut_index > 0:
        result.insert(0, result.pop(cut_index))

    return result


def transition_is_fixed(transitions: Any, name: Any) -> bool:
    selected = normalize_transition_name(name)
    for transition in normalize_transition_list(transitions):
        if transition["name"] == selected:
            return bool(transition.get("fixed", False))
    return selected.casefold() == DEFAULT_OBS_TRANSITION.casefold()


def normalize_transition_profile(value: Any) -> dict[str, Any]:
    source = value if isinstance(value, dict) else {}
    return {
        "transition": normalize_transition_name(source.get("transition")),
        "duration": normalize_transition_duration(source.get("duration")),
    }
