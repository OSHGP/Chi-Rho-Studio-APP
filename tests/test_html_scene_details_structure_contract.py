from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


def write_scene(
    root: Path,
    controls: list[dict],
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    entry = root / "index.html"
    entry.write_text(
        "<!doctype html><title>Structured Details</title>",
        encoding="utf-8",
    )
    (root / CRS_SCENE_MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "schema": CRS_SCENE_SCHEMA,
                "version": CRS_SCENE_VERSION,
                "uses": [],
                "controls": controls,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return entry


controls = [
    {
        "id": "message",
        "type": "multiline",
        "label": "Message",
        "default": "Welcome",
    },
    {
        "type": "group",
        "label": "Animation",
        "controls": [
            {
                "id": "loop",
                "type": "checkbox",
                "label": "Loop",
                "default": True,
            },
            {
                "id": "speed",
                "type": "slider",
                "label": "Speed",
                "min": 1,
                "max": 10,
                "step": 1,
                "default": 4,
            },
        ],
    },
]


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    library = MediaLibrary(root / "library")

    scene_entry = write_scene(
        root / "scene",
        controls,
    )
    scene = library.import_html(
        scene_entry,
        "Structured CRS Scene",
    )

    updated = library.update_html_scene_values(
        scene["id"],
        {
            "message": "Pray for the Smith family.\nService at 2 PM.",
            "loop": False,
            "speed": 7,
        },
    )

    assert updated["crs_scene_values"] == {
        "message": "Pray for the Smith family.\nService at 2 PM.",
        "loop": False,
        "speed": 7,
    }

    reloaded = MediaLibrary(root / "library")
    persisted = reloaded.get(scene["id"])
    assert persisted is not None
    assert persisted["crs_scene_values"] == (
        updated["crs_scene_values"]
    )

    try:
        reloaded.update_html_scene_values(
            scene["id"],
            {
                "message": "Valid",
                "loop": "not a boolean",
                "speed": 5,
            },
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Invalid grouped child value was accepted."
        )

    revised_entry = write_scene(
        root / "revised",
        [
            {
                "id": "message",
                "type": "multiline",
                "label": "Message",
                "default": "",
            }
        ],
    )
    relinked = reloaded.relink(
        scene["id"],
        revised_entry,
    )
    assert relinked["crs_scene_values"] == {
        "message": "Pray for the Smith family.\nService at 2 PM.",
    }


project_root = Path(__file__).resolve().parents[1]
source = (
    project_root
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

media_details = source.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

scene_loader = media_details.split(
    "    def _load_scene_controls(self) -> None:",
    1,
)[1].split(
    "    def _scene_control_values",
    1,
)[0]

assert (
    "# CRS HTML Details 3A: declaration-driven editor layout"
    in scene_loader
)

assert (
    "# Media Details: fixed preview/name/actions with scrollable detail body"
    in media_details
)
assert "name_details = QFormLayout()" in media_details
assert "name_details.addRow(" in media_details
assert "self.details_scroll = QScrollArea(self)" in media_details
assert "self.details_scroll.setWidgetResizable(True)" in media_details
assert (
    "Qt.ScrollBarPolicy.ScrollBarAlwaysOff"
    in media_details
)
assert (
    "Qt.ScrollBarPolicy.ScrollBarAsNeeded"
    in media_details
)
assert "self.details_scroll_layout.addLayout(details)" in media_details
assert "self.details_scroll_layout.addWidget(" in media_details
assert "self.scene_controls_group" in media_details
assert "self.video_group" in media_details
assert "layout.addWidget(self.details_scroll, 1)" in media_details

validation_to_actions = media_details.split(
    '        self.validation_label.setVisible(False)',
    1,
)[1].split(
    '        action_row = QHBoxLayout()',
    1,
)[0]
assert "layout.addStretch(1)" not in validation_to_actions
assert 'control_type == "group"' in scene_loader
assert "group_box = QGroupBox(group_label)" in scene_loader
assert "group_layout = QFormLayout(group_box)" in scene_loader
assert "target_layout.addRow(group_box)" in scene_loader
assert 'control_type in {"multiline", "markdown"}' in scene_loader
assert "editor = QPlainTextEdit()" in scene_loader
assert "editor.setPlainText(" in scene_loader
assert "editor.setMinimumHeight(150)" in scene_loader
assert "editor.setMaximumHeight(200)" in scene_loader
assert "editor.textChanged.connect(" in scene_loader

scene_values = media_details.split(
    "    def _scene_control_values(self) -> dict | None:",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert 'control_type in {"multiline", "markdown"}' in scene_values
assert "editor.toPlainText()" in scene_values

print(
    "CRS HTML scene Details structure contract tests passed."
)
