from pathlib import Path
import ast
import json

ROOT = Path(__file__).resolve().parents[1]

MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

TEMPLATE = (
    ROOT / "chi_rho_studio" / "template_manager.py"
).read_text(encoding="utf-8")

EN = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(encoding="utf-8")
)
RU = json.loads(
    (ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8")
)


def method_source(source: str, name: str) -> str:
    tree = ast.parse(source)
    matches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert len(matches) == 1, (name, len(matches))
    node = matches[0]
    lines = source.splitlines()
    return "\n".join(lines[node.lineno - 1 : node.end_lineno])


def test_library_rows_all_have_enable_checkbox() -> None:
    refresh = method_source(
        MAIN,
        "_refresh_settings_scene_packages",
    )

    start = refresh.index("enable_item = QTableWidgetItem()")
    end = refresh.index("table.setItem(row, 3, enable_item)")
    enable_block = refresh[start:end]

    assert "Qt.ItemFlag.ItemIsUserCheckable" in enable_block
    assert 'enable_item.setText("—")' not in enable_block
    assert "if is_image:" not in enable_block


def test_table_uses_unified_enable_api() -> None:
    changed = method_source(
        MAIN,
        "_settings_scene_package_table_item_changed",
    )

    for package_type in (
        "background",
        "card",
        "background_image",
        "card_image",
    ):
        assert f'"{package_type}"' in changed

    assert "update_component_enabled(" in changed
    assert "update_scene_image(" not in changed


def test_enabled_filter_does_not_exclude_packages() -> None:
    assert (
        'if package_type not in {"background_image", "card_image"}:'
        not in MAIN
    )
    assert 'if not bool(component.get("enabled", True)):' in MAIN


def test_tooltip_describes_visuals() -> None:
    english = EN["settings"]["templates"]["enable_tooltip"]
    russian = RU["settings"]["templates"]["enable_tooltip"]

    assert "visuals" in english
    assert "images" not in english.casefold()
    assert "случайного" in russian.casefold()


def test_manager_has_unified_enable_api() -> None:
    enabled = method_source(TEMPLATE, "update_component_enabled")

    assert "PACKAGE_TYPES | IMAGE_LIBRARY_TYPES" in enabled
    assert "self.update_scene_image(" in enabled
    assert 'entry["enabled"] = bool(enabled)' in enabled


if __name__ == "__main__":
    test_library_rows_all_have_enable_checkbox()
    test_table_uses_unified_enable_api()
    test_enabled_filter_does_not_exclude_packages()
    test_tooltip_describes_visuals()
    test_manager_has_unified_enable_api()

    print("Scene Visual eligibility UI contract tests passed.")
