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
reader = function_source("_read_service_plan_in_background")
guest = function_source("_open_guest_service_plan_path")

# Foreign-plan choice is ownership + content, not Plan-vs-Host appearance.
assert '"Guest"' in dialog
assert '"Open as Local Service"' in dialog
assert '"Full Service"' in dialog
assert '"Scripture Only"' in dialog
assert '"Replace Queue"' in dialog
assert '"Ignore Backgrounds and Cards"' in dialog

assert "plan_appearance" not in dialog
assert "local_appearance" not in dialog
assert "guest_use_plan_appearance" not in SOURCE

# Portable loading still permits an isolated Media target.
assert "restore_media: bool = True" in reader
assert "worker_media_library" in reader
assert "media_library=worker_media_library" in reader

# Guest Full Service restores Media; Scripture Only does not.
assert 'restore_media=(mode == "full")' in guest
assert 'if mode == "scripture" and item_type != "bible":' in guest
assert 'item["_guest_media"] = True' in guest

# Host session state is captured before the temporary Guest service becomes
# active. Guest Close restores that protected Host state.
result_ok = guest.index("if result is None:")
capture = guest.index(
    "_capture_host_session_for_guest()",
    result_ok,
)
guest_identity = guest.index(
    "self.guest_service_plan_path = path",
    capture,
)
assert result_ok < capture < guest_identity

# Scripture defaults to adding Guest Bible occurrences to a temporary copy of
# the protected Host queue. Replace Queue selects the Bible-only alternative.
assert "final_queue = host_queue + guest_queue" in guest
assert 'mode == "scripture" and not replace_queue' in guest
assert "assign_new_occurrence_id(item)" in guest

# The superseded Guest presentation takeover/review path is gone.
for obsolete in (
    "_ask_guest_scene_appearance_review",
    "_apply_full_guest_presentation_context",
    "_apply_scripture_guest_presentation_context",
):
    assert f"def {obsolete}(" not in SOURCE
    assert obsolete not in guest

print("Guest foreign-plan runtime choice contract tests passed.")
