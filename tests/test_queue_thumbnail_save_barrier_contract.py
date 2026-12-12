from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

cef = (ROOT / "chi_rho_studio" / "cef_custom_html.py").read_text(
    encoding="utf-8"
)
main = (ROOT / "chi_rho_studio" / "main_window.py").read_text(
    encoding="utf-8"
)


def function(source: str, name: str) -> str:
    marker = f"    def {name}("
    start = source.index(marker)
    end = source.find("\n    def ", start + len(marker))
    if end < 0:
        end = len(source)
    return source[start:end]


renderer_idle = function(cef, "is_idle")
assert "self._active is None" in renderer_idle
assert "not self._pending" in renderer_idle

manager_idle = function(cef, "queue_thumbnails_idle")
assert "self.queue_thumbnail_renderer.is_idle()" in manager_idle

waiter = function(main, "_wait_for_queue_thumbnail_jobs")
assert "QEventLoop(self)" in waiter
assert "QTimer(loop)" in waiter
assert "queue_thumbnails_idle" in waiter
assert "poll.setInterval(25)" in waiter
assert "timeout_ms" in waiter
assert "loop.exec()" in waiter

writer = function(main, "_write_current_service_plan")
assert "self._wait_for_queue_thumbnail_jobs()" in writer
assert "queue_snapshot = copy.deepcopy(self.queue)" in writer
assert (
    writer.index("self._wait_for_queue_thumbnail_jobs()")
    < writer.index("queue_snapshot = copy.deepcopy(self.queue)")
)
assert (
    writer.index("self._wait_for_queue_thumbnail_jobs()")
    < writer.index("write_service_plan(")
)

print("Queue thumbnail Save barrier contract tests passed.")
