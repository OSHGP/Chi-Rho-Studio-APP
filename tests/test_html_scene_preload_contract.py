from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QProcess


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.cef_custom_html import CefCustomHtmlSession
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.state import OutputState


MAIN_WINDOW_SOURCE = (
    PROJECT_ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

def assert_revision_isolation() -> None:
    # Local Custom HTML preload is deliberately lightweight state.
    # Preparing a future document must not look like taking new content live.
    state = OutputState()
    initial = state.snapshot()

    preload_url = "/user-assets/items/baked-scene/index.html"
    state.set_local_html_preload(f"  {preload_url}  ")
    prepared = state.snapshot()

    assert prepared["local_html_preload_url"] == preload_url
    assert (
        prepared["local_html_preload_revision"]
        == initial["local_html_preload_revision"] + 1
    )
    assert prepared["revision"] == initial["revision"] + 1
    assert (
        prepared["content_revision"]
        == initial["content_revision"]
    )

    # Publishing the same preload twice is a no-op.
    state.set_local_html_preload(preload_url)
    unchanged = state.snapshot()

    assert (
        unchanged["local_html_preload_revision"]
        == prepared["local_html_preload_revision"]
    )
    assert unchanged["revision"] == prepared["revision"]
    assert (
        unchanged["content_revision"]
        == prepared["content_revision"]
    )

    # Clearing preparation is also revision-only.
    state.set_local_html_preload("")
    cleared = state.snapshot()

    assert cleared["local_html_preload_url"] == ""
    assert (
        cleared["local_html_preload_revision"]
        == prepared["local_html_preload_revision"] + 1
    )
    assert cleared["revision"] == prepared["revision"] + 1
    assert (
        cleared["content_revision"]
        == prepared["content_revision"]
    )

def html_item(title, directory):
    url = f"/user-assets/items/{directory}/index.html"
    return {
        "type": "media", "reference": title, "media_kind": "html",
        "media_url": url, "html_url": url,
    }


def assert_preload_selection() -> None:
    bible = {"type": "bible", "reference": "Bible"}
    divider = {"type": "divider"}
    first = html_item("First", "baked-first")
    second = html_item("Second", "baked-second")
    state = OutputState()
    state.show(bible)
    tracker = SimpleNamespace(last_retired_source="", log_preload=Mock())
    window = SimpleNamespace(
        state=state, queue=[bible, divider, first, divider, second],
        current_queue_index=0, _html_preload_tracker=tracker,
        _resolve_queue_media=Mock(side_effect=lambda item: item),
        _saved_queue_media_issue=lambda item: "",
    )
    window._playable_queue_index = MainWindow._playable_queue_index.__get__(window)
    window._local_html_preload_url_for_item = MainWindow._local_html_preload_url_for_item.__get__(window)

    def refresh(selected_row=None):
        MainWindow._refresh_local_html_preload(window, selected_row)
        return state.snapshot()["local_html_preload_url"]

    # Use the resolved URL and prepare only the next playable occurrence.
    resolved_url = "/user-assets/items/relocated-first/index.html"
    window._resolve_queue_media.side_effect = None
    window._resolve_queue_media.return_value = dict(first, html_url="", media_url=resolved_url)
    assert refresh() == resolved_url
    window._resolve_queue_media.assert_called_once_with(first)
    window._resolve_queue_media.reset_mock()
    window._resolve_queue_media.side_effect = lambda item: item

    assert refresh(4) == second["html_url"]
    window._resolve_queue_media.assert_called_once_with(second)
    window._resolve_queue_media.reset_mock()
    window.queue[2] = {"type": "hymn", "reference": "Hymn"}
    assert refresh() == ""
    window._resolve_queue_media.assert_not_called()

    window.queue[2] = first
    tracker.last_retired_source = first["html_url"]
    assert refresh() == ""
    assert "recently-retired-auto" in tracker.log_preload.call_args.args[0]
    assert refresh(2) == first["html_url"]
    # Explicitly selecting the live row defers to the next playable row.
    tracker.last_retired_source = ""
    assert refresh(0) == first["html_url"]

    # During a live HTML take clear the old hint before any candidate
    # resolution, including when a different HTML row is selected.
    state.show(dict(first, type="announcement"))
    before = state.snapshot()
    window._resolve_queue_media.reset_mock()
    assert refresh(4) == ""
    window._resolve_queue_media.assert_not_called()
    assert state.snapshot()["content_revision"] == before["content_revision"]
    assert state.snapshot()["local_html_preload_revision"] == before["local_html_preload_revision"] + 1

    # The resolver accepts legacy Announcement rows and returns no hint for
    # non-HTML Media or if the ordinary Media resolver cannot resolve the item.
    assert window._local_html_preload_url_for_item(dict(first, type="announcement")) == first["html_url"]
    assert window._local_html_preload_url_for_item(dict(first, media_kind="image")) == ""
    window._resolve_queue_media.side_effect = ValueError("unavailable")
    assert window._local_html_preload_url_for_item(first) == ""


def assert_take_precedes_preload() -> None:
    state = OutputState()
    bible = {"type": "bible", "reference": "Bible"}
    first = html_item("First", "baked-first")
    second = html_item("Second", "baked-second")
    state.show(bible)
    events = []
    queue_list = SimpleNamespace(row=0)
    queue_list.currentRow = lambda: queue_list.row
    window = SimpleNamespace(
        state=state, queue=[bible, {"type": "divider"}, first, {"type": "divider"}, second],
        queue_list=queue_list, current_queue_index=0,
        _cancel_quick_recall_for_manual_queue_take=Mock(), _refresh_queue_labels=Mock(),
        _saved_queue_media_issue=lambda item: "",
        _save_session=Mock(),
    )
    window._playable_queue_index = MainWindow._playable_queue_index.__get__(window)
    window._queue_repair_row = MainWindow._queue_repair_row.__get__(window)
    window._allow_saved_queue_take = MainWindow._allow_saved_queue_take.__get__(window)

    def select(index):
        assert window._suppress_queue_selection_html_preload
        queue_list.row = index
        events.append(("select", index))

    def show(item):
        events.append(("show", item["reference"]))
        state.show(item)

    queue_list.setCurrentRow = select
    window._show_item = show
    window._refresh_local_html_preload = lambda: events.append(("preload", state.snapshot()["reference"]))

    MainWindow.take_next(window)
    assert events == [("select", 2), ("show", "First"), ("preload", "First")]
    events.clear()
    MainWindow.previous_item(window)
    assert events == [("select", 0), ("show", "Bible"), ("preload", "Bible")]
    events.clear()
    queue_list.row = 4
    MainWindow.show_selected_queue_item(window)
    assert events == [("show", "Second"), ("preload", "Second")]


def assert_cef_command_sequence() -> None:
    # Drive the Python protocol with a running-process stand-in and a real
    # temporary package root. No CEF subprocess or network request is used.
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        package = root / "items" / "baked-scene"
        package.mkdir(parents=True)
        (package / "index.html").write_text("<p>Local HTML</p>", encoding="utf-8")
        source = "/user-assets/items/baked-scene/index.html"
        destination = "http://127.0.0.1:8765" + source

        for package_only, load_command in (
            (True, f"load-package {package.as_uri()} {destination}"),
            (False, f"load {destination}"),
        ):
            process = SimpleNamespace(
                state=lambda: QProcess.ProcessState.Running, readAllStandardOutput=Mock(),
            )
            logs = SimpleNamespace(emit=Mock())
            session = SimpleNamespace(
                _shutdown_started=False, package_only=package_only, media_root=root,
                resolve_url=lambda _value: destination, available=lambda: True,
                process=process, _closing_generation=False, _parked=False,
                _current_url="/old", _audio_muted=True, _audio_volume=0,
                _stdout_pending=b"", _generation=1, session_name="test",
                _handle_private_stdout_line=lambda _line: False, logMessage=logs,
            )
            commands = []

            def send(command):
                if command == "hide" or command.startswith("load"):
                    assert session._suppress_frames
                    assert session._reveal_after_load
                if command == "show":
                    assert not session._suppress_frames
                    assert not session._reveal_after_load
                commands.append(command)

            session.send_command = send
            assert CefCustomHtmlSession.show_url(session, source)
            assert commands == ["focus 0", "hide", load_command]

            def deliver(line):
                process.readAllStandardOutput.return_value = line.encode("utf-8") + b"\n"
                CefCustomHtmlSession._read_stdout(session)

            deliver("[CEF OSR] LOAD_END url=about:blank")
            assert commands == ["focus 0", "hide", load_command]
            assert session._reveal_after_load
            assert session._suppress_frames
            deliver(f"[CEF OSR] LOAD_END url={destination}")
            assert commands == ["focus 0", "hide", load_command, "mute 1", "volume 0", "show"]
            assert not session._reveal_after_load
            assert not session._suppress_frames


def main() -> None:
    assert_revision_isolation()
    assert_preload_selection()
    assert_take_precedes_preload()
    assert_cef_command_sequence()
    # Queue selection can publish a hint without taking the item live.
    assert "self._refresh_local_html_preload(int(row))" in MAIN_WINDOW_SOURCE
    print("CRS HTML scene preload/reveal contract tests passed.")


if __name__ == "__main__":
    main()
