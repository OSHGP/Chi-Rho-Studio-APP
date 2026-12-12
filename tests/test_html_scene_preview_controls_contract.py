from __future__ import annotations

from pathlib import Path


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

assert (
    "# CRS HTML Details 3A: Draft/Baked preview controls"
    in media_details
)

assert '"Draft view"' in media_details
assert "self.draft_view_check = QCheckBox(" in media_details
assert "self.draft_view_check.toggled.connect(" in media_details
assert '"Viewing: Draft"' in media_details
assert '"Viewing: Baked"' in media_details

assert "def _baked_preview_media(self) -> dict | None:" in media_details
assert "self._scene_baked_media_provider" in media_details
assert "if not self.draft_view_check.isChecked():" in media_details
assert "media = baked" in media_details
assert "controls = None" in media_details

assert "self.draft_view_check.setEnabled(has_baked)" in media_details
assert (
    "not has_baked\n"
    "            and not self.draft_view_check.isChecked()"
    in media_details
)

restart = media_details.split(
    "    def _restart_scene_preview(",
    1,
)[1].split(
    "    def _enlarge_scene_preview(",
    1,
)[0]
assert "self._shutdown_live_preview()" in restart
assert "self._build_live_preview()" in restart
assert "self.live_preview_panel.hide()" in restart
assert "Bake" not in restart

enlarge = media_details.split(
    "    def _enlarge_scene_preview(",
    1,
)[1].split(
    "    def _live_preview_state(",
    1,
)[0]
assert "AppearancePreviewPanel(" in enlarge
assert "AspectRatioStageHost(" in enlarge
assert "panel.set_preview_bounds(" in enlarge
assert "self._live_preview_state()" in enlarge
assert "dialog.setModal(False)" in enlarge
assert "dialog.show()" in enlarge
assert "dialog.exec()" not in enlarge
assert "WA_DeleteOnClose" in enlarge
assert 'QKeySequence("F11")' in enlarge
assert 'QKeySequence("Escape")' in enlarge
assert "stage_host.setRatio(" in enlarge
assert "_detached_preview_dialog" in enlarge
assert "_detached_preview_panel" in enlarge
assert "self.live_preview_panel.hide()" in enlarge
assert "live_preview.show()" in enlarge
assert "panel.shutdown()" in enlarge

assert "self.preview_layout.insertWidget(" in media_details
assert "self.scene_preview_toolbar" in media_details

assert "def baked_media_for(" in source
assert '"crs_scene_baked_media_id"' in source
assert 'baked.get("crs_scene_bake")' in source
assert "scene_baked_media_provider=(" in source

appearance = source.split(
    "class AppearancePreviewPanel(QWidget):",
    1,
)[1]
assert "self._preview_minimum_size = QSize(360, 203)" in appearance
assert "self._preview_maximum_size = QSize(480, 270)" in appearance
assert "def set_preview_bounds(" in appearance
assert "self.preview_frame.setMinimumSize(minimum)" in appearance
assert "self.preview_frame.setMaximumSize(maximum)" in appearance
assert "self.preview.setMinimumSize(minimum)" in appearance
assert "self.preview.setMaximumSize(maximum)" in appearance

aspect_host = source.split(
    "class AspectRatioStageHost(QWidget):",
    1,
)[1].split(
    "\nclass ",
    1,
)[0]
assert "def setRatio(self, ratio: float) -> None:" in aspect_host
assert "self._sync_stage_geometry()" in aspect_host

assert "_detached_preview_panel" in media_details
assert "detached_preview.schedule_update()" in media_details

print(
    "CRS HTML Draft/Baked preview controls contract tests passed."
)
