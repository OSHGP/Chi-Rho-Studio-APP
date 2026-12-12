import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


main_window = next(
    node for node in ast.parse(source).body
    if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
)


def function(name: str) -> str:
    node = next(
        node for node in main_window.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    return ast.get_source_segment(source, node)


# Crash recovery cleanup happens before normal runtime rendering starts.
init = function("__init__")
assert "self.media_library = MediaLibrary(" in init
assert "self._cleanup_abandoned_guest_sessions()" in init
assert (
    init.index("self._cleanup_abandoned_guest_sessions()")
    < init.index("self.template_manager = TemplateManager(")
)

cleanup = function("_cleanup_abandoned_guest_sessions")
assert '".guest-session"' not in cleanup or "_guest_sessions_root()" in cleanup
assert "shutil.rmtree(" in cleanup

single_cleanup = function("_remove_guest_session_root")
assert "relative_to(sessions_root)" in single_cleanup
assert "shutil.rmtree(candidate" in single_cleanup


restore = function("_restore_host_session_after_guest")

# Host settings return before queue/startup policy is resolved.
assert "_set_settings(host_settings)" in restore

# Guest Close must not force an intermediate Idle output. Once the Host
# queue/session source is restored, Startup Output owns the first Host output.
assert "_reset_live_outputs_to_idle()" not in restore

# All three Startup & Session branches use the existing CRS policy helpers.
assert "self._session_uses_startup_plan()" in restore
assert "self._load_startup_service_plan_into_session()" in restore
assert "self._session_restores_queue()" in restore
assert "self._replace_queue_contents(host_queue)" in restore
assert "self._clear_startup_session_queue()" in restore

# Startup Output is applied after choosing the Host queue source.
assert "self._apply_startup_output()" in restore

assert (
    restore.index("_set_settings(host_settings)")
    < restore.index("_session_uses_startup_plan()")
)
assert (
    restore.index("_session_uses_startup_plan()")
    < restore.index("_apply_startup_output()")
)

# Release Guest runtime identity before resolving the restored Host output.
# Physical Guest resources remain until after Host output has been selected.
assert (
    restore.rindex("_clear_guest_plan_state()")
    < restore.index("_apply_startup_output()")
)

# Guest identity cleanup has two legitimate paths:
# 1. defensive fallback when the Host snapshot is unavailable;
# 2. normal Guest Close after Host queue/startup policy is resolved.
assert restore.count("self._clear_guest_plan_state()") == 2

fallback_clear = restore.index(
    "self._clear_guest_plan_state()"
)
fallback_return = restore.index(
    "            return"
)
assert fallback_clear < fallback_return

normal_clear = restore.rindex(
    "self._clear_guest_plan_state()"
)
assert (
    restore.index("_clear_startup_session_queue()")
    < normal_clear
    < restore.index("_apply_startup_output()")
)
assert (
    restore.index("_apply_startup_output()")
    < restore.index("QTimer.singleShot(")
)

# Guest identity is released before Host session persistence resumes.
assert "_clear_guest_plan_state()" in restore
assert "self._save_session()" in restore

# Physical Guest resources are retired during Guest Close, not app shutdown.
assert "QTimer.singleShot(" in restore
assert "_remove_guest_session_root(root)" in restore

# No direct _show_item restoration bypasses Startup Output policy.
assert "_show_item(" not in restore

print("Guest session close policy contract tests passed.")
