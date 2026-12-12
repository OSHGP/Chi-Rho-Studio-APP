from pathlib import Path


SOURCE = Path("chi_rho_studio/main_window.py").read_text(
    encoding="utf-8"
)


def section(start: str, end: str) -> str:
    begin = SOURCE.index(start)
    finish = SOURCE.index(end, begin)
    return SOURCE[begin:finish]


assert "self._output_content_pending = False" in SOURCE

pending = section(
    "    def _refresh_output_pending_notice(self) -> None:",
    "    def _main_window_state_snapshot(",
)

assert "self._output_settings_pending" in pending
assert "self._output_content_pending" in pending
assert "or self._output_content_pending" in pending
assert "def _set_output_content_pending" in pending
assert '"_active_settings_dialog"' in pending
assert "is None" in pending
assert "def _html_scene_bake_published" in pending

published = section(
    "    def _html_scene_bake_published(",
    "    def _refresh_pending_output_settings(",
)

assert '"announcement"' in published
assert '"html"' in published
assert '"_guest_media"' in published
assert '"media_id"' in published
assert "self.media_library.source_url" in published
assert "snapshot.get(\"html_url\")" in published
assert "self._set_output_content_pending(True)" in published

refresh = section(
    "    def _refresh_pending_output_settings(",
    "    def _apply_pending_output_settings_for_next_slide(",
)

assert "or self._output_content_pending" in refresh
assert "if self._output_settings_pending:" in refresh
assert "self._render_queue_item_into_state(" in refresh
assert "self._set_output_content_pending(False)" in refresh

show_item = section(
    "    def _show_item(self, item: dict) -> None:",
    "    def _show_item_now(",
)

assert "self._apply_pending_output_settings_for_next_slide()" in show_item
assert "self._set_output_content_pending(False)" in show_item
assert (
    show_item.index("self._set_output_content_pending(False)")
    < show_item.index("item_snapshot = copy.deepcopy(dict(item))")
)

settings_details = section(
    "        def bake_current(",
    "        initial = payload_for(state[\"index\"])",
)

assert '"_html_scene_bake_published"' in settings_details
assert "notify_bake(baked_id)" in settings_details
assert (
    settings_details.index("baked_id = str(")
    < settings_details.index("notify_bake(baked_id)")
)

print("CRS HTML live Re-Bake pending-output contract tests passed.")
