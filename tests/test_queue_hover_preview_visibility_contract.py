from pathlib import Path
import ast
import json

ROOT = Path(__file__).resolve().parents[1]

MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

OPERATOR = (
    ROOT / "chi_rho_studio" / "operator_controls.py"
).read_text(encoding="utf-8")

SERVICE_PLANS = (
    ROOT / "chi_rho_studio" / "service_plans.py"
).read_text(encoding="utf-8")

EN = json.loads(
    (ROOT / "locales" / "en-US.json").read_text(encoding="utf-8")
)

RU = json.loads(
    (ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8")
)


def method_source(source: str, name: str) -> str:
    tree = ast.parse(source)
    matches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    ]
    assert len(matches) == 1, (name, len(matches))
    node = matches[0]
    lines = source.splitlines()
    return "\n".join(lines[node.lineno - 1 : node.end_lineno])


def test_hover_visibility_is_persisted_application_setting() -> None:
    snapshot = method_source(MAIN, "_settings_snapshot")
    assert '"queue_hover_previews_visible": bool(' in snapshot
    assert (
        'getattr(self, "queue_hover_previews_visible", True)'
        in snapshot
    )

    setter = method_source(MAIN, "_set_settings")
    assert '"queue_hover_previews_visible"' in setter
    assert (
        'getattr(self, "queue_hover_previews_visible", True)'
        in setter
    )


def test_camera_button_controls_only_hover_visibility() -> None:
    setter = method_source(
        MAIN,
        "_set_queue_hover_previews_visible",
    )
    assert (
        "self.queue_hover_previews_visible = bool(visible)"
        in setter
    )
    assert "tooltip.hide()" in setter
    assert "self._refresh_queue_hover_preview_button()" in setter
    assert "self._save_session()" in setter
    assert "queue_previews_enabled" not in setter

    hover = method_source(MAIN, "_queue_hover_preview")
    assert "queue_hover_previews_visible" in hover
    assert "queue_previews_enabled" not in hover
    assert "occurrence_thumbnail_path(" in hover
    assert "QPixmap(str(thumbnail_path))" in hover


def test_thumbnail_generation_remains_master_setting_only() -> None:
    schedule = method_source(MAIN, "_schedule_queue_thumbnail")
    enqueue = method_source(MAIN, "_enqueue_queue_thumbnail")

    assert "queue_previews_enabled" in schedule
    assert "queue_previews_enabled" in enqueue

    assert "queue_hover_previews_visible" not in schedule
    assert "queue_hover_previews_visible" not in enqueue


def test_queue_panel_uses_restored_camera_state() -> None:
    panel = method_source(MAIN, "_queue_panel")

    assert (
        "self.queue_hover_preview_button = QToolButton(panel)"
        in panel
    )
    assert (
        "self.queue_hover_preview_button.setCheckable(True)"
        in panel
    )
    assert (
        'getattr(self, "queue_hover_previews_visible", True)'
        in panel
    )
    assert (
        "self.queue_hover_preview_button.toggled.connect("
        in panel
    )
    assert (
        "self._set_queue_hover_previews_visible"
        in panel
    )

    # Building the UI must not reset the saved preference.
    assert "self.queue_hover_previews_visible = True" not in panel


def test_camera_and_camera_slash_icons_are_supported() -> None:
    refresh = method_source(
        MAIN,
        "_refresh_queue_hover_preview_button",
    )

    assert 'icon_kind = "camera"' in refresh
    assert 'icon_kind = "camera_slash"' in refresh

    assert 'kind in {"camera", "camera_slash"}' in OPERATOR
    assert 'if kind == "camera_slash":' in OPERATOR
    assert (
        "painter.drawLine(QPointF(4, 4), QPointF(20, 20))"
        in OPERATOR
    )


def test_hiding_camera_closes_current_popup() -> None:
    hide = method_source(MAIN, "hide")
    assert "self._popup.hide()" in hide


def test_camera_tooltips_are_localized() -> None:
    assert (
        EN["queue"]["hide_hover_previews"]
        == "Hide hover previews"
    )
    assert (
        EN["queue"]["show_hover_previews"]
        == "Show hover previews"
    )

    assert (
        RU["queue"]["hide_hover_previews"]
        == "Скрыть предпросмотр при наведении"
    )
    assert (
        RU["queue"]["show_hover_previews"]
        == "Показать предпросмотр при наведении"
    )


def test_camera_preference_is_not_service_plan_data() -> None:
    assert "queue_hover_previews_visible" not in SERVICE_PLANS


if __name__ == "__main__":
    test_hover_visibility_is_persisted_application_setting()
    test_camera_button_controls_only_hover_visibility()
    test_thumbnail_generation_remains_master_setting_only()
    test_queue_panel_uses_restored_camera_state()
    test_camera_and_camera_slash_icons_are_supported()
    test_hiding_camera_closes_current_popup()
    test_camera_tooltips_are_localized()
    test_camera_preference_is_not_service_plan_data()

    print("Queue hover preview visibility contract tests passed.")
