from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MAIN_PATH = ROOT / "chi_rho_studio" / "main_window.py"
EN_PATH = ROOT / "locales" / "en-US.json"
RU_PATH = ROOT / "locales" / "ru-RU.json"

source = MAIN_PATH.read_text(
    encoding="utf-8"
)

assert "from .workspace_storage import (" in source
assert "WorkspaceStorageCleanupError," in source
assert "apply_workspace_cleanup_plan," in source
assert "audit_workspace_storage," in source


general_start = source.index(
    'tr("settings.navigation.general", "General")'
)
libraries_start = source.index(
    'tr("settings.navigation.content_libraries", "Content Libraries")',
    general_start,
)
general_navigation = source[
    general_start:libraries_start
]

assert (
    'tr("settings.navigation.maintenance", "Maintenance")'
    in general_navigation
)
assert "self._maintenance_page()" in general_navigation
assert (
    general_navigation.index(
        'tr("settings.navigation.workspace", "Workspace")'
    )
    < general_navigation.index(
        'tr("settings.navigation.maintenance", "Maintenance")'
    )
    < general_navigation.index(
        'tr("settings.navigation.service_queue", "Service Queue")'
    )
)


page_start = source.index(
    "    def _maintenance_page(self) -> QWidget:"
)
workspace_start = source.index(
    "    def _workspace_page(self) -> QWidget:",
    page_start,
)
maintenance_source = source[
    page_start:workspace_start
]

required_ui = (
    "storage_audit_scan_button",
    "storage_cleanup_button",
    "storage_cleanup_plan",
    "self._cleanup_workspace_storage",
    "storage_audit_registered_media",
    "storage_audit_unregistered_media",
    "storage_audit_queue_media",
    "storage_audit_orphan_media",
    "storage_audit_referenced_assets",
    "storage_audit_unused_assets",
    "storage_audit_current_cef",
    "storage_audit_other_cef",
    "storage_audit_candidate_unused",
    "storage_audit_warning_label",
    "self._scan_workspace_storage",
)

for required in required_ui:
    assert required in maintenance_source, required


scan_start = maintenance_source.index(
    "    def _scan_workspace_storage(self) -> None:"
)
scan_source = maintenance_source[
    scan_start:
]

assert "audit_workspace_storage(" in scan_source
assert "self.workspace.paths.root" in scan_source
assert "self.storage_cleanup_plan = None" in scan_source
assert "report.cleanup_plan" in scan_source
assert "cleanup_button.setEnabled(False)" in scan_source
assert "cleanup_ready = (" in scan_source
assert "report.cleanup_plan.total_candidate_bytes > 0" in scan_source
assert "cleanup_button.setEnabled(" in scan_source
assert "queue_items=live_queue" in scan_source
assert (
    "live_output_snapshot=live_output_snapshot"
    in scan_source
)
assert (
    "pending_output_item=pending_output_item"
    in scan_source
)
assert (
    "runtime_state_complete=runtime_state_complete"
    in scan_source
)
assert "copy.deepcopy" in scan_source

# Host live queue is preferred during normal operation.
assert "not self.guest_mode" in scan_source
assert 'getattr(\n                    parent,\n                    "queue",' in scan_source

# Guest mode deliberately leaves live Host runtime state unavailable.
# Persisted Host queue/detached ownership remains readable, while orphan
# classification fails closed until Host runtime state is active again.
assert "live_queue = None" in scan_source
assert "live_output_snapshot = None" in scan_source
assert "pending_output_item = None" in scan_source
assert "runtime_state_complete = False" in scan_source
assert '"state",' in scan_source
assert '"_pending_internal_output_item",' in scan_source

# Maintenance delegates destructive work to the validated workspace
# storage primitive. No direct filesystem deletion belongs here.
for forbidden in (
    "unlink(",
    "rmtree(",
    "delete_files=True",
    "shutil.rmtree",
):
    assert forbidden not in maintenance_source, forbidden


cleanup_start = maintenance_source.index(
    "    def _cleanup_workspace_storage(self) -> None:"
)
cleanup_source = maintenance_source[
    cleanup_start:
]

assert "QMessageBox.question(" in cleanup_source
assert "QMessageBox.StandardButton.No" in cleanup_source
assert "apply_workspace_cleanup_plan(" in cleanup_source
assert "queue_items=live_queue" in cleanup_source
assert (
    "live_output_snapshot=("
    in cleanup_source
)
assert (
    "pending_output_item=("
    in cleanup_source
)
assert "runtime_state_complete=True" in cleanup_source
assert "not self.guest_mode" in cleanup_source
assert "self._scan_workspace_storage()" in cleanup_source
assert '".cef_runtime"' not in cleanup_source

en = json.loads(
    EN_PATH.read_text(
        encoding="utf-8"
    )
)
ru = json.loads(
    RU_PATH.read_text(
        encoding="utf-8"
    )
)

required_locale_keys = {
    "storage_audit",
    "storage_audit_note",
    "scan_workspace",
    "clean_up",
    "cleanup_title",
    "cleanup_confirm",
    "cleaning",
    "cleanup_failed",
    "cleanup_complete",
    "not_scanned",
    "scanning",
    "complete",
    "complete_with_warnings",
    "failed",
    "media_library",
    "registered_media",
    "unregistered_media",
    "current_queue_referenced",
    "orphan_candidates",
    "html_assets",
    "referenced_assets",
    "unused_asset_candidates",
    "cef_runtime",
    "current_process",
    "other_process_data",
    "cef_note",
    "summary",
    "potentially_reclaimable",
    "read_only_note",
    "warning_summary",
    "count_size",
}

for payload in (en, ru):
    settings = payload["settings"]

    assert (
        settings["navigation"]["maintenance"]
    )

    maintenance = settings["maintenance"]

    assert (
        set(maintenance)
        == required_locale_keys
    )

    assert "{error}" in maintenance["failed"]
    assert "{error}" in maintenance["cleanup_failed"]
    assert "{media_count}" in maintenance["cleanup_confirm"]
    assert "{asset_count}" in maintenance["cleanup_confirm"]
    assert "{size}" in maintenance["cleanup_confirm"]
    assert (
        "{warnings}"
        in maintenance["warning_summary"]
    )
    assert (
        "{count}"
        in maintenance["count_size"]
    )
    assert (
        "{size}"
        in maintenance["count_size"]
    )


print(
    "Workspace storage Maintenance UI "
    "contract tests passed."
)
