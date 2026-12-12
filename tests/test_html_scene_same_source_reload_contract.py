from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.state import OutputState


CEF_SOURCE = (
    PROJECT_ROOT / "chi_rho_studio" / "cef_custom_html.py"
).read_text(encoding="utf-8")


def method_body(source: str, name: str) -> str:
    marker = f"    def {name}("
    start = source.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(source)

    return source[start:end]


def main() -> None:
    # Taking the same HTML source again is still new output content.
    state = OutputState()

    item = {
        "type": "announcement",
        "media_kind": "html",
        "media_url": "/user-assets/theme-test/index.html",
        "html_url": "/user-assets/theme-test/index.html",
    }

    state.show(item)
    first = state.snapshot()

    state.show(item)
    second = state.snapshot()

    assert second["html_url"] == first["html_url"]
    assert (
        second["content_revision"]
        == first["content_revision"] + 1
    )

    # Ordinary same-URL synchronization remains cheap, but callers can
    # explicitly force a fresh navigation for a new content revision.
    show_url = method_body(
        CEF_SOURCE,
        "show_url",
    )

    assert "force_reload: bool = False" in show_url
    assert "and not force_reload" in show_url
    assert 'self.send_command("load " + url)' in show_url

    # The manager remembers which content revision its current Custom HTML
    # document represents.
    assert "self._live_content_revision = -1" in CEF_SOURCE

    sync = method_body(
        CEF_SOURCE,
        "sync_now",
    )

    snapshot_position = sync.find(
        'revision = int(snapshot.get("content_revision", -1))'
    )
    same_source_position = sync.find(
        "if source == self._live_source:"
    )
    revision_change_position = sync.find(
        "revision != self._live_content_revision",
        same_source_position,
    )
    remember_position = sync.find(
        "self._live_content_revision = revision",
        revision_change_position,
    )
    not_ready_position = sync.find(
        "self._custom_visible = False",
        remember_position,
    )
    mirror_position = sync.find(
        "self._publish_output_mirror(ready=False)",
        not_ready_position,
    )
    reload_position = sync.find(
        "force_reload=True",
        mirror_position,
    )

    assert snapshot_position >= 0
    assert same_source_position > snapshot_position
    assert revision_change_position > same_source_position
    assert remember_position > revision_change_position
    assert not_ready_position > remember_position
    assert mirror_position > not_ready_position
    assert reload_position > mirror_position

    # A changed URL also records the revision represented by that document.
    live_source_position = sync.find(
        "self._live_source = source"
    )
    changed_source_revision_position = sync.find(
        "self._live_content_revision = revision",
        live_source_position,
    )

    assert live_source_position >= 0
    assert changed_source_revision_position > live_source_position

    # Marking Custom HTML temporarily not-ready is intentional: the previous
    # pixels may remain on screen, but transition/readiness code must wait for
    # the freshly loaded document's first frame.
    local_ready = method_body(
        CEF_SOURCE,
        "local_target_ready",
    )
    assert "self._custom_visible" in local_ready

    manager_source = CEF_SOURCE.split(
        "class CefCustomHtmlManager", 1
    )[1]
    shutdown = method_body(
        manager_source,
        "shutdown",
    )
    assert "self._live_content_revision = -1" in shutdown

    print(
        "CRS Custom HTML same-source reload contract tests passed."
    )


if __name__ == "__main__":
    main()
