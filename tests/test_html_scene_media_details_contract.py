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
    *,
    controls: list[dict] | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    entry = root / "index.html"
    entry.write_text(
        "<!doctype html><title>Scene controls test</title>",
        encoding="utf-8",
    )
    manifest = {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": [
            "church.name",
        ],
        "controls": list(controls or []),
    }
    (root / CRS_SCENE_MANIFEST_FILENAME).write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return entry


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    library = MediaLibrary(root / "library")

    entry = write_scene(
        root / "scene",
        controls=[
            {
                "id": "headline",
                "type": "text",
                "label": "Headline",
                "default": "Welcome",
            },
            {
                "id": "show_phone",
                "type": "checkbox",
                "label": "Show phone",
                "default": True,
            },
            {
                "id": "layout",
                "type": "choice",
                "label": "Layout",
                "options": [
                    "Classic",
                    "Minimal",
                ],
                "default": "Minimal",
            },
            {
                "id": "opacity",
                "type": "slider",
                "label": "Opacity",
                "min": 0,
                "max": 1,
                "step": 0.1,
                "default": 0.8,
            },
            {
                "id": "obsolete",
                "type": "text",
                "label": "Obsolete",
                "default": "Old default",
            },
        ],
    )

    scene = library.import_html(
        entry,
        "CRS Scene Controls",
    )

    assert "crs_scene_values" not in scene

    updated = library.update_html_scene_values(
        scene["id"],
        {
            "headline": "Sunday Worship",
            "show_phone": False,
            "layout": "Classic",
            "opacity": 0.6,
            "obsolete": "Keep until manifest changes",
        },
    )

    assert updated["crs_scene_values"] == {
        "headline": "Sunday Worship",
        "show_phone": False,
        "layout": "Classic",
        "opacity": 0.6,
        "obsolete": "Keep until manifest changes",
    }

    reloaded = MediaLibrary(root / "library")
    assert (
        reloaded.get(scene["id"])["crs_scene_values"]
        == updated["crs_scene_values"]
    )

    # Missing values use UI-level/default fallback semantics without
    # altering the normalized manifest itself.
    fallback_updated = reloaded.update_html_scene_values(
        scene["id"],
        {},
    )
    assert fallback_updated["crs_scene_values"] == {
        "headline": "Welcome",
        "show_phone": True,
        "layout": "Minimal",
        "opacity": 0.8,
        "obsolete": "Old default",
    }

    # Persist values that will be checked against a revised manifest.
    reloaded.update_html_scene_values(
        scene["id"],
        {
            "headline": "Still valid",
            "show_phone": True,
            "layout": "Classic",
            "opacity": 0.6,
            "obsolete": "Must be removed",
        },
    )

    revised_entry = write_scene(
        root / "revised",
        controls=[
            {
                "id": "headline",
                "type": "text",
                "default": "New headline",
            },
            {
                "id": "show_phone",
                "type": "checkbox",
                "default": False,
            },
            {
                "id": "layout",
                "type": "choice",
                "options": [
                    "Minimal",
                    "Modern",
                ],
                "default": "Modern",
            },
            {
                "id": "opacity",
                "type": "slider",
                "min": 0.7,
                "max": 1,
                "step": 0.1,
                "default": 0.9,
            },
        ],
    )

    relinked = reloaded.relink(
        scene["id"],
        revised_entry,
    )

    # Values that remain valid survive. Removed controls and values that
    # no longer satisfy the current manifest are discarded.
    assert relinked["crs_scene_values"] == {
        "headline": "Still valid",
        "show_phone": True,
    }

    # Valid scene values survive packaged HTML metadata restoration.
    packaged_entry = write_scene(
        root / "packaged-scene",
        controls=[
            {
                "id": "headline",
                "type": "text",
                "default": "Welcome",
            },
            {
                "id": "opacity",
                "type": "slider",
                "min": 0,
                "max": 1,
                "step": 0.1,
                "default": 0.8,
            },
        ],
    )

    restored = reloaded.import_packaged_html(
        packaged_entry,
        metadata={
            "title": "Packaged Scene",
            "crs_scene_values": {
                "headline": "Portable value",
                "opacity": 0.5,
            },
        },
        preferred_id="packaged-scene-values",
        title="Packaged Scene",
    )

    assert restored["crs_scene_values"] == {
        "headline": "Portable value",
        "opacity": 0.5,
    }

    # Unknown control IDs are never persisted.
    try:
        reloaded.update_html_scene_values(
            scene["id"],
            {
                "mystery": "value",
            },
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Unknown scene control value was accepted."
        )

    # Declared choices remain constrained to the manifest.
    try:
        reloaded.update_html_scene_values(
            scene["id"],
            {
                "layout": "Unknown",
            },
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Unknown scene choice was accepted."
        )

    # Ordinary Custom HTML has no scene-control persistence surface.
    plain_root = root / "plain"
    plain_root.mkdir()
    plain_entry = plain_root / "index.html"
    plain_entry.write_text(
        "<!doctype html><title>Plain HTML</title>",
        encoding="utf-8",
    )
    plain = reloaded.import_html(
        plain_entry,
        "Plain HTML",
    )

    try:
        reloaded.update_html_scene_values(
            plain["id"],
            {
                "headline": "Should not save",
            },
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Plain HTML accepted CRS scene-control values."
        )


project_root = Path(__file__).resolve().parents[1]
source = (
    project_root / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

media_details = (
    source.split(
        "class MediaDetailsDialog(QDialog):",
        1,
    )[1].split(
        "class ScenePackageDetailsDialog",
        1,
    )[0]
)

scene_loader = (
    media_details.split(
        "    def _load_scene_controls(self) -> None:",
        1,
    )[1].split(
        "    def _scene_control_values",
        1,
    )[0]
)

assert 'manifest.get("controls", [])' in scene_loader
assert '"uses"' not in scene_loader

assert "editor = QLineEdit()" in scene_loader
assert "editor = QCheckBox()" in scene_loader
assert "editor = QComboBox()" in scene_loader
assert "editor = QDoubleSpinBox()" in scene_loader

assert (
    "self.scene_controls_group.setVisible("
    in scene_loader
)

assert '"scene_control_values": (' in media_details
assert "self._scene_control_values()" in media_details

assert "library.update_html_scene_values(" in source

# Prev/Next saves scene controls just like Save, without invoking Bake.
assert "self.values(include_scene_controls=False)" not in media_details
assert "include_scene_controls: bool = True" in media_details
assert (
    "if include_scene_controls\n"
    "                else None"
    in media_details
)


# HTML Media Details reuses the isolated Settings CEF preview. Ordinary HTML
# and CRS-aware HTML share this preview. CRS-aware HTML additionally receives
# draft scene state without saving the Media record.
assert "preview_server=None" in media_details
assert (
    "preview_cef_manager: CefCustomHtmlManager | None = None"
    in media_details
)
assert (
    "preview_state_provider: Callable[[dict, dict | None], dict] | None = None"
    in media_details
)
assert "self.preview_container = QWidget(self)" in media_details
assert "self._shutdown_live_preview()" in media_details
assert 'self.media.get("kind") != "html"' in media_details
assert "panel = AppearancePreviewPanel(" in media_details
assert "compact=True" in media_details
assert "panel.shutdown()" in media_details
assert "QTimer.singleShot(0, panel._ensure_preview)" in media_details

settings_media_details = (
    source.split(
        "    def _settings_show_media_details(",
        1,
    )[1].split(
        "    def _prompt_media_import_name(",
        1,
    )[0]
)

assert (
    "def details_preview_state(\n"
    "            media: dict,\n"
    "            scene_control_values: dict | None,"
    in settings_media_details
)
assert (
    'self.scene_style_editors.get("announcement")'
    in settings_media_details
)
assert (
    "self._draft_theme_for_html_scene_media("
    in settings_media_details
)
assert '"content_type": "announcement"' in settings_media_details
assert '"media_kind": kind' in settings_media_details
assert (
    '"html_url": media_url if kind == "html" else ""'
    in settings_media_details
)
assert "preview_server=preview_server" in settings_media_details
assert "preview_cef_manager=preview_cef_manager" in settings_media_details
assert (
    "preview_state_provider=details_preview_state"
    in settings_media_details
)



# B3: Media Details draft scene state is preview-only. Current editor values
# are supplied to the Settings-side provider without mutating the Media record.
assert (
    "self._scene_control_values(),"
    in media_details
)
assert "def _schedule_scene_preview_update" in media_details
assert "panel.schedule_update()" in media_details
assert "editor.textChanged.connect(" in scene_loader
assert "editor.toggled.connect(" in scene_loader
assert "editor.currentIndexChanged.connect(" in scene_loader
assert "editor.valueChanged.connect(" in scene_loader

# Only CRS-aware HTML receives the B1 scene-state protocol.
assert 'manifest = media.get("crs_scene_manifest")' in settings_media_details
assert (
    'if kind == "html" and isinstance(manifest, dict):'
    in settings_media_details
)
assert "resolve_html_scene_control_values(" in settings_media_details
assert "resolve_html_scene_church_uses(" in settings_media_details
assert "resolve_html_scene_theme_uses(" in settings_media_details
assert 'preview_state["crs_scene_state"]' in settings_media_details
assert "build_html_scene_state(" in settings_media_details

# CID-aware control projection is owned by MediaDetailsDialog so Draft/Baked
# and Host/Guest boundaries can be enforced before Settings builds scene state.
assert (
    'self.scene_preview_reference_validation_label = QLabel("")'
    in media_details
)
assert (
    "def _set_scene_preview_reference_errors("
    in media_details
)

live_preview_state = media_details.split(
    "    def _live_preview_state(self) -> dict:",
    1,
)[1].split(
    "    def _build_live_preview(",
    1,
)[0]

assert (
    "resolve_html_scene_control_church_identity_references_for_preview("
    in live_preview_state
)
assert "self._scene_church_identity_provider" in live_preview_state
assert "controls is not None" in live_preview_state
assert "self.draft_view_check.isChecked()" in live_preview_state
assert "_set_scene_preview_reference_errors(" in live_preview_state

# Baked view replaces controls with None before CID projection, so a stale
# editable token cannot alter or break the fixed baked artifact preview.
baked_gate = live_preview_state.find(
    "if not self.draft_view_check.isChecked():"
)
controls_none = live_preview_state.find(
    "controls = None",
    baked_gate,
)
cid_projection = live_preview_state.find(
    "resolve_html_scene_control_church_identity_references_for_preview("
)

assert baked_gate >= 0
assert controls_none > baked_gate
assert cid_projection > controls_none

# Settings still supplies the current Church Identity draft for passive uses.
assert (
    "church_identity = (\n"
    "                    self._draft_church_identity_for_html_scene_preview()\n"
    "                )"
    in settings_media_details
)
assert (
    "resolve_html_scene_church_uses(\n"
    "                    manifest,\n"
    "                    church_identity,"
    in settings_media_details
)

# Draft Church Identity is read from the current Settings widgets, not from
# persisted MainWindow settings. A newly selected logo is converted to a data
# URL for preview rather than installed into /user-assets/.
assert "def _draft_church_identity_for_html_scene_preview" in source
assert "self.church_identity_name_entry.text()" in source
assert "self.church_identity_address_entry.toPlainText()" in source
assert "self.church_identity_phone_entry.text()" in source
assert "self.church_identity_bible_verse_entry.toPlainText()" in source
assert "self.church_identity_saying_entry.text()" in source
assert "def _church_identity_preview_logo_url" in source
assert '"data:{mime_type};base64,{encoded}"' in source
assert "_install_church_logo(" not in settings_media_details

# Media Details resolves the current per-scene Theme selection. crs:media and
# HTML-owned presets ultimately use the current Settings draft Media Scene Theme,
# while crs:<theme_id> resolves that specific Host Theme without changing Settings.
assert (
    "self._draft_theme_for_html_scene_media("
    in settings_media_details
)

print(
    "HTML scene Media Details contract tests passed."
)
