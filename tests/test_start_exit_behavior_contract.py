from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

page_start = source.index("        self.session_queue_group = QGroupBox(")
page_end = source.index("    def _browse_startup_service_plan", page_start)
page = source[page_start:page_end]

assert '"Start / Exit behavior"' in page
assert '"Restore previous queue / Ask to save on exit"' in page
assert '"Start with empty queue / Ask to save on exit"' in page
assert '"Restore previous queue / Don’t ask on exit"' in page
assert '"Start session with template / Ask to save on exit"' in page
assert '"Start session with template / Don’t ask on exit"' in page
assert "session_separator" in page

policy = source.split("def _session_prompts_on_exit_or_restart", 1)[1].split(
    "def _update_window_title", 1
)[0]
assert 'if context == "restart":' in policy
assert "return False" in policy

load = source.split("def _load_session", 1)[1].split("def _set_combo_data", 1)[0]
assert load.index("if resume_session_once:") < load.index("elif self._session_uses_startup_plan():")
resume = load.split("if resume_session_once:", 1)[1].split(
    "elif self._session_uses_startup_plan():", 1
)[0]
assert "_restore_queue_from_session_payload(payload)" in resume
assert "_clear_startup_session_queue()" not in resume

en = json.loads((ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
ru = json.loads((ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8"))
for locale in (en, ru):
    general = locale["settings"]["general"]
    assert general["session_queue_behavior"]
    assert general["session_restore_prompt"]
    assert general["session_empty_prompt"]
    assert general["session_restore_quiet"]
    assert general["session_plan_prompt"]
    assert general["session_plan_quiet"]

startup_error = source.split(
    "def _show_startup_service_plan_error", 1
)[1].split(
    "def _load_startup_service_plan_into_session", 1
)[0]
assert '"Open Startup Settings"' in startup_error
assert "QMessageBox.ButtonRole.ActionRole" in startup_error
assert "self.assign_service_plan_template()" in startup_error

startup_load = source.split(
    "def _load_startup_service_plan_into_session", 1
)[1].split(
    "def _clear_startup_session_queue", 1
)[0]
assert startup_load.count("_show_startup_service_plan_error(message)") == 2

for locale in (en, ru):
    assert locale["service_plans"]["open_startup_settings"]

print("Start / Exit behavior contract tests passed.")
