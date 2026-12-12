"""Renderer preview state from plain scene data, without Qt/editor construction.

Callers supply resolved scene settings, current component metadata and a theme.
The builder copies input data and never reads widgets or writes saved settings.
"""
import copy
import json
from .theme_data import normalize_theme
from .scene_component_fallback import resolve_scene_components


def scene_preview_sample(content_type: str) -> tuple[str, str, list[dict]]:
    # Keep three logical sections available so the persistent Appearance
    # preview can demonstrate Continuous focus/context opacity. Verse by
    # Verse still renders only the active section.
    if content_type == "hymn":
        return (
            "At the Cross",
            "",
            [
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 1,
                    "verse_label": "Verse 1",
                    "text": "Alas, and did my Savior bleed,\nAnd did my Sov'reign die?\nWould He devote that sacred head\nFor sinners such as I?",
                    "paragraph_start": 0,
                },
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 2,
                    "verse_label": "Refrain",
                    "text": "At the cross, at the cross where I first saw the light,\nAnd the burden of my heart rolled away.",
                    "paragraph_start": 0,
                },
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 3,
                    "verse_label": "Verse 2",
                    "text": "Was it for crimes that I have done,\nHe groaned upon the tree?\nAmazing pity! grace unknown!\nAnd love beyond degree!",
                    "paragraph_start": 0,
                },
            ],
        )
    if content_type == "announcement":
        return ("Media Preview", "", [])
    return (
        "Numbers 12:1–3",
        "KJV",
        [
            {
                "book_name": "Numbers",
                "chapter": 12,
                "verse": 1,
                "verse_label": "",
                "text": "And Miriam and Aaron spake against Moses because of the Ethiopian woman whom he had married.",
                "paragraph_start": 1,
            },
            {
                "book_name": "Numbers",
                "chapter": 12,
                "verse": 2,
                "verse_label": "",
                "text": "And they said, Hath the Lord indeed spoken only by Moses? hath he not spoken also by us?",
                "paragraph_start": 0,
            },
            {
                "book_name": "Numbers",
                "chapter": 12,
                "verse": 3,
                "verse_label": "",
                "text": "Now the man Moses was very meek, above all the men which were upon the face of the earth.",
                "paragraph_start": 1,
            },
        ],
    )


def scene_image_preview_url(template_manager, image_type: str, image_id: str) -> str:
    image_id = str(image_id or "").strip()
    if not image_id:
        return ""
    try:
        return template_manager.scene_image_url(image_type, image_id)
    except (KeyError, OSError, ValueError, json.JSONDecodeError):
        return ""


def preview_scene_image_id(
    template_manager, image_type: str, style: str, fixed_id: str, keyword: str = ""
) -> str:
    if style == "fixed" and fixed_id:
        # Manual selection is allowed even when the image is not enabled for
        # Random. The filter controls discovery, not whether a fixed asset
        # can render after it has been selected.
        try:
            template_manager.get_scene_image(image_type, fixed_id)
            return fixed_id
        except (KeyError, OSError, ValueError, json.JSONDecodeError):
            pass
    try:
        images = template_manager.list_scene_images(image_type, enabled_only=True, keyword=keyword)
    except (OSError, ValueError, json.JSONDecodeError):
        images = []
    return str(images[0].get("id", "")) if images else ""


def build_scene_preview_state(
    content_type: str, style: dict, template_manager, translator, theme: dict,
    *, revision: int = 1,
) -> dict:
    style = copy.deepcopy(style)
    background, card = resolve_scene_components(template_manager, style, content_type)
    reference, translation, verses = scene_preview_sample(content_type)
    image_filter = str(style.get("image_filter", ""))
    background_image_id = preview_scene_image_id(
            template_manager,
        "background_image",
        str(style.get("background_image_style", "fixed")),
        str(style.get("background_image_id", "")),
        image_filter,
    ) if str(style.get("background_source", "component")) == "image" else ""
    card_image_id = preview_scene_image_id(
            template_manager,
        "card_image",
        str(style.get("card_image_style", "fixed")),
        str(style.get("card_image_id", "")),
        image_filter,
    ) if str(style.get("card_source", "component")) == "image" else ""
    state = {
        "revision": revision,
        "content_revision": revision,
        "overlay_visible": True,
        "frame_when_overlay_hidden": True,
        "blank": False,
        "transparent_blank": False,
        "idle": False,
        "content_type": content_type,
        "text_layout": (
            f"text_{style.get('card_position', 'center')}"
            if style.get("card_position") != "center"
            else "center"
        ),
        "reference": reference,
        "translation": translation,
        "direction": "ltr",
        "hymn_title": reference if content_type == "hymn" else "",
        "hymn_number": "139" if content_type == "hymn" else "",
        "hymn_number_label": (
            translator.tr(
                "hymns.hymn_number_display",
                "Hymn {number}",
                number="139",
            )
            if content_type == "hymn"
            else ""
        ),
        "hymn_title_page_mode": "none",
        "verses": verses,
        "parallel_enabled": False,
        "parallel_translation": "",
        "parallel_verses": [],
        "scroll_mode": "verse_by_verse",
        "active_verse_index": 0,
        "text_theme": "light",
        "church_theme": normalize_theme(
            theme
        ),
        "presentation_theme": normalize_theme(
            theme
        ),
        "presentation_aspect_ratio": "16:9",
        "settings_preview_media_label": translator.tr(
            "settings.styles.media_preview", "Media Preview"
        ),
        "verse_missing_text": "Verse not available.",
        "media_kind": "image" if content_type == "announcement" else "",
        "image_url": "",
        "media_fit": str(style.get("video_fit", "contain")),
        "video_mode": str(style.get("video_mode", "framed")),
        "video_fit": str(style.get("video_fit", "contain")),
        **style,
        "background_id": background.get("id", "transparent"),
        "background_stylesheet_url": background.get("stylesheet_url", ""),
        "background_fragment_url": background.get("fragment_url", ""),
        "background_script_url": background.get("script_url", ""),
        "background_capabilities": background.get("capabilities", {}),
        "card_id": card.get("id", "plain_panel"),
        "card_stylesheet_url": card.get("stylesheet_url", ""),
        "card_fragment_url": card.get("fragment_url", ""),
        "card_script_url": card.get("script_url", ""),
        "background_image_url": scene_image_preview_url(
            template_manager,
            "background_image", background_image_id
        ),
        "card_image_url": scene_image_preview_url(
            template_manager,
            "card_image", card_image_id
        ),
    }
    return state
