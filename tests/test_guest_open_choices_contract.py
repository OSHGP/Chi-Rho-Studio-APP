from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def function_source(name: str) -> str:
    tree = ast.parse(SOURCE)
    lines = SOURCE.splitlines()

    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == name
        ):
            return "\n".join(
                lines[node.lineno - 1 : node.end_lineno]
            )

    raise AssertionError(f"Function not found: {name}")


dialog = function_source("_ask_guest_open_options")
caller = function_source("_dispatch_service_plan_open")
guest_open = function_source("_open_guest_service_plan_path")
local_open = function_source(
    "_open_foreign_service_plan_as_local_path"
)

# Foreign open has one ownership choice and one content choice.
assert '"Mode"' in dialog
assert '"Guest"' in dialog
assert '"Open as Local Service"' in dialog
assert '"Full Service"' in dialog
assert '"Scripture Only"' in dialog
assert '"Replace Queue"' in dialog
assert '"Ignore Backgrounds and Cards"' in dialog
assert '"Continue"' in dialog

# Replace Queue is Scripture-only and defaults off.
assert "replace_queue.setChecked(False)" in dialog
assert "replace_queue.setEnabled(False)" in dialog
assert "replace_queue.setEnabled(is_scripture)" in dialog

# Foreign opening always retains Host Scene Appearance.
assert "plan_appearance" not in dialog
assert "local_appearance" not in dialog
assert "guest_scene_appearance" not in dialog
assert "guest_use_plan_appearance" not in SOURCE

# Dispatcher carries the two independent booleans to either ownership path.
assert "replace_queue" in caller
assert "ignore_visuals" in caller
assert "replace_queue=replace_queue" in caller
assert "ignore_visuals=ignore_visuals" in caller
assert "use_plan_appearance" not in caller

# Guest Scripture add builds a temporary Host + Guest working queue.
assert "final_queue = host_queue + guest_queue" in guest_open
assert "assign_new_occurrence_id(item)" in guest_open
assert "preserve_existing_thumbnails=True" in guest_open
assert "self._guest_host_session_snapshot" in guest_open

# Guest visuals are temporary lookup resources only; Host Scene Appearance
# remains authoritative.
assert "self.template_manager.set_guest_root(" in guest_open
assert "self.server.set_guest_components_root(" in guest_open
assert "_apply_full_guest_presentation_context" not in guest_open
assert "_apply_scripture_guest_presentation_context" not in guest_open
assert "_ask_guest_scene_appearance_review" not in guest_open

# Local Scripture add combines with the Host queue, gives imported occurrences
# new IDs, and creates a new unsaved Local Service identity.
assert "final_queue = host_queue + normalized_queue" in local_open
assert "assign_new_occurrence_id(item)" in local_open
assert "self.current_service_plan_path = None" in local_open
assert "self._unsaved_local_service_plan = True" in local_open
assert 'mode == "scripture" and not replace_queue' in local_open

# Full Service Media behavior remains unchanged.
assert 'restore_media=(mode == "full")' in local_open

print("Foreign Service Plan open-choice contract tests passed.")
