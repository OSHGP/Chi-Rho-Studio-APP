from __future__ import annotations

from typing import Any


SCENE_PACKAGE_TYPES = frozenset({"background", "card"})


def localized_scene_component_text(
    translator: Any,
    component: dict,
    field: str = "name",
) -> str:
    """Return localized bundled component metadata without touching imports.

    Bundled Background/Card manifests keep stable canonical IDs and English
    source metadata.  Only their *display* text is localized.  User-installed
    packages always retain the creator-provided manifest text exactly as-is.
    """

    raw = str(component.get(field, "") or "")
    if not component.get("built_in"):
        return raw

    package_type = str(component.get("package_type", "") or "").strip()
    component_id = str(component.get("id", "") or "").strip()
    if package_type not in SCENE_PACKAGE_TYPES or not component_id:
        return raw

    return translator.tr(
        f"builtin_content.{package_type}s.{component_id}.{field}",
        raw,
    )


def localized_theme_name(
    translator: Any,
    theme_id: str,
    theme: dict,
    *,
    canonical_name: str | None = None,
) -> str:
    """Return the localized name for an untouched built-in theme.

    Imported/custom themes are creator-owned and are never translated.  A
    built-in theme can also carry an explicit user name override from older
    versions; when its stored name differs from the canonical built-in name,
    preserve that user-owned name instead of translating it.
    """

    raw = str(theme.get("name", theme_id) or theme_id)
    if not theme.get("built_in"):
        return raw

    canonical = str(canonical_name or raw)
    if canonical_name is not None and raw != canonical:
        return raw

    return translator.tr(f"builtin_content.themes.{theme_id}.name", canonical)
