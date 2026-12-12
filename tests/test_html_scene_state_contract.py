from __future__ import annotations

import copy
import math

from chi_rho_studio.html_scene_state import (
    CRS_SCENE_STATE_MESSAGE_TYPE,
    CRS_SCENE_STATE_SCHEMA,
    CRS_SCENE_STATE_VERSION,
    HtmlSceneStateError,
    build_html_scene_state,
    normalize_html_scene_state,
)
from chi_rho_studio.html_scene_values import (
    HtmlSceneValueError,
    resolve_html_scene_control_values,
)


def expect_state_error(value: object) -> None:
    try:
        normalize_html_scene_state(value)
    except HtmlSceneStateError:
        return
    raise AssertionError("Invalid CRS scene state was accepted")


manifest = {
    "controls": [
        {
            "id": "headline",
            "type": "text",
            "default": "Welcome",
        },
        {
            "id": "show_phone",
            "type": "checkbox",
            "default": True,
        },
        {
            "id": "layout",
            "type": "choice",
            "options": ["Classic", "Modern"],
            "default": "Modern",
        },
        {
            "id": "opacity",
            "type": "slider",
            "min": 0.2,
            "max": 1.0,
            "default": 0.75,
        },
        {
            "id": "subtitle",
            "type": "text",
        },
        {
            "id": "enabled",
            "type": "checkbox",
        },
        {
            "id": "alignment",
            "type": "choice",
            "options": ["Left", "Center"],
        },
        {
            "id": "scale",
            "type": "slider",
            "min": 1,
            "max": 5,
        },
    ]
}

stored_values = {
    "headline": "Sunday Worship",
    "layout": "retired option",
    "opacity": 99,
    "obsolete": "ignored",
}

resolved_controls = resolve_html_scene_control_values(
    manifest,
    stored_values,
)

assert resolved_controls == {
    "headline": "Sunday Worship",
    "show_phone": True,
    "layout": "Modern",
    "opacity": 0.75,
    "subtitle": "",
    "enabled": False,
    "alignment": "Left",
    "scale": 1,
}

resolved_uses = {
    "church.name": " Example Church ",
    "church.phone": "555-0100",
    "theme.accent": "#C3A15C",
}

controls_before = copy.deepcopy(resolved_controls)
uses_before = copy.deepcopy(resolved_uses)

state = build_html_scene_state(
    controls=resolved_controls,
    resolved_uses=resolved_uses,
)

assert state == {
    "type": CRS_SCENE_STATE_MESSAGE_TYPE,
    "schema": CRS_SCENE_STATE_SCHEMA,
    "version": CRS_SCENE_STATE_VERSION,
    "controls": {
        "headline": "Sunday Worship",
        "show_phone": True,
        "layout": "Modern",
        "opacity": 0.75,
        "subtitle": "",
        "enabled": False,
        "alignment": "Left",
        "scale": 1,
    },
    "resolved_uses": {
        "church.name": "Example Church",
        "church.phone": "555-0100",
        "theme.accent": "#C3A15C",
    },
}

# Building scene state is pure.
assert resolved_controls == controls_before
assert resolved_uses == uses_before

# The message deliberately carries only resolved scene values. Source/package
# identity belongs to Bake, not to the live/draft delivery contract.
assert "source" not in state
assert "package_checksum_sha256" not in repr(state)
assert "entry_point" not in repr(state)

# Empty state is valid and remains a complete protocol message.
assert build_html_scene_state() == {
    "type": CRS_SCENE_STATE_MESSAGE_TYPE,
    "schema": CRS_SCENE_STATE_SCHEMA,
    "version": CRS_SCENE_STATE_VERSION,
    "controls": {},
    "resolved_uses": {},
}

invalid = copy.deepcopy(state)
invalid["future"] = True
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["type"] = "future-message"
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["schema"] = "future.schema"
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["version"] = 2
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["version"] = True
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["controls"]["not a valid id"] = "value"
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["controls"]["headline"] = ["not", "scalar"]
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["controls"]["opacity"] = math.inf
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["resolved_uses"]["future.capability"] = "future"
expect_state_error(invalid)

invalid = copy.deepcopy(state)
invalid["resolved_uses"]["church.address"] = "   "
expect_state_error(invalid)

# Defensive value resolution has a neutral error type. Normally these malformed
# definitions cannot survive manifest normalization, but preview/Bake callers
# must not depend on a Bake-specific exception merely to resolve controls.
try:
    resolve_html_scene_control_values(
        {
            "controls": [
                {
                    "id": "layout",
                    "type": "choice",
                    "options": [],
                }
            ]
        },
        {},
    )
except HtmlSceneValueError:
    pass
else:
    raise AssertionError(
        "Malformed choice control did not raise HtmlSceneValueError"
    )

try:
    resolve_html_scene_control_values(
        {
            "controls": [
                {
                    "id": "opacity",
                    "type": "slider",
                    "min": 1,
                    "max": 1,
                }
            ]
        },
        {},
    )
except HtmlSceneValueError:
    pass
else:
    raise AssertionError(
        "Malformed slider control did not raise HtmlSceneValueError"
    )

print("CRS HTML scene-state contract tests passed.")
