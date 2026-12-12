from __future__ import annotations

import tempfile
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.builtin_content_i18n import (
    localized_scene_component_text,
    localized_theme_name,
)
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.theme_data import DEFAULT_THEMES


def main() -> None:
    translator = TranslationManager(PROJECT_ROOT / "locales", "ru-RU")

    with tempfile.TemporaryDirectory() as temporary:
        manager = TemplateManager(
            Path(temporary) / "installed",
            PROJECT_ROOT / "chi_rho_studio" / "component_packages" / "bundled",
        )
        single_color = manager.get_background("single_color")
        assert single_color["id"] == "single_color"
        assert single_color["name"] == "Single Color"
        assert localized_scene_component_text(translator, single_color) == "Один цвет"
        assert localized_scene_component_text(
            translator, single_color, "description"
        ) == "Встроенный одноцветный фон Chi Rho Studio."

    imported = {
        "package_type": "background",
        "id": "creator_sunday_blue",
        "name": "Sunday Blue",
        "description": "Creator wording stays untouched.",
        "built_in": False,
    }
    assert localized_scene_component_text(translator, imported) == "Sunday Blue"
    assert localized_scene_component_text(
        translator, imported, "description"
    ) == "Creator wording stays untouched."

    sanctuary = dict(DEFAULT_THEMES["sanctuary"])
    assert localized_theme_name(
        translator,
        "sanctuary",
        sanctuary,
        canonical_name=DEFAULT_THEMES["sanctuary"]["name"],
    ) == "Святилище"

    renamed = dict(sanctuary)
    renamed["name"] = "Sunday Blue"
    assert localized_theme_name(
        translator,
        "sanctuary",
        renamed,
        canonical_name=DEFAULT_THEMES["sanctuary"]["name"],
    ) == "Sunday Blue"

    custom_theme = {
        "id": "creator_theme",
        "name": "Creator Theme",
        "built_in": False,
    }
    assert localized_theme_name(
        translator,
        "creator_theme",
        custom_theme,
    ) == "Creator Theme"

    print("Built-in content localization tests passed.")


if __name__ == "__main__":
    main()
