from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def method(class_name: str, method_name: str) -> str:
    tree = ast.parse(SOURCE)
    lines = SOURCE.splitlines()

    for node in tree.body:
        if (
            isinstance(node, ast.ClassDef)
            and node.name == class_name
        ):
            for child in node.body:
                if (
                    isinstance(
                        child,
                        (ast.FunctionDef, ast.AsyncFunctionDef),
                    )
                    and child.name == method_name
                ):
                    return "\n".join(
                        lines[
                            child.lineno - 1:
                            child.end_lineno
                        ]
                    )

    raise AssertionError(
        f"{class_name}.{method_name} not found"
    )


info_button = method("_InfoToolButton", "__init__")
info_click = method(
    "_InfoToolButton",
    "_show_help_tooltip",
)
info_event = method("_InfoToolButton", "event")

panel = method("MainWindow", "_queue_panel")
show_notice = method(
    "MainWindow",
    "_show_foreign_plan_review_notice",
)
shared_notice = method("MainWindow", "_show_queue_review_notice")
clear_notice = method(
    "MainWindow",
    "_clear_foreign_plan_review_notice",
)
selection = method(
    "MainWindow",
    "_queue_selection_changed",
)
local_open = method(
    "MainWindow",
    "_open_foreign_service_plan_as_local_path",
)
guest_open = method(
    "MainWindow",
    "_open_guest_service_plan_path",
)

# Reuse the established CRS click-to-tooltip control.
assert "self.clicked.connect(self._show_help_tooltip)" in info_button
assert "QToolTip.showText(" in info_click
assert "QEvent.Type.ToolTip" in info_event

# Queue Review uses that same control, not a custom painted eye.
assert (
    "self.foreign_plan_review_button = _InfoToolButton(panel)"
    in panel
)
assert "Qt.ToolButtonStyle.ToolButtonTextOnly" in panel
assert 'setText("ⓘ")' in panel
assert 'color: #e5484d;' in panel
assert "QPainterPath()" not in panel
assert 'QColor("#e5484d")' not in panel

# It sits beside Service Queue, before the heading stretch.
assert (
    panel.index("heading_row.addWidget(heading)")
    < panel.index(
        "self.foreign_plan_review_button = _InfoToolButton(panel)"
    )
    < panel.index("heading_row.addStretch(1)")
)

# Review content remains translated and is stored as the button tooltip.
assert "service_plans.foreign_review_notice" in show_notice
assert (
    "service_plans.foreign_review_backgrounds"
    in show_notice
)
assert (
    "service_plans.foreign_review_cards"
    in show_notice
)
assert "self._show_queue_review_notice(self._foreign_plan_review_details)" in show_notice
assert "button.setToolTip(details)" in shared_notice
assert "button.setAccessibleDescription(details)" in shared_notice
assert "button.setVisible(True)" in shared_notice

# No review QMessageBox remains.
assert "_show_foreign_plan_review_details" not in SOURCE
assert "QMessageBox.information(" not in show_notice

# Merely selecting/highlighting a queue row does not retire Queue Review.
assert (
    "_clear_foreign_plan_review_notice()"
    not in selection
)

# Actually taking content to Preview retires the red info indicator.
show_item = method(
    "MainWindow",
    "_show_item",
)
assert (
    "_clear_foreign_plan_review_notice()"
    in show_item
)
assert 'button.setToolTip("")' in clear_notice
assert 'button.setAccessibleDescription("")' in clear_notice
assert "button.setVisible(False)" in clear_notice

# Programmatic first-item activation occurs before the indicator is shown.
assert (
    local_open.index(
        "_apply_opened_service_plan_output()"
    )
    < local_open.index(
        "_show_foreign_plan_review_notice("
    )
)
assert (
    guest_open.index(
        "_apply_opened_service_plan_output()"
    )
    < guest_open.index(
        "_show_foreign_plan_review_notice("
    )
)

# All visible review text remains translatable.
for locale_name in (
    "en-US.json",
    "ru-RU.json",
):
    locale = json.loads(
        (
            ROOT
            / "locales"
            / locale_name
        ).read_text(encoding="utf-8")
    )
    plans = locale["service_plans"]

    for key in (
        "foreign_review_notice",
        "queue_review_title",
        "foreign_review_backgrounds",
        "foreign_review_cards",
    ):
        assert plans[key]

print(
    "Foreign Service Plan queue-review info-button contract tests passed."
)
