from __future__ import annotations

import math
from pathlib import PurePosixPath

from .html_scene_manifest import (
    html_scene_theme_control_default,
    html_scene_theme_control_value_is_valid,
)


class HtmlSceneValueError(ValueError):
    "Raised when effective CRS HTML scene values cannot be resolved."


_HTML_SCENE_ASSET_PREFIX = (
    "/user-assets/html-scene-assets/"
)
_HTML_SCENE_IMAGE_SUFFIXES = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".svg",
    }
)


def html_scene_image_control_value_is_valid(
    value: object,
) -> bool:
    """Validate one editable CRS-managed scene image URL."""

    if value == "":
        return True

    if not isinstance(value, str):
        return False

    if value != value.strip():
        return False

    if not value.startswith(
        _HTML_SCENE_ASSET_PREFIX
    ):
        return False

    relative_text = value[
        len(_HTML_SCENE_ASSET_PREFIX):
    ]

    if (
        not relative_text
        or "\\" in relative_text
    ):
        return False

    relative = PurePosixPath(
        relative_text
    )

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) < 2
        or relative.suffix.casefold()
        not in _HTML_SCENE_IMAGE_SUFFIXES
    ):
        return False

    return all(
        part not in {"", ".", ".."}
        for part in relative.parts
    )


_HTML_SCENE_AUDIO_SUFFIXES = frozenset(
    {
        ".mp3",
        ".ogg",
        ".wav",
    }
)


def html_scene_audio_control_value_is_valid(
    value: object,
) -> bool:
    """Validate one editable CRS-managed scene audio URL."""

    if value == "":
        return True

    if not isinstance(value, str):
        return False

    if value != value.strip():
        return False

    if not value.startswith(
        _HTML_SCENE_ASSET_PREFIX
    ):
        return False

    relative_text = value[
        len(_HTML_SCENE_ASSET_PREFIX):
    ]

    if (
        not relative_text
        or chr(92) in relative_text
    ):
        return False

    relative = PurePosixPath(
        relative_text
    )

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) < 2
        or relative.suffix.casefold()
        not in _HTML_SCENE_AUDIO_SUFFIXES
    ):
        return False

    return all(
        part not in {"", ".", ".."}
        for part in relative.parts
    )


def _resolve_control_scope(
    controls: object,
    source: dict,
    resolved: dict[str, object],
) -> None:
    # Resolve scalar controls, flattening layout-only groups into one scope.
    if not isinstance(controls, list):
        return

    missing = object()

    for control in controls:
        if not isinstance(control, dict):
            continue

        control_type = str(control.get("type", "")).strip()

        if control_type == "group":
            child_controls = control.get("controls", [])
            if not isinstance(child_controls, list):
                raise HtmlSceneValueError(
                    "CRS scene group has invalid child controls."
                )
            _resolve_control_scope(
                child_controls,
                source,
                resolved,
            )
            continue

        control_id = str(control.get("id", "")).strip()
        if not control_id:
            continue

        raw_value = source.get(control_id, missing)

        if control_type == "repeatable":
            child_controls = control.get(
                "controls",
                [],
            )
            minimum = control.get(
                "min_items",
                0,
            )
            maximum = control.get(
                "max_items",
                25,
            )

            if (
                not isinstance(child_controls, list)
                or not child_controls
                or isinstance(minimum, bool)
                or not isinstance(minimum, int)
                or minimum < 0
                or isinstance(maximum, bool)
                or not isinstance(maximum, int)
                or maximum < 1
                or minimum > maximum
            ):
                raise HtmlSceneValueError(
                    f"CRS scene control {control_id} "
                    "has an invalid repeatable definition."
                )

            fallback = control.get("default")
            if not isinstance(fallback, list):
                fallback = [
                    {}
                    for _index in range(minimum)
                ]

            if (
                len(fallback) < minimum
                or len(fallback) > maximum
                or not all(
                    isinstance(row, dict)
                    for row in fallback
                )
            ):
                raise HtmlSceneValueError(
                    f"CRS scene control {control_id} "
                    "has an invalid repeatable default."
                )

            rows = raw_value

            if (
                rows is missing
                or not isinstance(rows, list)
                or len(rows) < minimum
                or len(rows) > maximum
                or not all(
                    isinstance(row, dict)
                    for row in rows
                )
            ):
                rows = fallback

            resolved_rows: list[dict[str, object]] = []

            for row in rows:
                resolved_row: dict[str, object] = {}

                _resolve_control_scope(
                    child_controls,
                    row,
                    resolved_row,
                )

                resolved_rows.append(
                    resolved_row
                )

            resolved[control_id] = resolved_rows

        elif control_type in {"text", "multiline", "markdown"}:
            fallback = control.get("default", "")
            if not isinstance(fallback, str):
                fallback = ""

            value = raw_value
            if value is missing or not isinstance(value, str):
                value = fallback

            resolved[control_id] = value

        elif control_type == "image":
            value = (
                ""
                if raw_value is missing
                else raw_value
            )

            if not html_scene_image_control_value_is_valid(
                value
            ):
                raise HtmlSceneValueError(
                    f"CRS scene image control {control_id} "
                    "must contain an empty value or a managed "
                    "/user-assets/html-scene-assets/ URL."
                )

            resolved[control_id] = value

        elif control_type == "audio":
            value = (
                ""
                if raw_value is missing
                else raw_value
            )

            if not html_scene_audio_control_value_is_valid(
                value
            ):
                raise HtmlSceneValueError(
                    f"CRS scene audio control {control_id} "
                    "must contain an empty value or a managed "
                    "/user-assets/html-scene-assets/ URL."
                )

            resolved[control_id] = value

        elif control_type == "checkbox":
            fallback = control.get("default", False)
            if not isinstance(fallback, bool):
                fallback = False

            value = raw_value
            if value is missing or not isinstance(value, bool):
                value = fallback

            resolved[control_id] = value

        elif control_type == "choice":
            options = control.get("options", [])
            if not isinstance(options, list) or not options:
                raise HtmlSceneValueError(
                    f"CRS scene control {control_id} "
                    "has no declared choices."
                )

            fallback = control.get("default", options[0])
            if not isinstance(fallback, str) or fallback not in options:
                fallback = options[0]

            value = raw_value
            if (
                value is missing
                or not isinstance(value, str)
                or value not in options
            ):
                value = fallback

            resolved[control_id] = value

        elif control_type in {"theme", "theme_override"}:
            fallback = html_scene_theme_control_default(
                control
            )
            if not fallback:
                raise HtmlSceneValueError(
                    f"CRS scene control {control_id} "
                    "has no available Theme source."
                )

            value = raw_value
            if (
                value is missing
                or not html_scene_theme_control_value_is_valid(
                    control,
                    value,
                )
            ):
                value = fallback

            resolved[control_id] = value

        elif control_type in {"slider", "spinbox"}:
            minimum = control.get("min")
            maximum = control.get("max")

            if (
                isinstance(minimum, bool)
                or isinstance(maximum, bool)
                or not isinstance(minimum, (int, float))
                or not isinstance(maximum, (int, float))
                or not math.isfinite(float(minimum))
                or not math.isfinite(float(maximum))
                or maximum <= minimum
            ):
                raise HtmlSceneValueError(
                    f"CRS scene control {control_id} "
                    "has an invalid numeric range."
                )

            fallback = control.get("default", minimum)
            if (
                isinstance(fallback, bool)
                or not isinstance(fallback, (int, float))
                or not math.isfinite(float(fallback))
                or fallback < minimum
                or fallback > maximum
            ):
                fallback = minimum

            value = raw_value
            if (
                value is missing
                or isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or value < minimum
                or value > maximum
            ):
                value = fallback

            resolved[control_id] = value

        else:
            raise HtmlSceneValueError(
                f"CRS scene control {control_id} "
                f"has unsupported type: {control_type}"
            )


def resolve_html_scene_control_values(
    manifest: dict | None,
    stored_values: dict | None,
) -> dict[str, object]:
    "Resolve effective operator values for one CRS-aware HTML scene."

    if not isinstance(manifest, dict):
        return {}

    controls = manifest.get("controls", [])
    if not isinstance(controls, list):
        return {}

    source = stored_values if isinstance(stored_values, dict) else {}
    resolved: dict[str, object] = {}

    _resolve_control_scope(
        controls,
        source,
        resolved,
    )

    return resolved
