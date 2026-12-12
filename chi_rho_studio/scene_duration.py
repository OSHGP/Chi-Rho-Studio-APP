"""Advisory package visual duration, separate from audio/transport state."""
from __future__ import annotations

import math


def normalize_duration_feedback(payload: dict) -> dict:
    result = {}
    for key, minimum in (("revision", 0), ("sequence", 1)):
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= 2**53 - 1:
            raise ValueError("Invalid duration feedback revision/sequence")
        result[key] = value
    kind = payload.get("kind")
    seconds = payload.get("seconds")
    if kind not in ("finite", "cycle", "open", "static"):
        raise ValueError("Invalid duration estimate kind")
    if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
            or not math.isfinite(seconds) or not 0 <= seconds <= 86400):
        raise ValueError("Invalid duration estimate seconds")
    if kind in ("open", "static") and seconds != 0:
        raise ValueError("Open/static duration must be zero")
    return {**result, "kind": kind, "seconds": float(seconds)}


def duration_label(feedback: dict, translator) -> str:
    if not feedback:
        return ""
    try:
        value = normalize_duration_feedback(feedback)
    except (ValueError, TypeError):
        return ""
    kind = value["kind"]
    if kind == "open":
        return translator.tr("media.duration_open", "No fixed end")
    if kind == "static":
        return translator.tr("media.duration_static", "Static")
    seconds = math.ceil(value["seconds"])
    clock = (f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
             if seconds >= 3600 else f"{seconds // 60:02d}:{seconds % 60:02d}")
    key, fallback = (("media.duration_cycle", "Cycle: ~{time}") if kind == "cycle"
                     else ("media.duration_estimate", "Estimate: ~{time}"))
    return translator.tr(key, fallback).replace("{time}", clock)
