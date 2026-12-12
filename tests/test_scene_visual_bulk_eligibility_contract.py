from pathlib import Path
import ast
import json

ROOT = Path(__file__).resolve().parents[1]

MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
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
        if isinstance(node, ast.FunctionDef)
        and node.name == name
    ]
    assert len(matches) == 1, (name, len(matches))

    node = matches[0]
    lines = source.splitlines()

    return "\n".join(
        lines[node.lineno - 1 : node.end_lineno]
    )


def test_bulk_commands_are_buttons_not_filter_actions() -> None:
    assert "scene_package_enable_all_button" in MAIN
    assert "scene_package_disable_all_button" in MAIN
    assert "scene_package_enable_only_visible_button" in MAIN

    assert "scene_package_enable_visible_action" not in MAIN
    assert "scene_package_disable_visible_action" not in MAIN
    assert "scene_package_enable_only_visible_action" not in MAIN


def test_button_groups_have_fixed_gap() -> None:
    assert "actions.addWidget(self.scene_package_remove_button)" in MAIN
    assert "actions.addSpacing(18)" in MAIN
    assert "actions.addWidget(self.scene_package_enable_all_button)" in MAIN
    assert "actions.addWidget(self.scene_package_disable_all_button)" in MAIN
    assert "self.scene_package_enable_only_visible_button" in MAIN


def test_builtin_legend_has_separate_row() -> None:
    legend = MAIN.index("legend_row = QHBoxLayout()")
    action = MAIN.index("actions = QHBoxLayout()", legend)

    assert legend < action
    assert "legend_row.addStretch(1)" in MAIN[legend:action]
    assert "layout.addLayout(legend_row)" in MAIN[legend:action]


def test_enable_all_uses_complete_visual_library() -> None:
    source = method_source(
        MAIN,
        "_settings_scene_package_all_keys",
    )

    assert 'for role in ("background", "card"):' in source
    assert "list_scene_visuals(role)" in source


def test_enable_disable_all_ignore_filter() -> None:
    source = method_source(
        MAIN,
        "_settings_scene_package_set_all_enabled",
    )

    assert "_settings_scene_package_all_keys()" in source
    assert "_settings_scene_package_visible_keys()" not in source


def test_enable_only_visible_replaces_pool() -> None:
    source = method_source(
        MAIN,
        "_settings_scene_package_enable_only_visible",
    )

    assert "_settings_scene_package_visible_keys()" in source
    assert "_settings_scene_package_all_keys()" in source
    assert "key in visible_set" in source


def test_empty_visible_filter_is_safe() -> None:
    source = method_source(
        MAIN,
        "_settings_scene_package_enable_only_visible",
    )

    assert "if not visible_keys:" in source


def test_select_checkboxes_are_preserved() -> None:
    source = method_source(
        MAIN,
        "_settings_scene_package_apply_enabled",
    )

    assert "_checked_settings_scene_package_keys()" in source
    assert "checked_keys=checked_keys" in source


def test_labels() -> None:
    en = EN["settings"]["templates"]
    ru = RU["settings"]["templates"]

    assert en["enable_all"] == "Enable All"
    assert en["disable_all"] == "Disable All"
    assert en["enable_only_visible"] == "Enable Only Visible"

    assert "enable_visible" not in en
    assert "disable_visible" not in en

    assert ru["enable_all"]
    assert ru["disable_all"]
    assert ru["enable_only_visible"]


if __name__ == "__main__":
    test_bulk_commands_are_buttons_not_filter_actions()
    test_button_groups_have_fixed_gap()
    test_builtin_legend_has_separate_row()
    test_enable_all_uses_complete_visual_library()
    test_enable_disable_all_ignore_filter()
    test_enable_only_visible_replaces_pool()
    test_empty_visible_filter_is_safe()
    test_select_checkboxes_are_preserved()
    test_labels()

    print("Scene Visual bulk eligibility contract tests passed.")
