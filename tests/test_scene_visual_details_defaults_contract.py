from __future__ import annotations

import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

MAIN = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

TM = (
    ROOT
    / "chi_rho_studio"
    / "template_manager.py"
).read_text(encoding="utf-8")


def class_source(source: str, class_name: str) -> str:
    tree = ast.parse(source)
    lines = source.splitlines()

    matches = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name == class_name
    ]

    assert len(matches) == 1
    node = matches[0]

    return "\n".join(
        lines[node.lineno - 1 : node.end_lineno]
    )


def method_source(
    source: str,
    class_name: str,
    method_name: str,
) -> str:
    tree = ast.parse(source)
    lines = source.splitlines()

    for node in tree.body:
        if (
            not isinstance(node, ast.ClassDef)
            or node.name != class_name
        ):
            continue

        for child in node.body:
            if (
                isinstance(child, ast.FunctionDef)
                and child.name == method_name
            ):
                return "\n".join(
                    lines[
                        child.lineno - 1 :
                        child.end_lineno
                    ]
                )

    raise AssertionError(
        f"Missing {class_name}.{method_name}"
    )


dialog = class_source(
    MAIN,
    "ScenePackageDetailsDialog",
)

save_path = method_source(
    MAIN,
    "SettingsDialog",
    "_settings_show_scene_package_details",
)

assert "self.enabled_check = QCheckBox()" in dialog
assert "self._build_visual_defaults(body_layout)" in dialog
assert "def _build_visual_defaults(" in dialog
assert "def _refresh_visual_default_directions(" in dialog
assert "def _refresh_visual_default_controls(" in dialog
assert '"visual_defaults": visual_defaults' in dialog

# Capability-controlled Visual-default controls.
assert 'capabilities.get("animation")' in dialog
assert 'capabilities.get("reduced_motion")' in dialog
assert 'capabilities.get("intensity")' in dialog
assert 'capabilities.get("angle")' in dialog
assert 'capabilities.get("speed")' in dialog
assert 'capabilities.get("travel")' in dialog

# Enable is no longer limited to editable images.
assert (
    "if is_image:\n"
    "            if self.editable:\n"
    "                self.enabled_check"
    not in dialog
)

assert "update_component_enabled(" in save_path
assert "update_component_visual_defaults(" in save_path
assert "if metadata_editable and (" in save_path

# Enable must be saved separately from creator metadata.
metadata_start = save_path.find(
    "update_component_metadata("
)
metadata_end = save_path.find(
    "elif keywords_changed:"
)

assert metadata_start >= 0
assert metadata_end > metadata_start

metadata_call = save_path[
    metadata_start:metadata_end
]

assert "enabled=" not in metadata_call

assert "def update_component_visual_defaults(" in TM

en = json.loads(
    (
        ROOT / "locales" / "en-US.json"
    ).read_text(encoding="utf-8")
)
ru = json.loads(
    (
        ROOT / "locales" / "ru-RU.json"
    ).read_text(encoding="utf-8")
)

assert (
    en["settings"]["templates"]["visual_defaults"]
    == "Visual Defaults"
)
assert (
    ru["settings"]["templates"]["visual_defaults"]
    == "Настройки визуала"
)

print(
    "Scene Visual Details defaults contract tests passed."
)
