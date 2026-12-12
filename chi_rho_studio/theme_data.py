from __future__ import annotations

import copy
import re

# Built-in Church Themes are protected starting palettes. Make a custom copy
# to edit them. Themes provide semantic colors and typography; backgrounds
# supply atmosphere, cards supply readability, and the
# scene renderer remains responsible for placement and geometry.
DEFAULT_THEMES = {
    "sanctuary": {
        "id": "sanctuary",
        "name": "Sanctuary",
        "primary": "#173A5E",
        "secondary": "#A9B0B8",
        "accent": "#C8A85B",
        "accent_secondary": "#DCCB92",
        "background": "#081521",
        "background_alt": "#10283F",
        "card_background": "#10283F",
        "card_border": "#C8A85B",
        "text_primary": "#FFFDF5",
        "text_secondary": "#DCCB92",
        "text_dark": "#1B2430",
        "shadow": "#000000",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "'Palatino Linotype', Palatino, Georgia, serif",
        "built_in": True,
    },
    "mercy_rain": {
        "id": "mercy_rain",
        "name": "Mercy Rain",
        "primary": "#536F8A",
        "secondary": "#7C8790",
        "accent": "#5D9A98",
        "accent_secondary": "#BED8D6",
        "background": "#18242E",
        "background_alt": "#26343E",
        "card_background": "#25333D",
        "card_border": "#AAB4BC",
        "text_primary": "#F2F5F5",
        "text_secondary": "#BED8D6",
        "text_dark": "#1F2A31",
        "shadow": "#0B1116",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "'Trebuchet MS', Arial, sans-serif",
        "built_in": True,
    },
    "morning_light": {
        "id": "morning_light",
        "name": "Morning Light",
        "primary": "#A8CDE3",
        "secondary": "#F0C6A5",
        "accent": "#D2A64A",
        "accent_secondary": "#806B45",
        "background": "#F4EBD8",
        "background_alt": "#E8DCC4",
        "card_background": "#FFF8E9",
        "card_border": "#D2A64A",
        "text_primary": "#4A4540",
        "text_secondary": "#806B45",
        "text_dark": "#2A2724",
        "shadow": "#6B5E4C",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "'Trebuchet MS', Arial, sans-serif",
        "built_in": True,
    },
    "harvest": {
        "id": "harvest",
        "name": "Wheat Harvest",
        "primary": "#7A8345",
        "secondary": "#C9AE72",
        "accent": "#A65B36",
        "accent_secondary": "#795335",
        "background": "#473426",
        "background_alt": "#67503B",
        "card_background": "#FFF3D8",
        "card_border": "#B48742",
        "text_primary": "#39291D",
        "text_secondary": "#795335",
        "text_dark": "#292016",
        "shadow": "#130F0B",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "'Palatino Linotype', Palatino, Georgia, serif",
        "built_in": True
    },
    "crimson": {
        "id": "crimson",
        "name": "Crimson",
        "primary": "#9F2635",
        "secondary": "#732331",
        "accent": "#C5A16C",
        "accent_secondary": "#C9908C",
        "background": "#F0E7D8",
        "background_alt": "#A29687",
        "card_background": "#FFFCF5",
        "card_border": "#9F2635",
        "text_primary": "#332522",
        "text_secondary": "#895B51",
        "text_dark": "#261B1B",
        "shadow": "#3E2F0B",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "Georgia, 'Times New Roman', serif",
        "built_in": True
    },
    "olive_harvest": {
        "id": "olive_harvest",
        "name": "Olive Harvest",
        "primary": "#929B56",
        "secondary": "#D1B374",
        "accent": "#C77745",
        "accent_secondary": "#59613D",
        "background": "#263321",
        "background_alt": "#435236",
        "card_background": "#F5F2DC",
        "card_border": "#A39554",
        "text_primary": "#283322",
        "text_secondary": "#59613D",
        "text_dark": "#1D281A",
        "shadow": "#10160D",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "'Palatino Linotype', Palatino, Georgia, serif",
        "built_in": True
    },
    "still_waters": {
        "id": "still_waters",
        "name": "Still Waters",
        "primary": "#5D768A",
        "secondary": "#8FBDBA",
        "accent": "#C6D1D8",
        "accent_secondary": "#8FBDBA",
        "background": "#17242D",
        "background_alt": "#263943",
        "card_background": "#243842",
        "card_border": "#8FBDBA",
        "text_primary": "#F5F7F7",
        "text_secondary": "#C6D1D8",
        "text_dark": "#1B252B",
        "shadow": "#080D10",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "Verdana, Geneva, sans-serif",
        "built_in": True,
    },
    "royal": {
        "id": "royal",
        "name": "Royal",
        "primary": "#4C285D",
        "secondary": "#7B263F",
        "accent": "#C3A15C",
        "accent_secondary": "#E0C98F",
        "background": "#140D17",
        "background_alt": "#28152E",
        "card_background": "#2A172D",
        "card_border": "#C3A15C",
        "text_primary": "#FFF5DF",
        "text_secondary": "#E0C98F",
        "text_dark": "#1B111D",
        "shadow": "#080509",
        "font_family": "Georgia, 'Times New Roman', serif",
        "display_font_family": "'Palatino Linotype', Palatino, Georgia, serif",
        "built_in": True,
    },
    "high_contrast_dark": {
        "id": "high_contrast_dark",
        "name": "High Contrast Dark",
        "primary": "#FFFFFF",
        "secondary": "#FFFFFF",
        "accent": "#FFFF00",
        "accent_secondary": "#00FFFF",
        "background": "#000000",
        "background_alt": "#000000",
        "card_background": "#000000",
        "card_border": "#FFFFFF",
        "text_primary": "#FFFFFF",
        "text_secondary": "#FFFFFF",
        "text_dark": "#000000",
        "shadow": "#000000",
        "font_family": "Arial, Helvetica, sans-serif",
        "display_font_family": "Arial, Helvetica, sans-serif",
        "built_in": True,
    },
    "high_contrast_light": {
        "id": "high_contrast_light",
        "name": "High Contrast Light",
        "primary": "#000000",
        "secondary": "#000000",
        "accent": "#000080",
        "accent_secondary": "#005050",
        "background": "#FFFFFF",
        "background_alt": "#FFFFFF",
        "card_background": "#FFFFFF",
        "card_border": "#000000",
        "text_primary": "#000000",
        "text_secondary": "#000000",
        "text_dark": "#000000",
        "shadow": "#FFFFFF",
        "font_family": "Arial, Helvetica, sans-serif",
        "display_font_family": "Arial, Helvetica, sans-serif",
        "built_in": True,
    },
}

# Snapshot used only to preserve existing Harvest assignments during upgrade.
PREVIOUS_HARVEST = {'id': 'harvest', 'name': 'Harvest', 'primary': '#7A8345', 'secondary': '#C9AE72', 'accent': '#A65B36', 'accent_secondary': '#E2C995', 'background': '#2A2119', 'background_alt': '#473426', 'card_background': '#3B2C21', 'card_border': '#C9AE72', 'text_primary': '#FFF4DC', 'text_secondary': '#E2C995', 'text_dark': '#2A2119', 'shadow': '#130F0B', 'font_family': "Georgia, 'Times New Roman', serif", 'display_font_family': "'Palatino Linotype', Palatino, Georgia, serif", 'built_in': True}

# 0.14.7 and earlier built-in IDs are mapped to the new starting palettes.
# Assignments migrate automatically. Exact old defaults are not re-added to the
# selector, while user-modified old built-ins are retained as custom themes.
LEGACY_THEME_ID_MAP = {
    "dark_blue_gold": "sanctuary",
    "tech_blue": "still_waters",
    "royal_purple": "royal",
    "burgundy_gold": "royal",
    "burgundy_cream": "royal",
    "soft_white": "morning_light",
    "forest_green": "harvest",
}

LEGACY_BUILTIN_THEMES = {
    "dark_blue_gold": {"primary": "#153A5B", "accent": "#D4AF37", "background": "#06131F", "panel": "#102A43", "light_text": "#FFFDF6", "dark_text": "#17130A", "frame": "#D4AF37", "font_family": "Georgia, 'Times New Roman', serif"},
    "tech_blue": {"primary": "#0B7DFF", "accent": "#45C7FF", "background": "#05080C", "panel": "#08131F", "light_text": "#F1F7FB", "dark_text": "#161616", "frame": "#45C7FF", "font_family": "Georgia, 'Times New Roman', serif"},
    "royal_purple": {"primary": "#5B2A86", "accent": "#C6A6FF", "background": "#130C1C", "panel": "#241431", "light_text": "#FBF8FF", "dark_text": "#1A1220", "frame": "#B993E6", "font_family": "Georgia, 'Times New Roman', serif"},
    "burgundy_gold": {"primary": "#741D32", "accent": "#D9B44A", "background": "#17090D", "panel": "#351018", "light_text": "#FFF9EB", "dark_text": "#21160A", "frame": "#D9B44A", "font_family": "Georgia, 'Times New Roman', serif"},
    "burgundy_cream": {"primary": "#6F1D32", "accent": "#E8DCC5", "background": "#18090E", "panel": "#35111C", "light_text": "#FFF8E8", "dark_text": "#24150F", "frame": "#E8DCC5", "font_family": "Georgia, 'Times New Roman', serif"},
    "soft_white": {"primary": "#D9D5CC", "accent": "#A89F91", "background": "#F3F0E8", "panel": "#FFFDF8", "light_text": "#FFFFFF", "dark_text": "#25231F", "frame": "#B8B0A3", "font_family": "Georgia, 'Times New Roman', serif"},
    "forest_green": {"primary": "#1F6A4A", "accent": "#8DD7B7", "background": "#07140E", "panel": "#0D2A1D", "light_text": "#F1FFF8", "dark_text": "#102019", "frame": "#78C6A3", "font_family": "Georgia, 'Times New Roman', serif"},
}

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
THEME_COLOR_KEYS = (
    "primary",
    "secondary",
    "accent",
    "accent_secondary",
    "background",
    "background_alt",
    "card_background",
    "card_border",
    "text_primary",
    "text_secondary",
    "text_dark",
    "shadow",
)
FONT_KEYS = ("font_family", "display_font_family")


def canonical_theme_id(theme_id: object) -> str:
    value = str(theme_id or "").strip()
    return LEGACY_THEME_ID_MAP.get(value, value)


def _legacy_to_semantic(theme: dict) -> dict:
    """Accept 0.14.7 theme files without freezing the old key names."""
    result = dict(theme)
    if "accent_secondary" not in result:
        result["accent_secondary"] = result.get("accent")
    if "secondary" not in result:
        result["secondary"] = result.get("accent", result.get("primary"))
    if "background_alt" not in result:
        result["background_alt"] = result.get("panel", result.get("background"))
    if "card_background" not in result:
        result["card_background"] = result.get("panel", result.get("background_alt", result.get("background")))
    if "card_border" not in result:
        result["card_border"] = result.get("frame", result.get("accent"))
    if "text_primary" not in result:
        result["text_primary"] = result.get("light_text", "#FFFFFF")
    if "text_secondary" not in result:
        result["text_secondary"] = result.get("accent", result.get("text_primary"))
    if "text_dark" not in result:
        result["text_dark"] = result.get("dark_text", "#202020")
    if "shadow" not in result:
        result["shadow"] = "#000000"
    if "display_font_family" not in result:
        result["display_font_family"] = result.get("font_family")
    return result


def _add_legacy_aliases(theme: dict) -> dict:
    """Keep older renderer/package consumers working during the transition."""
    result = dict(theme)
    result["panel"] = result["card_background"]
    result["light_text"] = result["text_primary"]
    result["dark_text"] = result["text_dark"]
    result["frame"] = result["card_border"]
    return result


def normalize_theme(theme: dict, fallback_id: str = "sanctuary") -> dict:
    fallback_id = canonical_theme_id(fallback_id)
    fallback = DEFAULT_THEMES.get(fallback_id, DEFAULT_THEMES["sanctuary"])
    base = dict(fallback)
    if isinstance(theme, dict):
        base.update(_legacy_to_semantic(theme))

    for key in THEME_COLOR_KEYS:
        value = str(base.get(key, fallback[key])).strip()
        if not HEX_COLOR_RE.fullmatch(value):
            value = base["accent"] if key == "accent_secondary" else fallback[key]
        base[key] = value.upper()

    base["id"] = str(base.get("id", fallback_id)).strip() or fallback_id
    base["name"] = str(base.get("name", base["id"])).strip() or base["id"]
    for key in FONT_KEYS:
        value = str(base.get(key, fallback[key])).strip()
        base[key] = value or fallback[key]
    base["built_in"] = base["id"] in DEFAULT_THEMES
    return _add_legacy_aliases(base)


def _legacy_theme_was_customized(theme_id: str, value: dict) -> bool:
    expected = LEGACY_BUILTIN_THEMES.get(theme_id)
    if not expected or not isinstance(value, dict):
        return True
    for key, expected_value in expected.items():
        if str(value.get(key, expected_value)).strip() != str(expected_value):
            return True
    return False


def merged_theme_library(saved: dict | None) -> dict[str, dict]:
    result = {key: normalize_theme(value, key) for key, value in DEFAULT_THEMES.items()}
    if not isinstance(saved, dict):
        return result

    for key, value in saved.items():
        if not isinstance(value, dict):
            continue
        key = str(key)
        if key in LEGACY_THEME_ID_MAP:
            if not _legacy_theme_was_customized(key, value):
                continue
            custom_id = f"{key}_custom"
            counter = 2
            while custom_id in result:
                custom_id = f"{key}_custom_{counter}"
                counter += 1
            migrated = dict(value)
            migrated["id"] = custom_id
            migrated["name"] = f"{value.get('name', key)} (Migrated Custom)"
            migrated["built_in"] = False
            result[custom_id] = normalize_theme(migrated, LEGACY_THEME_ID_MAP[key])
            continue

        if key in DEFAULT_THEMES:
            default = DEFAULT_THEMES[key]
            candidate = normalize_theme({**value, "id": key}, key)
            # Preserve previously edited stock palettes without changing the
            # protected originals. Missing newly introduced fields are ignored.
            compared = ("name",) + THEME_COLOR_KEYS + FONT_KEYS
            if any(field in value and candidate[field] != default[field] for field in compared):
                custom_id = f"{key}_custom"
                counter = 2
                while custom_id in result or custom_id in saved:
                    custom_id = f"{key}_custom_{counter}"
                    counter += 1
                candidate.update(id=custom_id, name=f"{candidate['name']} (Custom)", built_in=False)
                result[custom_id] = normalize_theme(candidate, key)
            continue
        result[key] = normalize_theme({**value, "id": key, "built_in": False})
    return result



def migrate_harvest_settings(settings: dict) -> dict:
    """Preserve the previous Harvest palette and references, once per workspace.

    Never mutate caller-owned settings. Full new Harvest profiles identify an
    already upgraded workspace; missing profiles with explicit Harvest references
    belong to the earlier palette and are recovered from its snapshot.
    """
    profiles = settings.get("theme_profiles")
    profiles = profiles if isinstance(profiles, dict) else {}
    saved = profiles.get("harvest")
    assignments = settings.get("theme_assignments")
    assignments = assignments if isinstance(assignments, dict) else {}
    references = [settings.get("active_theme"), *assignments.values()]
    if not isinstance(saved, dict) and not any(canonical_theme_id(v) == "harvest" for v in references):
        return settings
    if isinstance(saved, dict) and all(saved.get(k) == DEFAULT_THEMES["harvest"][k]
                                      for k in ("name",) + THEME_COLOR_KEYS + FONT_KEYS):
        return settings

    previous = normalize_theme({**PREVIOUS_HARVEST, **(saved if isinstance(saved, dict) else {})}, "harvest")
    unchanged = all(previous[k] == PREVIOUS_HARVEST[k]
                    for k in ("name",) + THEME_COLOR_KEYS + FONT_KEYS)
    previous["name"] = "Harvest (Previous)" if unchanged else previous["name"]
    candidate = "harvest_previous"
    counter = 2
    # Reuse an identical preserved copy; never replace an unrelated custom Theme.
    while candidate in profiles:
        existing = profiles[candidate]
        if isinstance(existing, dict) and all(existing.get(k) == previous[k]
                                              for k in ("name",) + THEME_COLOR_KEYS + FONT_KEYS):
            break
        candidate = f"harvest_previous_{counter}"
        counter += 1
    previous.update(id=candidate, built_in=False)
    result = copy.deepcopy(settings)
    result["theme_profiles"] = dict(profiles)
    result["theme_profiles"][candidate] = previous
    result["theme_profiles"]["harvest"] = dict(DEFAULT_THEMES["harvest"])
    if canonical_theme_id(settings.get("active_theme")) == "harvest":
        result["active_theme"] = candidate
    result["theme_assignments"] = {
        role: candidate if canonical_theme_id(theme_id) == "harvest" else theme_id
        for role, theme_id in assignments.items()
    }
    return result


def migrate_theme_settings(settings: dict) -> dict:
    """Preserve Harvest and custom IDs that collide with newly added Themes."""
    result = migrate_harvest_settings(settings)
    for theme_id in ("crimson", "olive_harvest"):
        profiles = result.get("theme_profiles")
        if not isinstance(profiles, dict) or not isinstance(profiles.get(theme_id), dict):
            continue
        saved = profiles[theme_id]
        expected = DEFAULT_THEMES[theme_id]
        if saved.get("built_in") is not False and all(saved.get(k) == expected[k]
                                                       for k in ("name",) + THEME_COLOR_KEYS + FONT_KEYS):
            continue
        result = copy.deepcopy(result)
        profiles = result["theme_profiles"]
        custom_id = f"{theme_id}_custom"
        counter = 2
        while custom_id in profiles:
            custom_id = f"{theme_id}_custom_{counter}"
            counter += 1
        previous = normalize_theme(saved, theme_id)
        previous.update(id=custom_id, built_in=False)
        profiles[custom_id] = previous
        profiles[theme_id] = dict(expected)
        if result.get("active_theme") == theme_id:
            result["active_theme"] = custom_id
        assignments = result.get("theme_assignments")
        if isinstance(assignments, dict):
            result["theme_assignments"] = {role: custom_id if value == theme_id else value
                                           for role, value in assignments.items()}
    return result
