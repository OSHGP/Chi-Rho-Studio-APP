from __future__ import annotations

from .gradient_timeline import normalize_gradient_phase

from .two_color_gradient import gradient_style_fields

import copy
import re

from .obs_transitions import (
    DEFAULT_OBS_TRANSITION,
    DEFAULT_OBS_TRANSITION_DURATION,
    normalize_transition_duration,
    normalize_transition_name,
)

CONTENT_TYPES = ("bible", "hymn", "announcement", "text")
CARD_POSITIONS = {"top", "bottom", "left", "right", "center"}
CARD_SIZES = {"automatic", "small", "medium", "large", "custom", "auto_height", "auto_width"}
TOP_BOTTOM_MIN_CARD_HEIGHT = 35
CONTENT_ANCHORS = {"top", "center", "bottom"}
TEXT_ALIGNMENTS = {"left", "center", "right"}
ASPECT_RATIOS = {"16:9", "4:3"}
MOTION_MODES = {"scroll", "orbital"}
MOTION_DIRECTIONS = {
    "left_to_right",
    "right_to_left",
    "up_to_down",
    "down_to_up",
    "clockwise",
    "counterclockwise",
}
VIDEO_MODES = {"fullscreen", "framed"}
VIDEO_FITS = {"contain", "cover", "stretch"}
MEDIA_ASPECT_RATIOS = {"16:9", "4:3"}
PRESENTATION_COMPONENT_MODES = {"follow", "fixed"}
SCENE_IMAGE_SOURCES = {"component", "image"}
SCENE_IMAGE_STYLES = {"fixed", "random"}

DEFAULT_SCENE_STYLES: dict[str, dict] = {
    "bible": {
        "scroll_mode": "continuous",
        "obs_scene": "",
        "obs_transition": DEFAULT_OBS_TRANSITION,
        "obs_transition_duration": DEFAULT_OBS_TRANSITION_DURATION,
        "card_position": "center",
        "card_size": "large",
        "card_width": 82,
        "card_height": 78,
        "card_fill_edge": False,
        "content_anchor": "center",
        "text_alignment": "left",
        "font_size": 50,
        "line_spacing": 132,
        "background_id": "two_color_gradient",
        "card_id": "simple_frame",
        "card_blur": 50,
        "card_frost": 20,
        "card_ice_coverage": 50,
        "background_color_mode": "theme",
        "background_custom_color": "#000000",
        "background_source": "component",
        "background_image_style": "fixed",
        "background_image_id": "",
        "background_image_fit": "cover",
        "card_source": "component",
        "card_image_style": "fixed",
        "card_image_id": "",
        "card_image_fit": "cover",
        "image_filter": "",
        "background_animate": False,
        "background_motion_mode": "scroll",
        "background_motion_direction": "right_to_left",
        "background_motion_angle": 15,
        "background_motion_speed": 35,
        "background_motion_travel": 50,
        "background_reduced_motion": False,
        "background_intensity": 55,
        "background_flare_intensity": 60,
        "background_rotation": 0,
        "background_opening_size": 60,
        "background_auto_dim": True,
        "background_dim_strength": 22,
        "aspect_ratio": "16:9",
    },
    "hymn": {
        "scroll_mode": "verse_by_verse",
        "hymn_title_page_mode": "title_and_number",
        "obs_scene": "",
        "obs_transition": DEFAULT_OBS_TRANSITION,
        "obs_transition_duration": DEFAULT_OBS_TRANSITION_DURATION,
        "card_position": "center",
        "card_size": "large",
        "card_width": 80,
        "card_height": 75,
        "card_fill_edge": False,
        "content_anchor": "center",
        "text_alignment": "center",
        "font_size": 58,
        "line_spacing": 130,
        "background_id": "gradient",
        "card_id": "rounded_corner",
        "background_color_mode": "theme",
        "background_custom_color": "#000000",
        "background_source": "component",
        "background_image_style": "fixed",
        "background_image_id": "",
        "background_image_fit": "cover",
        "card_source": "component",
        "card_image_style": "fixed",
        "card_image_id": "",
        "card_image_fit": "cover",
        "image_filter": "",
        "background_animate": True,
        "background_motion_mode": "scroll",
        "background_motion_direction": "right_to_left",
        "background_motion_angle": 35,
        "background_motion_speed": 25,
        "background_motion_travel": 50,
        "background_reduced_motion": False,
        "background_intensity": 50,
        "background_flare_intensity": 60,
        "background_rotation": 0,
        "background_opening_size": 60,
        "background_auto_dim": True,
        "background_dim_strength": 18,
        "aspect_ratio": "16:9",
    },
    "announcement": {
        "obs_scene": "",
        "obs_transition": DEFAULT_OBS_TRANSITION,
        "obs_transition_duration": DEFAULT_OBS_TRANSITION_DURATION,
        "video_mode": "fullscreen",
        "video_fit": "contain",
        "media_aspect_ratio": "16:9",
        "video_loop": False,
        "video_muted": False,
        "card_position": "center",
        "card_size": "large",
        "card_width": 82,
        "card_height": 78,
        "card_fill_edge": False,
        "content_anchor": "center",
        "text_alignment": "center",
        "font_size": 50,
        "line_spacing": 130,
        "background_id": "gradient",
        "card_id": "simple_frame",
        "card_blur": 50,
        "card_frost": 20,
        "card_ice_coverage": 50,
        "background_color_mode": "theme",
        "background_custom_color": "#000000",
        "background_source": "component",
        "background_image_style": "fixed",
        "background_image_id": "",
        "background_image_fit": "cover",
        "card_source": "component",
        "card_image_style": "fixed",
        "card_image_id": "",
        "card_image_fit": "cover",
        "image_filter": "",
        "background_animate": True,
        "background_motion_mode": "scroll",
        "background_motion_direction": "right_to_left",
        "background_motion_angle": 20,
        "background_motion_speed": 25,
        "background_motion_travel": 50,
        "background_reduced_motion": False,
        "background_intensity": 50,
        "background_flare_intensity": 60,
        "background_rotation": 0,
        "background_opening_size": 60,
        "background_auto_dim": True,
        "background_dim_strength": 18,
        "aspect_ratio": "16:9",
    },
}

DEFAULT_SCENE_STYLES["text"] = {**copy.deepcopy(DEFAULT_SCENE_STYLES["bible"]),
    "scroll_mode": "verse_by_verse", "text_alignment": "center", "content_anchor": "center"}

DEFAULT_THEME_ASSIGNMENTS = {
    "text": "sanctuary",
    "bible": "sanctuary",
    "hymn": "royal",
    "announcement": "still_waters",
    "presentation": "morning_light",
    "idle": "sanctuary",
}

DEFAULT_PRESENTATION_APPEARANCE = {
    "scroll_mode": "continuous",
    "context_opacity": 35,
    "card_mode": "follow",
    "card_size": "large",
    "card_id": "plain_panel",
    "card_blur": 50,
    "card_frost": 20,
    "card_ice_coverage": 50,
    "card_source": "component",
    "card_image_id": "",
    "card_image_fit": "cover",
    "background_mode": "follow",
    "background_id": "gradient",
    "background_color_mode": "theme",
    "background_custom_color": "#000000",
    "background_source": "component",
    "background_image_id": "",
    "background_image_fit": "cover",
    "background_animate": True,
    "background_motion_mode": "scroll",
    "background_motion_direction": "right_to_left",
    "background_motion_angle": 15,
    "background_motion_speed": 25,
    "background_motion_travel": 50,
    "background_reduced_motion": False,
    "background_intensity": 45,
    "background_flare_intensity": 60,
    "background_rotation": 0,
    "background_opening_size": 60,
    "background_auto_dim": True,
    "background_dim_strength": 18,
}


def normalize_background_color(values) -> dict:
    values = values if isinstance(values, dict) else {}
    mode = str(values.get("color_mode", "theme"))
    color = str(values.get("custom_color", "#000000"))
    return {"color_mode": mode if mode in {"theme", "custom"} else "theme",
            "custom_color": color.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#000000"}


def scene_scroll_mode(content_type, styles, fallback="continuous") -> str:
    style = styles.get(content_type, {}) if isinstance(styles, dict) else {}
    value = style.get("scroll_mode", fallback) if isinstance(style, dict) else fallback
    return value if isinstance(value, str) and value in {"continuous", "verse_by_verse"} else fallback


def normalize_scene_image_fit(value: object, *, allow_contain: bool = True) -> str:
    fit = str(value or "").strip().casefold()
    return fit if fit in VIDEO_FITS and (allow_contain or fit != "contain") else "cover"


def normalize_scene_style(content_type: str, value: dict | None) -> dict:
    if content_type not in CONTENT_TYPES:
        content_type = "bible"
    had_fill_edge = isinstance(value, dict) and "card_fill_edge" in value
    result = copy.deepcopy(DEFAULT_SCENE_STYLES[content_type])
    if isinstance(value, dict):
        result.update(value)

    if content_type == "text":
        result["scroll_mode"] = "verse_by_verse"
        if result.get("card_size") in {"auto_height", "auto_width"}:
            result["card_size"] = "custom"
    if content_type in {"bible", "hymn"}:
        if result.get("scroll_mode") not in {"continuous", "verse_by_verse"}:
            result["scroll_mode"] = DEFAULT_SCENE_STYLES[content_type]["scroll_mode"]
    colors = normalize_background_color({"color_mode": result.get("background_color_mode"),
                                         "custom_color": result.get("background_custom_color")})
    result.update({f"background_{key}": value for key, value in colors.items()})
    result.update(gradient_style_fields(result))

    if content_type == "hymn":
        result["hymn_title_page_mode"] = str(result.get("hymn_title_page_mode", "none") or "none")
        if result["hymn_title_page_mode"] not in {"none", "title", "number", "title_and_number"}:
            result["hymn_title_page_mode"] = "none"

    result["card_auto_height_basis"] = str(result.get("card_auto_height_basis", "") or "")
    result["card_auto_height_overflow"] = bool(result.get("card_auto_height_overflow", False))
    try:
        result["card_auto_height_result_height"] = max(0, min(100, int(result.get("card_auto_height_result_height", 0))))
    except (TypeError, ValueError):
        result["card_auto_height_result_height"] = 0

    result["card_auto_width_basis"] = str(result.get("card_auto_width_basis", "") or "")
    result["card_auto_width_overflow"] = bool(result.get("card_auto_width_overflow", False))
    try:
        result["card_auto_width_result_width"] = max(0, min(100, int(result.get("card_auto_width_result_width", 0))))
    except (TypeError, ValueError):
        result["card_auto_width_result_width"] = 0
    if result.get("card_position") not in CARD_POSITIONS:
        result["card_position"] = DEFAULT_SCENE_STYLES[content_type]["card_position"]
    if result.get("card_size") not in CARD_SIZES:
        result["card_size"] = DEFAULT_SCENE_STYLES[content_type]["card_size"]
    if content_type == "announcement" and result["card_size"] in {"auto_height", "auto_width"}:
        result["card_size"] = "custom"
    if result.get("content_anchor") not in CONTENT_ANCHORS:
        result["content_anchor"] = "center"
    if result.get("text_alignment") not in TEXT_ALIGNMENTS:
        result["text_alignment"] = DEFAULT_SCENE_STYLES[content_type]["text_alignment"]
    if result.get("aspect_ratio") not in ASPECT_RATIOS:
        result["aspect_ratio"] = "16:9"
    if result.get("background_motion_mode") not in MOTION_MODES:
        result["background_motion_mode"] = "scroll"
    if result.get("background_motion_direction") not in MOTION_DIRECTIONS:
        result["background_motion_direction"] = "right_to_left"

    result["card_width"] = max(20, min(100, int(result.get("card_width", 75))))
    result["card_height"] = max(15, min(100, int(result.get("card_height", 70))))
    if content_type != "announcement" and result["card_position"] in {"top", "bottom"}:
        result["card_height"] = max(TOP_BOTTOM_MIN_CARD_HEIGHT, result["card_height"])
    result["card_fill_edge"] = bool(result.get("card_fill_edge", False))
    if not had_fill_edge and result["card_position"] in {"top", "bottom", "left", "right"}:
        result["card_fill_edge"] = (
            result["card_size"] == "automatic"
            or (result["card_position"] in {"top", "bottom"} and result["card_width"] == 100)
            or (result["card_position"] in {"left", "right"} and result["card_height"] == 100)
        )
    if result["card_position"] == "center":
        result["card_fill_edge"] = False
    result["font_size"] = max(24, min(84, int(result.get("font_size", 50))))
    result["line_spacing"] = max(100, min(180, int(result.get("line_spacing", 132))))
    if "background_motion_slant" in result:
        result["background_motion_slant"] = "right" if result["background_motion_slant"] == "right" else "left"
    result["background_motion_angle"] = max(0, min(45, int(result.get("background_motion_angle", 0))))
    result["background_gradient_phase"] = normalize_gradient_phase(result.get("background_gradient_phase", 0))
    result["background_motion_speed"] = max(1, min(100, int(result.get("background_motion_speed", 35))))
    result["background_motion_travel"] = max(1, min(100, int(result.get("background_motion_travel", 50))))
    result["background_reduced_motion"] = bool(result.get("background_reduced_motion", False))
    result["background_intensity"] = max(0, min(100, int(result.get("background_intensity", 50))))
    result["background_flare_intensity"] = max(0, min(100, int(result.get("background_flare_intensity", 60))))
    result["background_rotation"] = max(0, min(100, int(result.get("background_rotation", 0))))
    result["background_opening_size"] = max(0, min(100, int(result.get("background_opening_size", 60))))
    result["card_blur"] = max(0, min(100, int(result.get("card_blur", 50))))
    result["card_frost"] = max(0, min(100, int(result.get("card_frost", 20))))
    result["card_ice_coverage"] = max(0, min(100, int(result.get("card_ice_coverage", 50))))
    result["background_auto_dim"] = bool(result.get("background_auto_dim", True))
    result["background_dim_strength"] = max(0, min(80, int(result.get("background_dim_strength", 20))))
    result["background_animate"] = bool(result.get("background_animate", False))
    result["background_id"] = str(result.get("background_id", "transparent")).strip() or "transparent"
    result["card_id"] = str(result.get("card_id", "simple_frame")).strip() or "simple_frame"
    result["background_source"] = str(result.get("background_source", "component")).strip().casefold()
    if result["background_source"] not in SCENE_IMAGE_SOURCES:
        result["background_source"] = "component"
    result["background_image_style"] = str(result.get("background_image_style", "fixed")).strip().casefold()
    if result["background_image_style"] == "cycle":
        result["background_image_style"] = "random"
    if result["background_image_style"] not in SCENE_IMAGE_STYLES:
        result["background_image_style"] = "fixed"
    result["background_image_id"] = str(result.get("background_image_id", "")).strip()
    result["background_image_fit"] = normalize_scene_image_fit(result.get("background_image_fit"))
    result["image_filter"] = " ".join(str(result.get("image_filter", "")).strip().split())[:60]
    result["card_source"] = str(result.get("card_source", "component")).strip().casefold()
    if result["card_source"] not in SCENE_IMAGE_SOURCES:
        result["card_source"] = "component"
    result["card_image_style"] = str(result.get("card_image_style", "fixed")).strip().casefold()
    if result["card_image_style"] == "cycle":
        result["card_image_style"] = "random"
    if result["card_image_style"] not in SCENE_IMAGE_STYLES:
        result["card_image_style"] = "fixed"
    result["card_image_id"] = str(result.get("card_image_id", "")).strip()
    result["card_adaptive_color"] = result.get("card_adaptive_color") is True
    result["card_image_fit"] = normalize_scene_image_fit(result.get("card_image_fit"), allow_contain=False)
    result["obs_scene"] = str(result.get("obs_scene", "")).strip()
    result["obs_transition"] = normalize_transition_name(result.get("obs_transition"))
    result["obs_transition_duration"] = normalize_transition_duration(
        result.get("obs_transition_duration")
    )

    if content_type == "announcement":
        if result.get("video_mode") not in VIDEO_MODES:
            result["video_mode"] = "fullscreen"
        if result.get("video_fit") not in VIDEO_FITS:
            result["video_fit"] = "contain"
        # Framed Media may move within the stage, retaining one 16:9 surface
        # shared by Image, native Video, and Custom HTML.
        result["card_fill_edge"] = False
        result["media_aspect_ratio"] = "16:9"
        result["video_loop"] = bool(result.get("video_loop", False))
        result["video_muted"] = bool(result.get("video_muted", False))

    return result


def normalize_scene_styles(saved: dict | None, legacy: dict | None = None, *, scroll_mode=None) -> dict[str, dict]:
    saved = saved if isinstance(saved, dict) else {}
    result = {
        content_type: normalize_scene_style(content_type, saved.get(content_type))
        for content_type in CONTENT_TYPES
    }
    # 0.12.x stored one shared style. Use it as the Bible starting point only.
    if not saved and isinstance(legacy, dict) and any(value is not None for value in legacy.values()):
        migrated = {
            "card_position": {
                "text_top": "top",
                "text_bottom": "bottom",
                "text_left": "left",
                "text_right": "right",
                "center": "center",
            }.get(str(legacy.get("text_layout", "")), "top"),
            "content_anchor": legacy.get("content_anchor", "center"),
            "text_alignment": legacy.get("text_alignment", "left"),
            "background_id": legacy.get("background_id", "transparent"),
            "card_id": legacy.get("card_id", "simple_frame"),
            "card_blur": legacy.get("card_blur", 50),
            "card_frost": legacy.get("card_frost", 20),
            "card_ice_coverage": legacy.get("card_ice_coverage", 50),
            "background_animate": legacy.get("background_animate", False),
            "background_motion_mode": legacy.get("background_motion_mode", "scroll"),
            "background_motion_direction": legacy.get("background_motion_direction", "right_to_left"),
            "background_motion_angle": legacy.get("background_motion_angle", 15),
            "background_motion_speed": legacy.get("background_motion_speed", 35),
            "background_motion_travel": legacy.get("background_motion_travel", 50),
            "background_reduced_motion": legacy.get("background_reduced_motion", False),
            "background_intensity": legacy.get("background_intensity", 50),
            "background_flare_intensity": legacy.get("background_flare_intensity", 60),
            "background_rotation": legacy.get("background_rotation", 0),
            "background_opening_size": legacy.get("background_opening_size", 60),
            "background_auto_dim": legacy.get("background_auto_dim", True),
            "background_dim_strength": legacy.get("background_dim_strength", 20),
        }
        result["bible"] = normalize_scene_style("bible", migrated)
    # Preserve the old shared reading mode for existing workspaces. New
    # workspaces use the per-Scene defaults; explicit per-Scene choices win.
    if isinstance(scroll_mode, str) and scroll_mode in {"continuous", "verse_by_verse"}:
        for kind in ("bible", "hymn"):
            stored = saved.get(kind)
            if not isinstance(stored, dict) or "scroll_mode" not in stored:
                result[kind]["scroll_mode"] = scroll_mode
    return result


def normalize_presentation_appearance(value: dict | None) -> dict:
    result = copy.deepcopy(DEFAULT_PRESENTATION_APPEARANCE)
    if isinstance(value, dict):
        result.update(value)

    colors = normalize_background_color({"color_mode": result.get("background_color_mode"),
                                         "custom_color": result.get("background_custom_color")})
    result.update({f"background_{key}": value for key, value in colors.items()})
    result.update(gradient_style_fields(result))
    if result.get("scroll_mode") not in {"continuous", "verse_by_verse"}:
        result["scroll_mode"] = "continuous"
    try:
        result["context_opacity"] = max(10, min(100, int(result.get("context_opacity", 35))))
    except (TypeError, ValueError):
        result["context_opacity"] = 35
    if result.get("card_size") not in {"large", "fullscreen"}:
        result["card_size"] = "large"
    if result.get("card_mode") not in PRESENTATION_COMPONENT_MODES:
        result["card_mode"] = "follow"
    if result.get("background_mode") not in PRESENTATION_COMPONENT_MODES:
        result["background_mode"] = "follow"
    result["card_id"] = str(result.get("card_id", "plain_panel")).strip() or "plain_panel"
    result["card_source"] = str(result.get("card_source", "component")).strip().casefold()
    if result["card_source"] not in SCENE_IMAGE_SOURCES:
        result["card_source"] = "component"
    result["card_image_id"] = str(result.get("card_image_id", "")).strip()
    result["card_image_fit"] = normalize_scene_image_fit(result.get("card_image_fit"), allow_contain=False)
    result["background_id"] = str(result.get("background_id", "gradient")).strip() or "gradient"
    result["background_source"] = str(result.get("background_source", "component")).strip().casefold()
    if result["background_source"] not in SCENE_IMAGE_SOURCES:
        result["background_source"] = "component"
    result["background_image_id"] = str(result.get("background_image_id", "")).strip()
    result["background_image_fit"] = normalize_scene_image_fit(result.get("background_image_fit"))
    if result.get("background_motion_mode") not in MOTION_MODES:
        result["background_motion_mode"] = "scroll"
    if result.get("background_motion_direction") not in MOTION_DIRECTIONS:
        result["background_motion_direction"] = "right_to_left"
    result["background_animate"] = bool(result.get("background_animate", True))
    result["background_reduced_motion"] = bool(result.get("background_reduced_motion", False))
    if "background_motion_slant" in result:
        result["background_motion_slant"] = "right" if result["background_motion_slant"] == "right" else "left"
    result["background_motion_angle"] = max(0, min(45, int(result.get("background_motion_angle", 15))))
    result["background_gradient_phase"] = normalize_gradient_phase(result.get("background_gradient_phase", 0))
    result["background_motion_speed"] = max(1, min(100, int(result.get("background_motion_speed", 25))))
    result["background_motion_travel"] = max(1, min(100, int(result.get("background_motion_travel", 50))))
    result["background_intensity"] = max(0, min(100, int(result.get("background_intensity", 45))))
    result["background_flare_intensity"] = max(0, min(100, int(result.get("background_flare_intensity", 60))))
    result["background_rotation"] = max(0, min(100, int(result.get("background_rotation", 0))))
    result["background_opening_size"] = max(0, min(100, int(result.get("background_opening_size", 60))))
    result["card_blur"] = max(0, min(100, int(result.get("card_blur", 50))))
    result["card_frost"] = max(0, min(100, int(result.get("card_frost", 20))))
    result["card_ice_coverage"] = max(0, min(100, int(result.get("card_ice_coverage", 50))))
    result["background_auto_dim"] = bool(result.get("background_auto_dim", True))
    result["background_dim_strength"] = max(0, min(80, int(result.get("background_dim_strength", 18))))
    return result


def normalize_theme_assignments(saved: dict | None, available_theme_ids: set[str]) -> dict[str, str]:
    from .theme_data import canonical_theme_id

    source = saved if isinstance(saved, dict) else {}
    result: dict[str, str] = {}
    for key, fallback in DEFAULT_THEME_ASSIGNMENTS.items():
        # Older workspaces used the Presentation assignment for Idle too.
        legacy = source.get("presentation", fallback) if key == "idle" else fallback
        selected = canonical_theme_id(source.get(key, legacy))
        if key == "presentation" and selected == "__follow_scene_style__":
            result[key] = selected
            continue
        if selected not in available_theme_ids:
            selected = fallback if fallback in available_theme_ids else next(iter(available_theme_ids), "sanctuary")
        result[key] = selected
    return result
