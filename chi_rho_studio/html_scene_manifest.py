from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .html_scene_capture import normalize_capture_definition
from .theme_data import normalize_theme
from .package_origin import normalize_source_id


CRS_SCENE_MANIFEST_FILENAME = "crs-scene.json"
CRS_SCENE_SCHEMA = "chi-rho-studio.scene"
CRS_SCENE_VERSION = 1

# Public HTML capability names deliberately remain separate from the
# workspace's internal Church Identity storage keys.
CRS_SCENE_CHURCH_USE_FIELDS = {
    "church.name": "name",
    "church.logo": "logo_url",
    "church.address": "address",
    "church.phone": "phone",
    "church.bible_verse": "bible_verse",
    "church.saying": "saying",
}

# Theme values are a deliberately documented subset of the normalized
# CRS Theme model. Keep this list explicit so adding an internal Theme
# field does not silently expand the public HTML scene contract.
CRS_SCENE_THEME_USES = frozenset(
    {
        "theme.primary",
        "theme.secondary",
        "theme.accent",
        "theme.accent_secondary",
        "theme.background",
        "theme.background_alt",
        "theme.card_background",
        "theme.card_border",
        "theme.text_primary",
        "theme.text_secondary",
        "theme.text_dark",
        "theme.shadow",
        "theme.font_family",
        "theme.display_font_family",
    }
)

# Passive values CRS currently knows how to provide to a scene.
# Unknown uses remain valid so newer scenes can still be stored by
# an older CRS and reported as unsupported later during Bake.
CRS_SCENE_SUPPORTED_USES = frozenset(
    {
        "church.name",
        "church.logo",
        "church.address",
        "church.phone",
        "church.bible_verse",
        "church.saying",
    }
) | CRS_SCENE_THEME_USES

# Keep scene-authored operator controls deliberately small.
CRS_SCENE_CONTROL_TYPES = frozenset(
    {
        "text",
        "multiline",
        "markdown",
        "image",
        "audio",
        "theme",
        "theme_override",
        "checkbox",
        "choice",
        "slider",
        "spinbox",
        "group",
        "repeatable",
    }
)

_CONTROL_ID_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9._-]{0,63}$"
)

_THEME_ID_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9._-]{0,63}$"
)


class HtmlSceneManifestError(ValueError):
    """Raised when a CRS-aware Custom HTML manifest is invalid."""


def partition_html_scene_uses(
    manifest: dict | None,
) -> tuple[list[str], list[str]]:
    """Split declared uses into supported and currently unsupported names."""

    if not isinstance(manifest, dict):
        return [], []

    raw_uses = manifest.get("uses", [])
    if not isinstance(raw_uses, list):
        return [], []

    supported: list[str] = []
    unsupported: list[str] = []

    for value in raw_uses:
        if not isinstance(value, str):
            continue
        name = value.strip()
        if not name:
            continue

        if name in CRS_SCENE_SUPPORTED_USES:
            supported.append(name)
        else:
            unsupported.append(name)

    return supported, unsupported


def resolve_html_scene_church_uses(
    manifest: dict | None,
    church_identity: dict | None,
) -> dict[str, str]:
    """Resolve declared Church Identity values for one HTML scene.

    Empty or unavailable values remain unresolved so a later Bake validation
    step can report missing declared inputs instead of silently baking blanks.
    """

    if not isinstance(manifest, dict) or not isinstance(church_identity, dict):
        return {}

    raw_uses = manifest.get("uses", [])
    if not isinstance(raw_uses, list):
        return {}

    resolved: dict[str, str] = {}

    for raw_use in raw_uses:
        if not isinstance(raw_use, str):
            continue

        use_name = raw_use.strip()
        field = CRS_SCENE_CHURCH_USE_FIELDS.get(use_name)
        if field is None:
            continue

        value = str(church_identity.get(field, "") or "").strip()
        if value:
            resolved[use_name] = value

    return resolved


def resolve_html_scene_theme_uses(
    manifest: dict | None,
    theme: dict | None,
) -> dict[str, str]:
    """Resolve only Theme values explicitly declared by one HTML scene.

    This is intentionally a pure value resolver. It does not mutate the
    manifest, Theme, Media record, queue occurrence, renderer state, or HTML.
    A later Bake step can persist the returned values as Media-artifact
    Bake provenance.
    """

    if not isinstance(manifest, dict) or not isinstance(theme, dict):
        return {}

    raw_uses = manifest.get("uses", [])
    if not isinstance(raw_uses, list):
        return {}

    declared_theme_uses = [
        value.strip()
        for value in raw_uses
        if isinstance(value, str)
        and value.strip() in CRS_SCENE_THEME_USES
    ]

    if not declared_theme_uses:
        return {}

    normalized_theme = normalize_theme(theme)
    resolved: dict[str, str] = {}

    for use_name in declared_theme_uses:
        theme_key = use_name.removeprefix("theme.")
        value = normalized_theme.get(theme_key)

        if isinstance(value, str) and value:
            resolved[use_name] = value

    return resolved


def resolve_html_scene_theme_overrides(
    manifest: dict | None,
    controls: dict | None,
    *,
    media_theme: dict | None = None,
    theme_profiles: dict | None = None,
) -> dict[str, list[dict[str, str] | None]]:
    """Snapshot selected row Themes; inherit and HTML presets need no palette."""
    if not isinstance(manifest, dict) or not isinstance(controls, dict):
        return {}

    result: dict[str, list[dict[str, str] | None]] = {}

    def visit(definitions: object) -> None:
        if not isinstance(definitions, list):
            return
        for definition in definitions:
            if not isinstance(definition, dict):
                continue
            if definition.get("type") == "group":
                visit(definition.get("controls"))
                continue
            if definition.get("type") != "repeatable":
                continue
            theme_children = [
                child for child in definition.get("controls", [])
                if isinstance(child, dict)
                and child.get("type") == "theme_override"
            ]
            if not theme_children:
                continue
            rows = controls.get(definition.get("id"))
            if not isinstance(rows, list):
                continue
            for child in theme_children:
                palettes: list[dict[str, str] | None] = []
                for row in rows:
                    selected = row.get(child.get("id")) if isinstance(row, dict) else None
                    profile = None
                    if selected == "crs:media":
                        profile = media_theme
                    elif isinstance(selected, str) and selected.startswith("crs:"):
                        if isinstance(theme_profiles, dict):
                            profile = theme_profiles.get(selected.removeprefix("crs:"))
                    palette = (
                        resolve_html_scene_theme_uses(manifest, profile)
                        if isinstance(profile, dict) else None
                    )
                    palettes.append(palette or None)
                result[f"{definition['id']}.{child['id']}"] = palettes

    visit(manifest.get("controls"))
    return result


def _control_error(
    control_id: str,
    message: str,
) -> HtmlSceneManifestError:
    if control_id:
        detail = f"control {control_id}: {message}"
    else:
        detail = f"control: {message}"

    return HtmlSceneManifestError(
        f"{CRS_SCENE_MANIFEST_FILENAME} {detail}"
    )


def _required_string(
    value: object,
    *,
    control_id: str,
    field: str,
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _control_error(
            control_id,
            f"{field} must be a non-empty string.",
        )
    return value.strip()


def _finite_number(
    value: object,
    *,
    control_id: str,
    field: str,
) -> int | float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        raise _control_error(
            control_id,
            f"{field} must be a finite number.",
        )
    return value


def _normalize_visible_when(
    value: object,
    *,
    control_id: str,
) -> dict:
    """Normalize one simple sibling-equality visibility condition."""

    if not isinstance(value, dict):
        raise _control_error(
            control_id,
            "visible_when must be a JSON object.",
        )

    unknown_keys = set(value) - {
        "control",
        "equals",
        "not_equals",
    }
    if unknown_keys:
        names = ", ".join(
            sorted(
                str(key)
                for key in unknown_keys
            )
        )
        raise _control_error(
            control_id,
            "visible_when has unsupported "
            f"properties: {names}",
        )

    controller_id = _required_string(
        value.get("control"),
        control_id=control_id,
        field="visible_when control",
    )

    if not _CONTROL_ID_PATTERN.fullmatch(
        controller_id
    ):
        raise _control_error(
            control_id,
            "visible_when control must name "
            "a valid control id.",
        )

    operators = [
        name
        for name in (
            "equals",
            "not_equals",
        )
        if name in value
    ]

    if len(operators) != 1:
        raise _control_error(
            control_id,
            "visible_when must contain exactly "
            "one of equals or not_equals.",
        )

    operator = operators[0]
    expected = value[operator]

    if isinstance(expected, str):
        expected = expected.strip()
    elif not isinstance(expected, bool):
        raise _control_error(
            control_id,
            f"visible_when {operator} must be "
            "a string or boolean.",
        )

    return {
        "control": controller_id,
        operator: expected,
    }


def _validate_visible_when_siblings(
    controls: list[dict],
) -> None:
    """Validate simple conditions against direct sibling controls."""

    siblings = {
        str(
            control.get(
                "id",
                "",
            )
        ).strip(): control
        for control in controls
        if isinstance(control, dict)
        and str(
            control.get(
                "id",
                "",
            )
        ).strip()
    }

    for control in controls:
        if not isinstance(control, dict):
            continue

        condition = control.get(
            "visible_when"
        )
        if not isinstance(condition, dict):
            continue

        control_id = str(
            control.get(
                "id",
                "",
            )
        ).strip()

        controller_id = str(
            condition.get(
                "control",
                "",
            )
        ).strip()

        if controller_id == control_id:
            raise _control_error(
                control_id,
                "visible_when may not reference "
                "the control itself.",
            )

        controller = siblings.get(
            controller_id
        )
        if controller is None:
            raise _control_error(
                control_id,
                "visible_when control must name "
                "a sibling in the same controls array.",
            )

        controller_type = str(
            controller.get(
                "type",
                "",
            )
        ).strip()

        operator = (
            "equals"
            if "equals" in condition
            else "not_equals"
        )
        expected = condition.get(
            operator
        )

        if controller_type == "choice":
            options = controller.get(
                "options",
                [],
            )

            if (
                not isinstance(expected, str)
                or not isinstance(
                    options,
                    list,
                )
                or expected not in options
            ):
                raise _control_error(
                    control_id,
                    f"visible_when {operator} must "
                    "match one declared option "
                    f"of choice control "
                    f"{controller_id}.",
                )

            continue

        if controller_type == "checkbox":
            if not isinstance(
                expected,
                bool,
            ):
                raise _control_error(
                    control_id,
                    f"visible_when {operator} must be "
                    "true or false for checkbox "
                    f"control {controller_id}.",
                )

            continue

        if controller_type == "audio" and expected == "" and isinstance(expected, str):
            continue

        raise _control_error(
            control_id,
            "visible_when controller "
            f"{controller_id} must be "
            "a choice, checkbox, or audio presence control (empty string).",
        )


def _normalize_theme_presets(
    value: object,
    *,
    control_id: str,
) -> list[dict]:
    if not isinstance(value, list):
        raise _control_error(
            control_id,
            "theme themes must be an array.",
        )

    normalized: list[dict] = []
    seen_ids: set[str] = set()

    for raw_theme in value:
        if not isinstance(raw_theme, dict):
            raise _control_error(
                control_id,
                "theme entries must be JSON objects.",
            )

        unknown_keys = set(raw_theme) - {"id", "label"}
        if unknown_keys:
            names = ", ".join(
                sorted(str(key) for key in unknown_keys)
            )
            raise _control_error(
                control_id,
                f"theme entry has unsupported properties: {names}",
            )

        theme_id = _required_string(
            raw_theme.get("id"),
            control_id=control_id,
            field="theme id",
        )
        if not _THEME_ID_PATTERN.fullmatch(theme_id):
            raise _control_error(
                control_id,
                "theme id must start with a letter and contain only "
                "letters, numbers, '.', '_' or '-'.",
            )

        if theme_id in seen_ids:
            raise _control_error(
                control_id,
                f"duplicate theme id: {theme_id}",
            )
        seen_ids.add(theme_id)

        label = _required_string(
            raw_theme.get("label"),
            control_id=control_id,
            field="theme label",
        )

        normalized.append(
            {
                "id": theme_id,
                "label": label,
            }
        )

    return normalized


def html_scene_theme_control_value_is_valid(
    control: dict,
    value: object,
    *,
    allow_specific_crs: bool = True,
) -> bool:
    """Return whether one namespaced Theme-control value is structurally valid."""

    if not isinstance(control, dict):
        return False

    if not isinstance(value, str) or not value or value != value.strip():
        return False

    themes = control.get("themes", [])
    html_theme_ids = {
        str(theme.get("id", ""))
        for theme in themes
        if isinstance(theme, dict) and theme.get("id")
    }

    if value == "inherit":
        return control.get("type") == "theme_override"

    if value.startswith("html:"):
        return value.removeprefix("html:") in html_theme_ids

    if not bool(control.get("allow_crs_themes", False)):
        return False

    if value == "crs:media":
        return True

    if not allow_specific_crs or not value.startswith("crs:"):
        return False

    theme_id = value.removeprefix("crs:")
    return bool(_THEME_ID_PATTERN.fullmatch(theme_id))


def html_scene_theme_control_default(control: dict) -> str:
    """Return the deterministic fallback for one normalized Theme control."""

    declared = control.get("default")
    if html_scene_theme_control_value_is_valid(
        control,
        declared,
        allow_specific_crs=False,
    ):
        return str(declared)

    if control.get("type") == "theme_override":
        return "inherit"

    themes = control.get("themes", [])
    if isinstance(themes, list):
        for theme in themes:
            if not isinstance(theme, dict):
                continue
            theme_id = str(theme.get("id", "")).strip()
            if theme_id:
                return f"html:{theme_id}"

    if bool(control.get("allow_crs_themes", False)):
        return "crs:media"

    return ""


def _html_scene_theme_controls(controls: object) -> list[dict]:
    if not isinstance(controls, list):
        return []

    result: list[dict] = []

    for control in controls:
        if not isinstance(control, dict):
            continue

        if str(control.get("type", "")).strip() == "group":
            result.extend(
                _html_scene_theme_controls(
                    control.get("controls", [])
                )
            )
        elif str(control.get("type", "")).strip() == "theme":
            result.append(control)

    return result


def _top_level_theme_overrides(controls: object) -> list[dict]:
    """Find row-only selectors used outside a repeatable row."""
    if not isinstance(controls, list):
        return []
    result = []
    for control in controls:
        if not isinstance(control, dict):
            continue
        if control.get("type") == "group":
            result.extend(_top_level_theme_overrides(control.get("controls")))
        elif control.get("type") == "theme_override":
            result.append(control)
    return result


def find_html_scene_theme_control(
    manifest: dict | None,
) -> dict | None:
    """Return the scene's single Theme control, when declared."""

    if not isinstance(manifest, dict):
        return None

    controls = _html_scene_theme_controls(
        manifest.get("controls", [])
    )
    return controls[0] if controls else None


def _normalize_controls(
    values: object,
    *,
    scope_ids: set[str] | None = None,
) -> list[dict]:
    # Normalize one ordered control scope. Layout-only groups share the
    # surrounding value namespace, so child scalar IDs remain globally unique
    # within that scope.
    if not isinstance(values, list):
        raise _control_error(
            "",
            "controls must be an array.",
        )

    seen_ids = scope_ids if scope_ids is not None else set()
    normalized: list[dict] = []

    for raw_control in values:
        normalized.append(
            _normalize_control(
                raw_control,
                scope_ids=seen_ids,
            )
        )

    _validate_visible_when_siblings(
        normalized
    )

    return normalized


def _repeatable_child_default(
    control: dict,
) -> object:
    control_type = str(
        control.get("type", "")
    ).strip()

    if control_type in {
        "text",
        "multiline",
        "markdown",
        "image",
        "audio",
    }:
        return control.get("default", "")

    if control_type == "checkbox":
        return control.get("default", False)

    if control_type == "choice":
        options = control.get("options", [])
        if not isinstance(options, list) or not options:
            return ""
        return control.get("default", options[0])

    if control_type == "theme_override":
        return control.get("default", "inherit")

    if control_type in {"slider", "spinbox"}:
        return control.get(
            "default",
            control.get("min"),
        )

    return None


def _normalize_repeatable_default_item(
    value: object,
    *,
    control_id: str,
    item_index: int,
    controls: list[dict],
) -> dict:
    if not isinstance(value, dict):
        raise _control_error(
            control_id,
            f"default item {item_index + 1} must be an object.",
        )

    child_ids = {
        str(child.get("id", "")).strip()
        for child in controls
        if isinstance(child, dict)
        and str(child.get("id", "")).strip()
    }

    unknown_keys = set(value) - child_ids
    if unknown_keys:
        names = ", ".join(
            sorted(str(key) for key in unknown_keys)
        )
        raise _control_error(
            control_id,
            f"default item {item_index + 1} contains "
            f"unsupported fields: {names}",
        )

    normalized: dict[str, object] = {}

    for child in controls:
        child_id = str(
            child.get("id", "")
        ).strip()
        child_type = str(
            child.get("type", "")
        ).strip()

        if not child_id:
            continue

        raw_value = (
            value[child_id]
            if child_id in value
            else _repeatable_child_default(child)
        )

        if (
            child_type == "image"
            and raw_value != ""
        ):
            raise _control_error(
                control_id,
                f"default item {item_index + 1} field "
                f"{child_id} image must be empty.",
            )

        if (
            child_type == "audio"
            and raw_value != ""
        ):
            raise _control_error(
                control_id,
                f"default item {item_index + 1} field "
                f"{child_id} audio must be empty.",
            )

        if child_type in {
            "text",
            "multiline",
            "markdown",
            "image",
            "audio",
        }:
            if not isinstance(raw_value, str):
                raise _control_error(
                    control_id,
                    f"default item {item_index + 1} field "
                    f"{child_id} must be a string.",
                )
            normalized[child_id] = raw_value

        elif child_type == "checkbox":
            if not isinstance(raw_value, bool):
                raise _control_error(
                    control_id,
                    f"default item {item_index + 1} field "
                    f"{child_id} must be true or false.",
                )
            normalized[child_id] = raw_value

        elif child_type == "choice":
            options = child.get("options", [])
            if (
                not isinstance(raw_value, str)
                or not isinstance(options, list)
                or raw_value not in options
            ):
                raise _control_error(
                    control_id,
                    f"default item {item_index + 1} field "
                    f"{child_id} must match one declared option.",
                )
            normalized[child_id] = raw_value

        elif child_type == "theme_override":
            if not html_scene_theme_control_value_is_valid(child, raw_value):
                raise _control_error(
                    control_id,
                    f"default item {item_index + 1} field "
                    f"{child_id} must name a Theme or inherit.",
                )
            normalized[child_id] = raw_value

        elif child_type in {"slider", "spinbox"}:
            minimum = child.get("min")
            maximum = child.get("max")

            if (
                isinstance(raw_value, bool)
                or not isinstance(raw_value, (int, float))
                or not math.isfinite(float(raw_value))
                or not isinstance(minimum, (int, float))
                or not isinstance(maximum, (int, float))
                or raw_value < minimum
                or raw_value > maximum
            ):
                raise _control_error(
                    control_id,
                    f"default item {item_index + 1} field "
                    f"{child_id} must be within its declared range.",
                )

            normalized[child_id] = raw_value

        else:
            raise _control_error(
                control_id,
                f"repeatable child {child_id} uses unsupported "
                f"type: {child_type}",
            )

    return normalized


def _normalize_control(
    value: object,
    *,
    scope_ids: set[str],
) -> dict:
    if not isinstance(value, dict):
        raise _control_error(
            "",
            "entries must be JSON objects.",
        )

    raw_id = str(value.get("id", "") or "").strip()
    control_type = _required_string(
        value.get("type"),
        control_id=raw_id,
        field="type",
    ).casefold()

    if control_type not in CRS_SCENE_CONTROL_TYPES:
        raise _control_error(
            raw_id,
            f"unsupported type: {control_type}",
        )

    if control_type == "group":
        allowed_keys = {
            "type",
            "label",
            "controls",
        }

        label = _required_string(
            value.get("label"),
            control_id="",
            field="group label",
        )

        child_controls = value.get("controls")
        if not isinstance(child_controls, list) or not child_controls:
            raise _control_error(
                "",
                f"group {label}: controls must be a non-empty array.",
            )

        unknown_keys = set(value) - allowed_keys
        if unknown_keys:
            names = ", ".join(
                sorted(str(key) for key in unknown_keys)
            )
            raise _control_error(
                "",
                f"group {label}: unsupported properties: {names}",
            )

        return {
            "type": "group",
            "label": label,
            "controls": _normalize_controls(
                child_controls,
                scope_ids=scope_ids,
            ),
        }

    control_id = _required_string(
        value.get("id"),
        control_id="",
        field="id",
    )

    if not _CONTROL_ID_PATTERN.fullmatch(control_id):
        raise _control_error(
            control_id,
            "id must start with a letter and contain only "
            "letters, numbers, '.', '_' or '-'.",
        )

    if control_id in scope_ids:
        raise _control_error(
            control_id,
            "duplicate control id.",
        )
    scope_ids.add(control_id)

    allowed_keys = {
        "id",
        "type",
        "label",
        "default",
        "visible_when",
        "help",
    }

    normalized = {
        "id": control_id,
        "type": control_type,
    }

    if "label" in value:
        normalized["label"] = _required_string(
            value["label"],
            control_id=control_id,
            field="label",
        )

    if "help" in value:
        note = value["help"]
        if not isinstance(note, str) or len(note) > 4000:
            raise _control_error(control_id, "help must be a string of at most 4000 characters.")
        normalized["help"] = note.strip()

    if control_type == "repeatable":
        allowed_keys.update(
            {
                "item_label",
                "min_items",
                "max_items",
                "max_items_by",
                "preview_focus",
                "preview_capture",
                "inherit_on_insert",
                "controls",
            }
        )

        if "item_label" in value:
            normalized["item_label"] = _required_string(
                value["item_label"],
                control_id=control_id,
                field="item_label",
            )

        min_items = value.get("min_items", 0)
        max_items = value.get("max_items", 25)

        if (
            isinstance(min_items, bool)
            or not isinstance(min_items, int)
            or min_items < 0
        ):
            raise _control_error(
                control_id,
                "min_items must be a non-negative integer.",
            )

        if (
            isinstance(max_items, bool)
            or not isinstance(max_items, int)
            or max_items < 1
            or max_items > 100
        ):
            raise _control_error(
                control_id,
                "max_items must be an integer from 1 through 100.",
            )

        if min_items > max_items:
            raise _control_error(
                control_id,
                "min_items must not exceed max_items.",
            )

        if "min_items" in value:
            normalized["min_items"] = min_items

        if "max_items" in value:
            normalized["max_items"] = max_items

        if "max_items_by" in value:
            rule = value["max_items_by"]
            if (
                not isinstance(rule, dict)
                or set(rule) != {"control", "values"}
                or not isinstance(rule["control"], str)
                or not rule["control"].strip()
                or not isinstance(rule["values"], dict)
                or not rule["values"]
            ):
                raise _control_error(control_id, "max_items_by needs control and values.")
            limits = {}
            for choice, count in rule["values"].items():
                if (
                    not isinstance(choice, str) or not choice.strip()
                    or isinstance(count, bool) or not isinstance(count, int)
                    or not min_items <= count <= max_items
                ):
                    raise _control_error(control_id, "max_items_by values must be between min_items and max_items.")
                limits[choice] = count
            normalized["max_items_by"] = {
                "control": rule["control"].strip(), "values": limits,
            }

        if "preview_focus" in value:
            preview_focus = value[
                "preview_focus"
            ]

            if not isinstance(
                preview_focus,
                bool,
            ):
                raise _control_error(
                    control_id,
                    "preview_focus must be true or false.",
                )

            normalized[
                "preview_focus"
            ] = preview_focus

        child_controls = value.get("controls")
        if (
            not isinstance(child_controls, list)
            or not child_controls
        ):
            raise _control_error(
                control_id,
                "controls must be a non-empty array.",
            )

        normalized_children = _normalize_controls(
            child_controls,
            scope_ids=set(),
        )

        for child in normalized_children:
            child_type = str(
                child.get("type", "")
            ).strip()
            child_id = str(
                child.get("id", "")
            ).strip()

            if child_type in {
                "group",
                "repeatable",
                "theme",
            }:
                raise _control_error(
                    control_id,
                    "repeatable rows currently support only "
                    "text, multiline, markdown, image, checkbox, choice, "
                    "slider, and spinbox controls.",
                )

        if "inherit_on_insert" in value:
            inherit_on_insert = value[
                "inherit_on_insert"
            ]

            if not isinstance(
                inherit_on_insert,
                list,
            ):
                raise _control_error(
                    control_id,
                    "inherit_on_insert must be an array.",
                )

            child_ids = {
                str(
                    child.get("id", "")
                ).strip()
                for child
                in normalized_children
                if isinstance(child, dict)
            }

            normalized_inherit: list[str] = []
            seen_inherit: set[str] = set()

            for inherited_id in (
                inherit_on_insert
            ):
                if (
                    not isinstance(
                        inherited_id,
                        str,
                    )
                    or not inherited_id.strip()
                ):
                    raise _control_error(
                        control_id,
                        "inherit_on_insert entries "
                        "must be non-empty strings.",
                    )

                inherited_id = (
                    inherited_id.strip()
                )

                if (
                    inherited_id
                    not in child_ids
                ):
                    raise _control_error(
                        control_id,
                        "inherit_on_insert entry "
                        f"{inherited_id} must name "
                        "a direct repeatable child control.",
                    )

                if inherited_id in seen_inherit:
                    raise _control_error(
                        control_id,
                        "inherit_on_insert contains "
                        f"duplicate child id: "
                        f"{inherited_id}",
                    )

                seen_inherit.add(
                    inherited_id
                )
                normalized_inherit.append(
                    inherited_id
                )

            normalized[
                "inherit_on_insert"
            ] = normalized_inherit

        if "preview_capture" in value:
            try:
                normalized["preview_capture"] = normalize_capture_definition(
                    value["preview_capture"], normalized_children)
            except ValueError as error:
                raise _control_error(control_id, str(error)) from error

        normalized["controls"] = normalized_children

        if "default" in value:
            default = value["default"]

            if not isinstance(default, list):
                raise _control_error(
                    control_id,
                    "repeatable default must be an array.",
                )

            if (
                len(default) < min_items
                or len(default) > max_items
            ):
                raise _control_error(
                    control_id,
                    "repeatable default item count must be within "
                    "min_items and max_items.",
                )

            normalized["default"] = [
                _normalize_repeatable_default_item(
                    item,
                    control_id=control_id,
                    item_index=index,
                    controls=normalized_children,
                )
                for index, item in enumerate(default)
            ]

    elif control_type in {"text", "multiline", "markdown"}:
        if control_type == "text":
            allowed_keys.add("format")
            if "format" in value:
                if value["format"] != "duration" or value.get("church_identity") is True:
                    raise _control_error(control_id, "text format must be duration, without church_identity.")
                normalized["format"] = "duration"
        allowed_keys.add("church_identity")
        allowed_keys.add("placeholder")

        if "placeholder" in value:
            placeholder = value["placeholder"]
            if not isinstance(placeholder, str):
                raise _control_error(
                    control_id,
                    f"{control_type} placeholder must be a string.",
                )
            normalized["placeholder"] = placeholder

        if "church_identity" in value:
            church_identity = value["church_identity"]
            if not isinstance(church_identity, bool):
                raise _control_error(
                    control_id,
                    "church_identity must be true or false.",
                )
            normalized["church_identity"] = church_identity

        if "default" in value:
            default = value["default"]
            if not isinstance(default, str):
                raise _control_error(
                    control_id,
                    f"{control_type} default must be a string.",
                )
            normalized["default"] = default

    elif control_type == "image":
        allowed_keys.add("contrast_map")
        if "contrast_map" in value:
            if type(value["contrast_map"]) is not bool:
                raise _control_error(control_id, "contrast_map must be a boolean.")
            normalized["contrast_map"] = value["contrast_map"]
        if "default" in value:
            raise _control_error(
                control_id,
                "image controls cannot declare a default; "
                "operator-selected images belong to the "
                "local CRS workspace.",
            )

    elif control_type == "audio":
        if "default" in value:
            raise _control_error(
                control_id,
                "audio controls cannot declare a default; "
                "operator-selected audio belongs to the "
                "local CRS workspace.",
            )

    elif control_type == "checkbox":
        if "default" in value:
            default = value["default"]
            if not isinstance(default, bool):
                raise _control_error(
                    control_id,
                    "checkbox default must be true or false.",
                )
            normalized["default"] = default

    elif control_type == "choice":
        allowed_keys.update(
            {
                "options",
                "presentation",
            }
        )

        presentation = value.get(
            "presentation",
            "dropdown",
        )
        if not isinstance(
            presentation,
            str,
        ):
            raise _control_error(
                control_id,
                "choice presentation must be a string.",
            )

        presentation = (
            presentation.strip().casefold()
        )
        if presentation not in {
            "dropdown",
            "radio",
        }:
            raise _control_error(
                control_id,
                "choice presentation must be "
                "dropdown or radio.",
            )

        if "presentation" in value:
            normalized["presentation"] = (
                presentation
            )

        options = value.get("options")
        if not isinstance(options, list) or not options:
            raise _control_error(
                control_id,
                "choice options must be a non-empty array.",
            )

        normalized_options: list[str] = []
        seen_options: set[str] = set()

        for option in options:
            option_name = _required_string(
                option,
                control_id=control_id,
                field="choice option",
            )

            if option_name in seen_options:
                raise _control_error(
                    control_id,
                    f"duplicate choice option: {option_name}",
                )

            seen_options.add(option_name)
            normalized_options.append(option_name)

        normalized["options"] = normalized_options

        if "default" in value:
            default = value["default"]
            if not isinstance(default, str):
                raise _control_error(
                    control_id,
                    "choice default must be a string.",
                )

            default = default.strip()

            if default not in seen_options:
                raise _control_error(
                    control_id,
                    "choice default must match one declared option.",
                )

            normalized["default"] = default

    elif control_type in {"theme", "theme_override"}:
        allowed_keys.update(
            {
                "themes",
                "allow_crs_themes",
            }
        )

        raw_themes = value.get("themes", [])
        normalized_themes = _normalize_theme_presets(
            raw_themes,
            control_id=control_id,
        )

        allow_crs_themes = value.get(
            "allow_crs_themes",
            False,
        )
        if not isinstance(allow_crs_themes, bool):
            raise _control_error(
                control_id,
                "allow_crs_themes must be true or false.",
            )

        if not normalized_themes and not allow_crs_themes:
            raise _control_error(
                control_id,
                "theme control must declare HTML themes, "
                "allow CRS Themes, or both.",
            )

        if "themes" in value:
            normalized["themes"] = normalized_themes

        if "allow_crs_themes" in value:
            normalized["allow_crs_themes"] = allow_crs_themes

        validation_control = {
            "type": control_type,
            "themes": normalized_themes,
            "allow_crs_themes": allow_crs_themes,
        }

        if "default" in value:
            default = value["default"]
            if not isinstance(default, str):
                raise _control_error(
                    control_id,
                    "theme default must be a string.",
                )

            default = default.strip()

            if not html_scene_theme_control_value_is_valid(
                validation_control,
                default,
                allow_specific_crs=False,
            ):
                raise _control_error(
                    control_id,
                    "theme default must name a declared HTML theme, "
                    "crs:media, or inherit for a row override.",
                )

            normalized["default"] = default

    elif control_type in {"slider", "spinbox"}:
        allowed_keys.update(
            {
                "min",
                "max",
                "step",
            }
        )

        minimum = _finite_number(
            value.get("min"),
            control_id=control_id,
            field="min",
        )
        maximum = _finite_number(
            value.get("max"),
            control_id=control_id,
            field="max",
        )

        if maximum <= minimum:
            raise _control_error(
                control_id,
                "max must be greater than min.",
            )

        normalized["min"] = minimum
        normalized["max"] = maximum

        if "step" in value:
            step = _finite_number(
                value["step"],
                control_id=control_id,
                field="step",
            )

            if step <= 0:
                raise _control_error(
                    control_id,
                    "step must be greater than zero.",
                )

            normalized["step"] = step

        if "default" in value:
            default = _finite_number(
                value["default"],
                control_id=control_id,
                field="default",
            )

            if default < minimum or default > maximum:
                raise _control_error(
                    control_id,
                    "default must be within min and max.",
                )

            normalized["default"] = default

    if "visible_when" in value:
        normalized["visible_when"] = (
            _normalize_visible_when(
                value["visible_when"],
                control_id=control_id,
            )
        )

    unknown_keys = set(value) - allowed_keys
    if unknown_keys:
        names = ", ".join(
            sorted(str(key) for key in unknown_keys)
        )
        raise _control_error(
            control_id,
            f"unsupported properties: {names}",
        )

    return normalized

def load_html_scene_manifest(root: Path) -> dict | None:
    """Load and normalize an optional root-level CRS scene manifest."""

    root = Path(root).expanduser().resolve()
    manifest_path = root / CRS_SCENE_MANIFEST_FILENAME

    if not manifest_path.exists():
        return None

    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} must be a regular file."
        )

    try:
        raw = json.loads(
            manifest_path.read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise HtmlSceneManifestError(
            f"Could not read {CRS_SCENE_MANIFEST_FILENAME}: {error}"
        ) from error

    if not isinstance(raw, dict):
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} must contain a JSON object."
        )

    if raw.get("schema") != CRS_SCENE_SCHEMA:
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} has an unsupported schema."
        )

    version = raw.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} version must be an integer."
        )

    if version != CRS_SCENE_VERSION:
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} version "
            f"{version} is not supported."
        )

    package_id = raw.get("package_id")
    if package_id is not None:
        try:
            package_id = normalize_source_id(package_id)
        except ValueError as error:
            raise HtmlSceneManifestError(f"{CRS_SCENE_MANIFEST_FILENAME} package_id: {error}") from error

    package_version = raw.get("package_version")
    if package_version is not None and (
        not isinstance(package_version, str)
        or not package_version.strip()
        or len(package_version.strip()) > 64
    ):
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} package_version must be "
            "a non-empty string of at most 64 characters."
        )

    suggested_name = None
    view_state = None
    if 'view_state' in raw:
        from .html_view_state import normalize_view_definition
        try:
            view_state = normalize_view_definition(raw['view_state'])
        except ValueError as error:
            raise HtmlSceneManifestError(str(error)) from error
    if 'suggested_name' in raw:
        from .html_package_naming import normalize_suggested_name
        try:
            suggested_name = normalize_suggested_name(raw['suggested_name'])
        except ValueError as error:
            raise HtmlSceneManifestError(str(error)) from error

    if "duration_estimate" in raw and not isinstance(raw["duration_estimate"], bool):
        raise HtmlSceneManifestError("duration_estimate must be true or false.")

    if "settled_preview" in raw and not isinstance(raw["settled_preview"], bool):
        raise HtmlSceneManifestError("settled_preview must be true or false.")

    uses = raw.get("uses")
    if not isinstance(uses, list):
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} uses must be an array."
        )

    normalized_uses: list[str] = []
    seen_uses: set[str] = set()

    for value in uses:
        if not isinstance(value, str) or not value.strip():
            raise HtmlSceneManifestError(
                f"{CRS_SCENE_MANIFEST_FILENAME} uses entries "
                "must be non-empty strings."
            )

        name = value.strip()

        if name in seen_uses:
            raise HtmlSceneManifestError(
                f"{CRS_SCENE_MANIFEST_FILENAME} contains duplicate "
                f"uses entry: {name}"
            )

        seen_uses.add(name)
        normalized_uses.append(name)

    controls = raw.get("controls")
    if not isinstance(controls, list):
        raise HtmlSceneManifestError(
            f"{CRS_SCENE_MANIFEST_FILENAME} controls must be an array."
        )

    normalized_controls = _normalize_controls(controls)

    def flatten(declared: list[dict]) -> list[dict]:
        result = []
        for item in declared:
            if item.get("type") == "group":
                result.extend(flatten(item["controls"]))
            else:
                result.append(item)
        return result

    top_controls = flatten(normalized_controls)
    by_id = {control["id"]: control for control in top_controls}
    for control in top_controls:
        rule = control.get("max_items_by")
        if not isinstance(rule, dict):
            continue
        controller = by_id.get(rule["control"])
        if (
            controller is None or controller.get("type") != "choice"
            or not set(rule["values"]).issubset(set(controller["options"]))
        ):
            raise _control_error(
                control["id"],
                "max_items_by control must name a choice with matching options.",
            )

    theme_controls = _html_scene_theme_controls(
        normalized_controls
    )
    misplaced = _top_level_theme_overrides(normalized_controls)
    if misplaced:
        raise _control_error(
            str(misplaced[0].get("id", "")),
            "theme_override is only supported inside repeatable rows.",
        )
    if len(theme_controls) > 1:
        raise _control_error(
            str(theme_controls[1].get("id", "")),
            "only one theme control is allowed per scene.",
        )

    normalized = {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": normalized_uses,
        "controls": normalized_controls,
    }
    if "duration_estimate" in raw:
        normalized["duration_estimate"] = raw["duration_estimate"]
    if "settled_preview" in raw:
        normalized["settled_preview"] = raw["settled_preview"]
    if package_id is not None:
        normalized["package_id"] = package_id
    if package_version is not None:
        normalized["package_version"] = package_version.strip()
    if suggested_name is not None:
        normalized['suggested_name'] = suggested_name
    if view_state is not None:
        normalized['view_state'] = view_state
    return normalized
