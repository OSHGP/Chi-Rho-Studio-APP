from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    PROJECT_ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


def method_body(name: str) -> str:
    marker = f"    def {name}("
    start = SOURCE.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = SOURCE.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(SOURCE)

    return SOURCE[start:end]


media_details = SOURCE.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

scene_loader = method_body(
    "_load_scene_controls"
)

menu_items = method_body(
    "_church_identity_reference_menu_items"
)

show_details = method_body(
    "_settings_show_media_details"
)

scene_values = method_body(
    "_scene_control_values"
)


# CRS has native token-aware editors for single- and multi-line controls.
assert "class _ChurchIdentityLineEdit(QLineEdit):" in SOURCE
assert (
    "class _ChurchIdentityPlainTextEdit(QPlainTextEdit):"
    in SOURCE
)
assert SOURCE.count('event.text() == "{"') >= 2
assert "_church_identity_reference_menu_choice(" in SOURCE
assert "QMenu(parent)" in SOURCE
assert "action.setData(str(token))" in SOURCE
assert "selected.data()" in SOURCE


# The editor receives Church Identity only through a read-only provider.
assert (
    "scene_church_identity_provider: "
    "Callable[[], dict] | None = None"
    in media_details
)
assert (
    "self._scene_church_identity_provider = ("
    in media_details
)


# Menu contents are generated from the current provider each time.
assert "church_identity_reference_candidates(" in menu_items
assert "provider()" in menu_items
assert 'candidate.get("token"' in menu_items
assert 'candidate.get("link_id"' not in menu_items
assert '"link_name"' in menu_items
assert '"link_url"' in menu_items
assert '"link_qr"' in menu_items
assert '"address_line"' in menu_items


# Only manifest controls that explicitly opt in receive the special editor.
assert 'control.get("church_identity") is True' in scene_loader
assert "_ChurchIdentityLineEdit(" in scene_loader
assert "_ChurchIdentityPlainTextEdit(" in scene_loader
assert "editor = QLineEdit()" in scene_loader
assert "editor = QPlainTextEdit()" in scene_loader


# Host Settings supplies its current unsaved Church Identity draft.
# Guest Media Details receives no provider and therefore no Host references.
assert (
    "scene_church_identity_provider=("
    in show_details
)
assert (
    "self._draft_church_identity_for_html_scene_preview"
    in show_details
)
assert 'if source_key == "host"' in show_details
assert "else None" in show_details


# Stored control values remain ordinary raw strings.
assert 'values[control_id] = editor.text()' in scene_values
assert "editor.toPlainText()" in scene_values


# This checkpoint is insertion only. Preview/Bake resolution is deliberately
# left for the next contract.
assert "resolve_church_identity_references" not in SOURCE


print(
    "CRS HTML Church Identity control UI contract tests passed."
)
