from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

main = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

templates = (
    ROOT / "chi_rho_studio" / "template_manager.py"
).read_text(encoding="utf-8")

service_plans = (
    ROOT / "chi_rho_studio" / "service_plans.py"
).read_text(encoding="utf-8")


local_open = main.split(
    "def _open_foreign_service_plan_as_local_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

compact = "".join(local_open.split())

# Local adoption is Host-owned, not a second Guest lifecycle.
assert "self._clear_guest_plan_state()" in local_open
assert (
    "self.template_manager.set_guest_root(None)"
    in local_open
)
assert (
    "self.server.set_guest_components_root(None)"
    in local_open
)

# Full Service restores normal Host Media; Scripture Only does not.
assert 'restore_media=(mode == "full")' in local_open

# Foreign Hymn numeric IDs must never bind to an unrelated Host hymn.
# Local opening delegates this to semantic packaged-Hymn adoption.
assert "self._adopt_local_packaged_hymns(" in local_open

hymn_adoption = service_plans.split(
    "def adopt_packaged_hymns_for_local",
    1,
)[1].split(
    "\ndef ",
    1,
)[0]

# Required packaged Hymns are identity-checked, reused/installed, and every
# queue occurrence is remapped to the resulting Host Hymn ID. Missing or
# unresolved packaged resources fail instead of falling through to a foreign
# numeric ID.
assert "hymn_identity_fingerprint" in hymn_adoption
assert "referenced_assets" in hymn_adoption
assert (
    "One or more Hymn resources required by this Service Plan"
    in hymn_adoption
)
assert (
    "Required packaged Hymn was not adopted:"
    in hymn_adoption
)
assert 'item["hymn_id"] = int(target_id)' in hymn_adoption
assert 'item.pop("_hymn_source", None)' in hymn_adoption

# Local mode may extract/adopt only queue-required portable visuals.
assert "required_visual_ids" in local_open
assert (
    "self.template_manager"
    ".adopt_portable_visual_root"
    in compact
)

# Ignoring visuals removes exact foreign occurrence choices.
for field in (
    "scene_card_id",
    "scene_card_image_id",
    "scene_background_id",
    "scene_background_image_id",
):
    assert field in local_open

# Source appearance is never installed/applied as Host defaults.
assert (
    "_apply_full_guest_presentation_context"
    not in local_open
)
assert (
    "_apply_scripture_guest_presentation_context"
    not in local_open
)

# The adopted result is a brand-new ordinary dirty Host service.
assert "self.current_service_plan_path = None" in local_open
assert "self.template_edit_path = None" in local_open
assert 'self._saved_plan_queue_digest = ""' in local_open
assert "self._save_session()" in local_open

# Source-workspace thumbnails are not trusted in Local mode.
assert "thumbnail_data=None" in compact
assert "delete_occurrence_thumbnail(" in local_open
assert "self._schedule_queue_thumbnail(item)" in compact

# The normal explicitly-opened-plan output helper is retained.
assert (
    "self._apply_opened_service_plan_output()"
    in local_open
)

# TemplateManager owns permanent portable-visual adoption.
assert "def adopt_portable_visual_root" in templates
assert "required_ids" in templates
assert "guest_component_metadata.json" in templates
assert "image_library.json" in templates
assert "self.install(" in templates
assert "self.import_scene_image(" in templates
assert "image_id_override" in templates

adopt = templates.split(
    "def adopt_portable_visual_root",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

# Existing local/bundled IDs win. Adoption must never replace them.
assert "local_component_exists" in adopt
assert "replace=True" not in adopt
assert "Existing Host image IDs remain authoritative." in adopt
assert '"conflicts": conflicts' in adopt
assert "Kept existing local" not in adopt

# Newly installed visuals invalidate/rebuild selector thumbnails.
assert "adopted_visual_count" in local_open
assert "invalidate_visual_thumbnail_cache(" in local_open
assert "_initialize_scene_visual_thumbnail_cache" in local_open

# Visual collisions are informational: Local adoption collects them for the
# non-modal foreign-plan review notice instead of creating a warning popup.
assert "local_visual_conflict" not in local_open
assert "visual_conflicts" in local_open
assert "_show_foreign_plan_review_notice(" in local_open

print("Local Service Plan adoption contract tests passed.")
