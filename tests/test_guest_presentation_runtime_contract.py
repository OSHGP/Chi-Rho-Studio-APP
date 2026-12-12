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


guest = function_source("_open_guest_service_plan_path")
restore = function_source("_restore_host_session_after_guest")

# Guest opening no longer overlays presentation.json or Scene Appearance onto
# this workspace. Host Settings remain authoritative throughout Guest mode.
assert "_set_settings(" not in guest
assert 'result.get("presentation"' not in guest
assert "_apply_full_guest_presentation_context" not in guest
assert "_apply_scripture_guest_presentation_context" not in guest
assert "_ask_guest_scene_appearance_review" not in guest

for obsolete in (
    "_ask_guest_scene_appearance_review",
    "_apply_full_guest_presentation_context",
    "_apply_scripture_guest_presentation_context",
):
    assert f"def {obsolete}(" not in SOURCE

# Temporary Guest Card/Background packages may still be mounted so exact
# queue-occurrence visual IDs can resolve without installing them permanently.
assert "self.template_manager.set_guest_root(" in guest
assert "self.server.set_guest_components_root(" in guest
assert "ignore_visuals" in guest

# The old Guest-local-appearance bypass used to suppress queue visual
# overrides. That state flag/path must no longer exist.
assert "guest_use_plan_appearance" not in SOURCE

# Guest Close still restores the protected Host Settings after releasing the
# temporary Guest visual mount.
assert "self.template_manager.set_guest_root(None)" in restore
assert "self.server.set_guest_components_root(None)" in restore
assert "_set_settings(host_settings)" in restore

assert (
    restore.index(
        "self.template_manager.set_guest_root(None)"
    )
    < restore.index(
        "_set_settings(host_settings)"
    )
)

print("Guest Host-appearance runtime contract tests passed.")
