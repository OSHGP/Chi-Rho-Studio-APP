from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "chi_rho_studio" / "main_window.py"
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def function_source(name: str) -> str:
    for node in ast.walk(TREE):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == name:
                lines = SOURCE.splitlines()
                return "\n".join(
                    lines[node.lineno - 1 : node.end_lineno]
                )
    raise AssertionError(f"Function not found: {name}")


open_dialog = function_source("open_service_plan_dialog")
open_path = function_source("_dispatch_service_plan_open")
confirm = function_source("_confirm_service_plan_change")
startup = function_source("_load_startup_service_plan_into_session")
new_from_template = function_source("new_service_plan_from_template")
local_adopt = function_source("_open_foreign_service_plan_as_local_path")
write_plan = function_source("_write_current_service_plan")
settings_snapshot = function_source("_settings_snapshot")
set_settings = function_source("_set_settings")

# File -> Open must choose a file before resolving the current plan.
assert "_confirm_service_plan_change" not in open_dialog
assert "_dispatch_service_plan_open(Path(selected))" in open_dialog

# Foreign ownership/options are inspected before the save/discard question.
info_pos = open_path.index("read_service_plan_info(path)")
foreign_pos = open_path.index("_ask_guest_open_options()")
confirm_pos = open_path.index(
    '_confirm_service_plan_change(\n                context="open"'
)
assert info_pos < foreign_pos < confirm_pos

# Ordinary unsaved working queues do not require File -> Open Save As.
assert "context == \"open\"" in confirm
assert "_open_requires_save_confirmation()" in confirm

helper = function_source("_open_requires_save_confirmation")
assert "self.current_service_plan_path is not None" in helper
assert "self._unsaved_local_service_plan" in helper

# Loading the configured template establishes a clean baseline.
assert "queue_digest(self.queue)" in startup
assert "queue_digest(self.queue)" in startup
assert "queue_digest(queue)" in new_from_template

# Foreign Local adoption remains explicitly protected until first save.
assert "self._unsaved_local_service_plan = True" in local_adopt
assert "self._unsaved_local_service_plan = False" in write_plan

# The identity survives normal session persistence/restoration.
assert '"unsaved_local_service_plan"' in settings_snapshot
assert '"unsaved_local_service_plan"' in set_settings

print("Service Plan Open lifecycle contract tests passed.")
