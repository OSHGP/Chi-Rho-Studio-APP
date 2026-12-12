import ast
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

en = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(encoding="utf-8")
)
ru = json.loads(
    (ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8")
)

# Template editing is an explicit mode, separate from which template is
# assigned in application settings.
assert "self.template_edit_path: Path | None = None" in source
assert "def _is_editing_template(self) -> bool:" in source
assert "return self.template_edit_path is not None" in source

# Existing header position is reused.
assert "self.service_mode_label = self.template_edit_label" in source
assert "def _refresh_service_mode_indicator(self) -> None:" in source
assert "if self._is_editing_template():" in source

# Dedicated top-level Template menu.
assert 'tr("menu.template", "Template")' in source
assert 'tr("menu.edit", "Edit")' not in source
assert 'tr("service_plans.new_template", "New…")' in source
assert 'tr("service_plans.edit_template", "Edit…")' in source
assert 'tr("service_plans.close_template", "Close")' in source
assert 'tr("service_plans.assign_template", "Assign…")' in source

# File returns to ordinary Service Plan open.
assert 'tr("service_plans.open", "Open Service Plan…")' in source
assert 'tr("service_plans.open_menu", "Open")' not in source

# New Template creates a real .chirho and immediately enters edit mode.
assert "def new_service_plan_template(self) -> None:" in source
new_body = source.split(
    "def new_service_plan_template",
    1,
)[1].split(
    "def edit_service_plan_template",
    1,
)[0]
assert "QFileDialog.getSaveFileName(" in new_body
assert 'target.with_suffix(".chirho")' in new_body
assert "self.template_edit_path = target" in new_body
assert "self.save_current_service_plan()" in new_body

# Edit Template can open any .chirho.
assert "def edit_service_plan_template(self) -> None:" in source
edit_body = source.split(
    "def edit_service_plan_template",
    1,
)[1].split(
    "def close_service_plan_template",
    1,
)[0]
assert "QFileDialog.getOpenFileName(" in edit_body
assert "template_edit=True" in edit_body

# Close confirms the edit, then uses the shared queue cleanup.
assert "def close_service_plan_template(self) -> bool:" in source
close_body = source.split(
    "def close_service_plan_template",
    1,
)[1].split(
    "def assign_service_plan_template",
    1,
)[0]
assert "self._confirm_service_plan_change()" in close_body
assert (
    close_body.index("self._confirm_service_plan_change()")
    < close_body.index("self._clear_queue_contents()")
)

# Assign simply opens the existing application setting.
assign_body = source.split(
    "def assign_service_plan_template",
    1,
)[1].split(
    "def new_service_plan_from_template",
    1,
)[0]
assert "self._open_settings_at(" in assign_body
assert '"settings.navigation.startup_session"' in assign_body
assert '"Startup & Session"' in assign_body

# Ordinary open and Template open are explicitly distinct.
assert "template_edit: bool = False" in source
assert "self.template_edit_path = path if template_edit else None" in source

# Save As follows the new template path.
assert 'if self.template_edit_path is not None:' in source
assert (
    "self.template_edit_path = Path(result['path']).expanduser().resolve()"
) in ast.unparse(ast.parse(source))

# Template edit identity is available for an intentional application restart.
assert '"template_edit_plan": (' in source
assert "restored_template_edit_path: Path | None = None" in source

assert en["menu"]["template"] == "Template"
assert en["service_plans"]["new_template"] == "New…"
assert en["service_plans"]["edit_template"] == "Edit…"
assert en["service_plans"]["close_template"] == "Close"
assert en["service_plans"]["assign_template"] == "Assign…"

assert ru["menu"]["template"] == "Шаблон"
assert ru["service_plans"]["new_template"] == "Создать…"
assert ru["service_plans"]["edit_template"] == "Редактировать…"
assert ru["service_plans"]["close_template"] == "Закрыть"
assert ru["service_plans"]["assign_template"] == "Назначить…"

print("Template menu contract tests passed.")
