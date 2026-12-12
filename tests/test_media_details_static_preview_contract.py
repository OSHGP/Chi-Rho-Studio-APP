from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


details_start = SOURCE.index(
    "class MediaDetailsDialog(QDialog):"
)
details_end = SOURCE.index(
    "class ScenePackageDetailsDialog",
    details_start,
)
details = SOURCE[
    details_start:details_end
]


# Image and Video Details share one persistent static preview surface.
assert "self.static_preview_label = QLabel(" in details
assert "self.static_preview_label.setFixedSize(" in details
assert "480," in details
assert "270," in details
assert (
    "Qt.AlignmentFlag.AlignHCenter"
    in details
)

# Navigation payloads carry the preview path through load_media().
assert "preview_path: str = """ in details
assert "preview_path=preview_path" in details
assert "self._load_static_preview(" in details


static_start = details.index(
    "    def _load_static_preview("
)
static_end = details.index(
    "    def _shutdown_live_preview(",
    static_start,
)
static_preview = details[
    static_start:static_end
]

assert (
    'kind not in {"image", "video"}'
    in static_preview
)
assert "Path(" in static_preview
assert "QPixmap(str(source))" in static_preview
assert (
    "Qt.AspectRatioMode.KeepAspectRatio"
    in static_preview
)
assert (
    "Qt.TransformationMode.SmoothTransformation"
    in static_preview
)
assert "label.setVisible(True)" in static_preview


# Ordinary Image/Video previewing does not create another renderer.
live_start = details.index(
    "    def _build_live_preview("
)
live_end = details.index(
    "    def _church_identity_reference_menu_items(",
    live_start,
)
live_preview = details[
    live_start:live_end
]

assert (
    'if self.media.get("kind") != "html":'
    in live_preview
)
assert (
    "not self.static_preview_label.isHidden()"
    in live_preview
)
assert (
    "self.static_preview_label.isVisible()"
    not in live_preview
)
assert (
    "self.scene_preview_toolbar.setVisible(False)"
    in live_preview
)

# Existing HTML behavior remains isolated to the live Settings preview.
assert (
    "AppearancePreviewPanel("
    in live_preview
)
assert (
    "self.static_preview_label.setVisible(False)"
    in live_preview
)


settings_start = SOURCE.index(
    "    def _settings_show_media_details("
)
settings_end = SOURCE.index(
    "    def _prompt_media_import_name(",
    settings_start,
)
settings_details = SOURCE[
    settings_start:settings_end
]

# Reuse the established Settings Media preview source:
# Image -> managed image; Video -> persistent generated thumbnail.
assert (
    "self._settings_media_hover_preview_path("
    in settings_details
)
assert '"preview_path": preview_path' in settings_details


print(
    "Media Details static preview contract tests passed."
)
