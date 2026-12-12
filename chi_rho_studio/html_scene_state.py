from __future__ import annotations

import math
import re

from .html_scene_contrast import normalize_image_contrast

from .html_scene_manifest import CRS_SCENE_SUPPORTED_USES, CRS_SCENE_THEME_USES


CRS_SCENE_STATE_MESSAGE_TYPE = "chi-rho-scene-state"
CRS_SCENE_STATE_SCHEMA = "chi-rho-studio.scene-state"
CRS_SCENE_STATE_VERSION = 1

_CONTROL_ID_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9._-]{0,63}$"
)


class HtmlSceneStateError(ValueError):
    """Raised when a CRS HTML scene-state message is invalid."""


def normalize_html_scene_theme_overrides(value: object) -> dict:
    """Validate row-aligned, resolved Theme palettes for portable playback."""
    if not isinstance(value, dict):
        raise HtmlSceneStateError("Resolved slide Themes must be an object.")
    if len(value) > 100:
        raise HtmlSceneStateError("Too many resolved slide Theme controls.")
    result = {}
    for name, rows in value.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]{0,129}", name)
            or not isinstance(rows, list)
            or len(rows) > 100
        ):
            raise HtmlSceneStateError("Invalid resolved slide Theme rows.")
        normalized_rows = []
        for palette in rows:
            if palette is None:
                normalized_rows.append(None)
                continue
            if not isinstance(palette, dict) or not palette:
                raise HtmlSceneStateError("Invalid slide Theme palette.")
            normalized = {}
            for use_name, raw_value in palette.items():
                if (
                    use_name not in CRS_SCENE_THEME_USES
                    or not isinstance(raw_value, str)
                    or not raw_value.strip()
                ):
                    raise HtmlSceneStateError("Invalid slide Theme value.")
                normalized[use_name] = raw_value.strip()
            normalized_rows.append(normalized)
        result[name] = normalized_rows
    return result


def _control_value(control_id: str, value: object):
    if isinstance(value, (str, bool)):
        return value

    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    ):
        return value

    if isinstance(value, list):
        normalized_rows: list[dict[str, object]] = []

        for index, row in enumerate(value):
            if not isinstance(row, dict):
                raise HtmlSceneStateError(
                    f"CRS scene-state repeatable control "
                    f"{control_id} item {index + 1} must be an object."
                )

            normalized_row: dict[str, object] = {}

            for raw_id, raw_value in row.items():
                if (
                    not isinstance(raw_id, str)
                    or not _CONTROL_ID_PATTERN.fullmatch(raw_id)
                ):
                    raise HtmlSceneStateError(
                        f"CRS scene-state repeatable control "
                        f"{control_id} contains an invalid child ID."
                    )

                if isinstance(raw_value, (str, bool)):
                    normalized_row[raw_id] = raw_value
                    continue

                if (
                    isinstance(raw_value, (int, float))
                    and not isinstance(raw_value, bool)
                    and math.isfinite(float(raw_value))
                ):
                    normalized_row[raw_id] = raw_value
                    continue

                raise HtmlSceneStateError(
                    f"CRS scene-state repeatable control "
                    f"{control_id} child {raw_id} must contain "
                    "a supported JSON scalar."
                )

            normalized_rows.append(
                normalized_row
            )

        return normalized_rows

    raise HtmlSceneStateError(
        f"CRS scene-state control {control_id} must contain "
        "a supported JSON scalar or repeatable array."
    )


def normalize_html_scene_state(value: object) -> dict:
    """Validate and canonicalize one CRS scene-state message."""

    if not isinstance(value, dict):
        raise HtmlSceneStateError(
            "CRS scene state must be an object."
        )

    allowed_top_level = {
        "type",
        "schema",
        "version",
        "controls",
        "resolved_uses",
        "resolved_theme_overrides",
        "image_contrast",
    }
    unknown_top_level = set(value) - allowed_top_level
    if unknown_top_level:
        names = ", ".join(
            sorted(str(key) for key in unknown_top_level)
        )
        raise HtmlSceneStateError(
            f"Unsupported CRS scene-state properties: {names}"
        )

    if value.get("type") != CRS_SCENE_STATE_MESSAGE_TYPE:
        raise HtmlSceneStateError(
            "CRS scene state has an unsupported message type."
        )

    if value.get("schema") != CRS_SCENE_STATE_SCHEMA:
        raise HtmlSceneStateError(
            "CRS scene state has an unsupported schema."
        )

    version = value.get("version")
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != CRS_SCENE_STATE_VERSION
    ):
        raise HtmlSceneStateError(
            "CRS scene state has an unsupported version."
        )

    controls = value.get("controls")
    if not isinstance(controls, dict):
        raise HtmlSceneStateError(
            "CRS scene-state controls must be an object."
        )

    normalized_controls: dict[str, object] = {}
    for raw_id, raw_value in controls.items():
        if (
            not isinstance(raw_id, str)
            or not _CONTROL_ID_PATTERN.fullmatch(raw_id)
        ):
            raise HtmlSceneStateError(
                "CRS scene state contains an invalid control ID."
            )

        normalized_controls[raw_id] = _control_value(
            raw_id,
            raw_value,
        )

    resolved_uses = value.get("resolved_uses")
    if not isinstance(resolved_uses, dict):
        raise HtmlSceneStateError(
            "CRS scene-state resolved_uses must be an object."
        )

    normalized_uses: dict[str, str] = {}
    for raw_name, raw_value in resolved_uses.items():
        if (
            not isinstance(raw_name, str)
            or raw_name not in CRS_SCENE_SUPPORTED_USES
        ):
            raise HtmlSceneStateError(
                "CRS scene state contains unsupported resolved use: "
                f"{raw_name}"
            )

        if not isinstance(raw_value, str) or not raw_value.strip():
            raise HtmlSceneStateError(
                f"CRS scene-state resolved use {raw_name} "
                "must be a non-empty string."
            )

        normalized_uses[raw_name] = raw_value.strip()

    result = {
        "type": CRS_SCENE_STATE_MESSAGE_TYPE,
        "schema": CRS_SCENE_STATE_SCHEMA,
        "version": CRS_SCENE_STATE_VERSION,
        "controls": normalized_controls,
        "resolved_uses": normalized_uses,
    }
    if "resolved_theme_overrides" in value:
        result["resolved_theme_overrides"] = normalize_html_scene_theme_overrides(
            value["resolved_theme_overrides"]
        )
    if "image_contrast" in value:
        try:
            result["image_contrast"] = normalize_image_contrast(value["image_contrast"], normalized_controls)
        except ValueError as error:
            raise HtmlSceneStateError(str(error)) from error
    return result


def build_html_scene_state(
    *,
    controls: dict | None = None,
    resolved_uses: dict | None = None,
    resolved_theme_overrides: dict | None = None,
    image_contrast: dict | None = None,
) -> dict:
    """Build one validated CRS scene-state message."""

    payload = {
        "type": CRS_SCENE_STATE_MESSAGE_TYPE,
        "schema": CRS_SCENE_STATE_SCHEMA,
        "version": CRS_SCENE_STATE_VERSION,
        "controls": controls if isinstance(controls, dict) else {},
        "resolved_uses": resolved_uses if isinstance(resolved_uses, dict) else {},
    }
    if resolved_theme_overrides:
        payload["resolved_theme_overrides"] = resolved_theme_overrides
    if image_contrast:
        payload["image_contrast"] = image_contrast
    return normalize_html_scene_state(payload)
