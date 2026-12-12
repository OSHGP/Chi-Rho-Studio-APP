from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def class_node(source: str, class_name: str) -> ast.ClassDef:
    tree = ast.parse(source)
    matches = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and node.name == class_name
    ]
    assert len(matches) == 1, (class_name, len(matches))
    return matches[0]


def class_source(source: str, class_name: str) -> str:
    node = class_node(source, class_name)
    lines = source.splitlines()
    return "\n".join(lines[node.lineno - 1 : node.end_lineno])


def class_method_source(
    source: str,
    class_name: str,
    method_name: str,
) -> str:
    cls = class_node(source, class_name)
    matches = [
        node
        for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == method_name
    ]
    assert len(matches) == 1, (
        class_name,
        method_name,
        len(matches),
    )
    node = matches[0]
    lines = source.splitlines()
    return "\n".join(lines[node.lineno - 1 : node.end_lineno])


def test_queue_hover_filter_owns_stable_viewport_reference() -> None:
    tooltip = class_source(
        MAIN,
        "_ServiceQueueThumbnailToolTip",
    )

    assert "self._queue_viewport = queue_list.viewport()" in tooltip
    assert (
        "self._queue_viewport.installEventFilter(self)"
        in tooltip
    )
    assert "viewport.removeEventFilter(self)" in tooltip


def test_event_filter_does_not_dereference_queue_for_viewport() -> None:
    event_filter = class_method_source(
        MAIN,
        "_ServiceQueueThumbnailToolTip",
        "eventFilter",
    )

    assert "watched is self._queue_viewport" in event_filter
    assert "self._queue_list.viewport()" not in event_filter


def test_detach_clears_viewport_before_qt_teardown() -> None:
    detach = class_method_source(
        MAIN,
        "_ServiceQueueThumbnailToolTip",
        "detach",
    )

    assert "viewport = self._queue_viewport" in detach
    assert "self._queue_viewport = None" in detach
    assert "viewport.removeEventFilter(self)" in detach
    assert "except RuntimeError:" in detach
    assert "self._popup.hide()" in detach


def test_main_window_detaches_queue_filter_before_widget_destruction() -> None:
    close_event = class_method_source(
        MAIN,
        "MainWindow",
        "closeEvent",
    )

    assert (
        'getattr(self, "_queue_thumbnail_tooltip", None)'
        in close_event
    )
    assert "tooltip.detach()" in close_event
    assert "super().closeEvent(event)" in close_event

    assert (
        close_event.index("tooltip.detach()")
        < close_event.index("super().closeEvent(event)")
    )


if __name__ == "__main__":
    test_queue_hover_filter_owns_stable_viewport_reference()
    test_event_filter_does_not_dereference_queue_for_viewport()
    test_detach_clears_viewport_before_qt_teardown()
    test_main_window_detaches_queue_filter_before_widget_destruction()

    print("Queue hover shutdown contract tests passed.")
