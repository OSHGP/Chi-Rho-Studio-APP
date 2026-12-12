from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4


QUEUE_OCCURRENCE_ID_KEY = "queue_occurrence_id"


def normalized_occurrence_id(value: object) -> str:
    """Return a canonical UUID hex string, or an empty string when invalid."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return UUID(text).hex
    except (ValueError, AttributeError, TypeError):
        return ""


def occurrence_id(item: object) -> str:
    if not isinstance(item, dict):
        return ""
    return normalized_occurrence_id(item.get(QUEUE_OCCURRENCE_ID_KEY))


def assign_new_occurrence_id(item: dict) -> str:
    """Give one new queue occurrence its own stable identity."""
    value = uuid4().hex
    item[QUEUE_OCCURRENCE_ID_KEY] = value
    return value


def ensure_unique_occurrence_ids(queue: list) -> bool:
    """Repair missing, invalid, or duplicate occurrence IDs in-place."""
    changed = False
    seen: set[str] = set()

    for item in queue:
        if not isinstance(item, dict):
            continue

        value = occurrence_id(item)
        if not value or value in seen:
            value = assign_new_occurrence_id(item)
            changed = True
        elif item.get(QUEUE_OCCURRENCE_ID_KEY) != value:
            item[QUEUE_OCCURRENCE_ID_KEY] = value
            changed = True

        seen.add(value)

    return changed


def preserve_occurrence_id(item: dict, previous_item: object) -> str:
    """Keep identity when an existing queue occurrence is edited/replaced."""
    value = occurrence_id(previous_item)
    if not value:
        return assign_new_occurrence_id(item)

    item[QUEUE_OCCURRENCE_ID_KEY] = value
    return value


def occurrence_thumbnail_path(
    thumbnails_dir: Path,
    item: object,
) -> Path | None:
    value = occurrence_id(item)
    if not value:
        return None
    return Path(thumbnails_dir) / f"q_{value}.png"


def delete_occurrence_thumbnail(
    thumbnails_dir: Path,
    item: object,
) -> bool:
    path = occurrence_thumbnail_path(thumbnails_dir, item)
    if path is None:
        return False
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def delete_queue_thumbnails(
    thumbnails_dir: Path,
    queue: object,
) -> int:
    if not isinstance(queue, list):
        return 0

    deleted = 0
    for item in queue:
        if delete_occurrence_thumbnail(thumbnails_dir, item):
            deleted += 1
    return deleted


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_QUEUE_THUMBNAIL_BYTES = 16 * 1024 * 1024


def thumbnail_bytes_are_valid(data: object) -> bool:
    if not isinstance(data, (bytes, bytearray)):
        return False
    value = bytes(data)
    return (
        len(value) >= len(PNG_SIGNATURE)
        and len(value) <= MAX_QUEUE_THUMBNAIL_BYTES
        and value.startswith(PNG_SIGNATURE)
    )


def thumbnail_archive_name(item: object) -> str:
    value = occurrence_id(item)
    if not value:
        return ""
    return f"thumbnails/q_{value}.png"


def read_occurrence_thumbnail_bytes(
    thumbnails_dir: Path,
    item: object,
) -> bytes | None:
    path = occurrence_thumbnail_path(thumbnails_dir, item)
    if path is None:
        return None
    try:
        if path.stat().st_size > MAX_QUEUE_THUMBNAIL_BYTES:
            return None
        data = path.read_bytes()
    except (OSError, FileNotFoundError):
        return None
    return data if thumbnail_bytes_are_valid(data) else None


def restore_queue_thumbnails(
    thumbnails_dir: Path,
    queue: object,
    thumbnail_data: object,
) -> int:
    """Restore packaged preview PNGs only for occurrences in this queue."""
    if not isinstance(queue, list) or not isinstance(thumbnail_data, dict):
        return 0

    target_root = Path(thumbnails_dir)
    restored = 0

    for item in queue:
        value = occurrence_id(item)
        if not value:
            continue

        data = thumbnail_data.get(value)
        if not thumbnail_bytes_are_valid(data):
            continue

        path = occurrence_thumbnail_path(target_root, item)
        if path is None:
            continue

        try:
            target_root.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f".{path.name}.tmp")
            temporary.write_bytes(bytes(data))
            temporary.replace(path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except (OSError, UnboundLocalError):
                pass
            continue

        restored += 1

    return restored
