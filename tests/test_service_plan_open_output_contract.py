from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from chi_rho_studio.main_window import MainWindow

ROOT = Path(__file__).resolve().parents[1]
source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def function(name: str) -> str:
    marker = f"    def {name}("
    start = source.index(marker)
    end = source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(source)
    return source[start:end]


def test_explicit_open_takes_first_playable_row_or_idle() -> None:
    divider = {"type": "divider"}
    passage = {"type": "bible"}
    hymn = {"type": "hymn"}
    for queue, expected in (
        ([passage, hymn], 0), ([divider, divider, passage, hymn], 2),
        ([], -1), ([divider, divider], -1),
    ):
        window = SimpleNamespace(
            queue=queue, current_queue_index=9, queue_list=Mock(),
            _show_item=Mock(), _set_idle_button=Mock(), _toggle_idle=Mock(),
            _apply_startup_output=Mock(),
        )
        window._playable_queue_index = MainWindow._playable_queue_index.__get__(window)
        window._take_automatic_queue_row = MainWindow._take_automatic_queue_row.__get__(window)
        window._saved_queue_media_issue = MainWindow._saved_queue_media_issue.__get__(window)
        MainWindow._apply_opened_service_plan_output(window)
        assert window.current_queue_index == expected
        window._apply_startup_output.assert_not_called()
        if expected >= 0:
            window.queue_list.setCurrentRow.assert_called_once_with(expected)
            window._show_item.assert_called_once()
            assert window._show_item.call_args.args[0] is queue[expected]
            window._toggle_idle.assert_not_called()
        else:
            window._show_item.assert_not_called()
            window._set_idle_button.assert_called_once_with(True)
            window._toggle_idle.assert_called_once_with(True)


ordinary_open = function(
    "_dispatch_service_plan_open"
)

assert "self._apply_opened_service_plan_output()" in ordinary_open
assert (
    ordinary_open.index(
        "self._refresh_media_library(self._selected_media_id)"
    )
    < ordinary_open.index(
        "self._apply_opened_service_plan_output()"
    )
    < ordinary_open.index(
        "self._save_session()"
    )
)


guest_open = function(
    "_open_guest_service_plan_path"
)

# Full Service and Scripture Only are both explicit Guest opens. Once the
# temporary Guest working queue is assembled, the same output helper runs.
assert guest_open.count(
    "self._apply_opened_service_plan_output()"
) == 1
assert (
    guest_open.index("self._replace_queue_contents(")
    < guest_open.index(
        "self._apply_opened_service_plan_output()"
    )
    < guest_open.index(
        "self._show_foreign_plan_review_notice("
    )
)

if __name__ == "__main__":
    test_explicit_open_takes_first_playable_row_or_idle()
    print("Service Plan explicit-open output contract tests passed.")
