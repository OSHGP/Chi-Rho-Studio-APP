from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

MAIN = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

LIBRARY = (
    ROOT
    / "chi_rho_studio"
    / "media_library.py"
).read_text(encoding="utf-8")


def method_body(
    source: str,
    name: str,
) -> str:
    start = source.index(
        f"    def {name}("
    )
    end = source.find(
        "\n    def ",
        start + 8,
    )
    if end < 0:
        end = len(source)
    return source[start:end]


# MediaLibrary exposes logical ownership while preserving the existing
# remove_logical_item(delete_files=...) API.
logical_ids = method_body(
    LIBRARY,
    "logical_item_ids",
)

assert "self._logical_pair_ids(" in logical_ids
assert "return tuple(item_ids)" in logical_ids


# Settings owns the live-queue policy decision.
protection = method_body(
    MAIN,
    "_settings_media_item_queue_protected",
)

assert (
    'source_key not in {"host", "guest"}'
    in protection
)

# Missing MainWindow/queue context fails closed.
assert (
    'getattr('
    in protection
)
assert (
    '"queue"'
    in protection
)
assert (
    "if not isinstance(queue, list):"
    in protection
)

# One logical Settings item protects both members of a CRS source/Bake pair.
assert (
    "library.logical_item_ids("
    in protection
)

# Host and Guest ownership remain separate even when IDs collide.
assert (
    'item.get('
    in protection
)
assert (
    '"_guest_media"'
    in protection
)
assert (
    'guest_source = source_key == "guest"'
    in protection
)

# Stable Media ID is the primary queue ownership signal.
assert (
    '"media_id"'
    in protection
)
assert (
    "queue_media_id in owned_ids"
    in protection
)

# source_snapshot remains a protection signal for queue recovery after a
# Media library record is no longer available.
assert (
    '"source_snapshot"'
    in protection
)
assert (
    'for key in ("root", "path")'
    in protection
)
assert (
    "value in owned_sources"
    in protection
)


remove = method_body(
    MAIN,
    "_settings_remove_media",
)

assert (
    "self._settings_media_item_queue_protected("
    in remove
)
assert (
    "delete_files=not queue_protected"
    in remove
)
assert "delete_files=False" not in remove

# Queue-protected Host Media is captured completely and durably journaled
# before its Library records are removed. A failed Library removal rolls the
# staged journal entry back.
assert "library.logical_item_ids(" in remove
assert "library.get(" in remove
assert 'managed_source == "host"' in remove
assert "len(detached_records)" in remove
assert "len(logical_ids)" in remove
assert "parent_window._register_detached_media(" in remove
assert "parent_window._restore_detached_media_registration(" in remove
assert (
    remove.index(
        "parent_window._register_detached_media("
    )
    < remove.index(
        "library.remove_logical_item("
    )
)


# Wording must describe only behavior delivered in 2A. It deliberately does
# not yet promise that protected files are removed later automatically.
en = json.loads(
    (
        ROOT
        / "locales"
        / "en-US.json"
    ).read_text(
        encoding="utf-8"
    )
)

ru = json.loads(
    (
        ROOT
        / "locales"
        / "ru-RU.json"
    ).read_text(
        encoding="utf-8"
    )
)

assert (
    "Files still needed by the current queue are retained"
    in en["media"]["remove_confirm"]
)
assert (
    "Files still needed by the current queue are retained"
    in en["media"]["remove_selected_confirm"]
)

assert ru["media"]["remove_confirm"]
assert ru["media"]["remove_selected_confirm"]


print(
    "Settings Media storage lifecycle contract tests passed."
)
