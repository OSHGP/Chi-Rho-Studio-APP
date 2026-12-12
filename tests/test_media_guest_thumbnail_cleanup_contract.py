import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from chi_rho_studio.media_thumbnails import (
    clear_media_thumbnail_source_cache,
    media_thumbnail_path,
)


# Guest source cleanup is isolated. Retiring Guest thumbnails must never
# disturb persistent Host Media thumbnails.
with tempfile.TemporaryDirectory() as temporary:
    thumbnails = Path(temporary) / "thumbnails"

    host = media_thumbnail_path(
        thumbnails,
        "host",
        "shared-media-id",
    )
    guest_same_id = media_thumbnail_path(
        thumbnails,
        "guest",
        "shared-media-id",
    )
    guest_other = media_thumbnail_path(
        thumbnails,
        "guest",
        "other-media-id",
    )

    for path, content in (
        (host, b"host"),
        (guest_same_id, b"guest-one"),
        (guest_other, b"guest-two"),
    ):
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        path.write_bytes(content)

    assert host.is_file()
    assert guest_same_id.is_file()
    assert guest_other.is_file()

    assert clear_media_thumbnail_source_cache(
        thumbnails,
        "guest",
    )

    assert host.is_file()
    assert not guest_same_id.exists()
    assert not guest_other.exists()
    assert not guest_same_id.parent.exists()

    assert not clear_media_thumbnail_source_cache(
        thumbnails,
        "guest",
    )


try:
    clear_media_thumbnail_source_cache(
        Path("thumbnails"),
        "other",
    )
except ValueError:
    pass
else:
    raise AssertionError(
        "Media thumbnail source cleanup must reject unknown ownership"
    )


main_source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

main_window_start = main_source.index(
    "class MainWindow(QMainWindow):"
)
main_window_source = main_source[
    main_window_start:
]


def function(name: str) -> str:
    marker = f"    def {name}("
    start = main_window_source.index(marker)
    end = main_window_source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(main_window_source)
    return main_window_source[start:end]


startup_cleanup = function(
    "_cleanup_abandoned_guest_sessions"
)

# Crash recovery owns both abandoned Guest files and the separate
# persistent Guest thumbnail cache.
assert (
    "clear_media_thumbnail_source_cache("
    in startup_cleanup
)
assert '"guest"' in startup_cleanup
assert "_guest_sessions_root()" in startup_cleanup


retire = function(
    "_retire_guest_media_thumbnails"
)

# Current Guest jobs must be stopped before the source-wide cache is
# removed, otherwise an in-flight render could recreate an orphan.
assert "self.guest_media_library" in retire
assert "library.list_items()" in retire
assert (
    "self._cancel_media_video_thumbnail("
    in retire
)
assert (
    "self._remove_media_html_thumbnail("
    in retire
)
assert (
    "clear_media_thumbnail_source_cache("
    in retire
)


restore = function(
    "_restore_host_session_after_guest"
)

# Both the defensive fallback and normal Guest Close path retire
# thumbnail ownership before dropping guest_media_library.
retire_marker = (
    "self._retire_guest_media_thumbnails()"
)
clear_marker = "self._clear_guest_plan_state()"

assert restore.count(retire_marker) == 2
assert restore.count(clear_marker) == 2

retire_positions = []
start = 0
while True:
    position = restore.find(
        retire_marker,
        start,
    )
    if position < 0:
        break
    retire_positions.append(position)
    start = position + 1

clear_positions = []
start = 0
while True:
    position = restore.find(
        clear_marker,
        start,
    )
    if position < 0:
        break
    clear_positions.append(position)
    start = position + 1

assert len(retire_positions) == 2
assert len(clear_positions) == 2

for retire_position, clear_position in zip(
    retire_positions,
    clear_positions,
):
    assert retire_position < clear_position


print(
    "Guest Media thumbnail cleanup contract tests passed."
)
