from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

selection_panel = MAIN.split("    def _selection_panel(self) -> QWidget:", 1)[1].split("    def _active_selection_type", 1)[0]
sync_actions = MAIN.split("    def _sync_shared_queue_actions(self, row: int | None = None) -> None:", 1)[1].split("    def _default_front_scene_image_selection", 1)[0]
replace_selected = MAIN.split("    def _replace_selected_queue_item(self, item: dict, take_live: bool = False) -> None:", 1)[1].split("    def _queue_label", 1)[0]

assert "self.selection_update_button.setEnabled(True)" in selection_panel
assert "self.selection_update_take_button.setEnabled(True)" in selection_panel
assert "self.selection_update_button.setEnabled(True)" in sync_actions
assert "self.selection_update_take_button.setEnabled(True)" in sync_actions
assert "self.selection_update_button.setEnabled(selected)" not in sync_actions
assert "self.selection_update_take_button.setEnabled(selected)" not in sync_actions
assert "Select a queue item to update first." in replace_selected

print("Queue Actions always-enabled contract tests passed.")
