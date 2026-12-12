from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from chi_rho_studio.state import OutputState


def main() -> None:
    # Cloning must never couple later renderer mutations back into live state.
    live = OutputState()
    live.set_context_opacity(47)
    cloned = live.clone()

    cloned.set_context_opacity(82)
    cloned.set_scroll_mode("verse_by_verse")

    assert live.snapshot()["context_opacity"] == 47
    assert live.snapshot()["scroll_mode"] == "continuous"
    assert cloned.snapshot()["context_opacity"] == 82
    assert cloned.snapshot()["scroll_mode"] == "verse_by_verse"

    source = (
        PROJECT_ROOT / "chi_rho_studio" / "main_window.py"
    ).read_text(encoding="utf-8")

    assert "def _render_queue_item_into_state(" in source
    assert "def _queue_thumbnail_renderer_state(" in source

    builder = source.split(
        "    def _render_queue_item_into_state(", 1
    )[1].split(
        "    def _queue_thumbnail_renderer_state(", 1
    )[0]

    assert "target_state.set_scroll_mode(self.scroll_mode)" in builder
    assert "primary_database, _, installation = self._bible_playback_target(" in builder
    assert "installation=installation, cached_only=primary_database is None" in builder
    assert "parallel_database, parallel_key, installation = self._bible_playback_target(" in builder
    assert 'state_item, lookup_source, allow_empty=display_mode == "parallel", installation=installation' in builder
    assert "state_target=target_state" in builder
    assert "target_state.show(" in builder
    assert "if promote_video:" in builder

    thumbnail = source.split(
        "    def _queue_thumbnail_renderer_state(", 1
    )[1].split(
        "    def _show_item_now(", 1
    )[0]

    assert "target_state = self.state.clone()" in thumbnail
    assert "target_state.set_overlay_visible(True)" in thumbnail
    assert 'target_state.set_local_html_preload("")' in thumbnail
    assert 'target_state.set_local_html_memory_block("")' in thumbnail
    assert "self._render_queue_item_into_state(" in thumbnail
    assert "promote_video=False" in thumbnail
    assert "self.state.show(" not in thumbnail

    live_show = source.split(
        "    def _show_item_now(", 1
    )[1].split(
        "    def _scene_component_urls(", 1
    )[0]

    assert "self._render_queue_item_into_state(" in live_show
    assert "promote_video=True" in live_show

    style = source.split(
        "    def _apply_scene_style(", 1
    )[1].split(
        "    def select_queue_item(", 1
    )[0]

    assert "state_target: OutputState | None = None" in style
    assert "target_state = state_target or self.state" in style
    assert "target_state.set_church_theme(theme)" in style
    assert "target_state.set_presentation_theme(" in style
    compact_style = "".join(style.split())
    assert "target_state.set_scene_style(style,background,card,)" in compact_style

    print("Queue thumbnail renderer-state contract tests passed.")


if __name__ == "__main__":
    main()
