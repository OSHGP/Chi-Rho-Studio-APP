from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path


MEDIA_THUMBNAIL_CACHE_VERSION = 1
MEDIA_THUMBNAIL_JOB_PREFIX = "media-thumbnail"


def _normalized_media_source(source: object) -> str:
    value = str(source or "").strip().casefold()
    if value not in {"host", "guest"}:
        raise ValueError(
            "Media thumbnail source must be host or guest."
        )
    return value


def _normalized_media_id(media_id: object) -> str:
    value = str(media_id or "").strip()
    if not value:
        raise ValueError("Media id is required.")
    return value


def media_thumbnail_cache_root(
    thumbnails_root: Path,
) -> Path:
    return (
        Path(thumbnails_root)
        / "media"
        / f"v{MEDIA_THUMBNAIL_CACHE_VERSION}"
    )


def media_thumbnail_job_id(
    source: object,
    media_id: object,
) -> str:
    source_key = _normalized_media_source(source)
    value = _normalized_media_id(media_id)
    return (
        f"{MEDIA_THUMBNAIL_JOB_PREFIX}:"
        f"{source_key}:{value}"
    )


def media_thumbnail_path(
    thumbnails_root: Path,
    source: object,
    media_id: object,
) -> Path:
    source_key = _normalized_media_source(source)
    value = _normalized_media_id(media_id)

    slug = re.sub(
        r"[^a-zA-Z0-9._-]+",
        "_",
        value,
    ).strip("._-") or "media"

    digest = hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()[:10]

    return (
        media_thumbnail_cache_root(thumbnails_root)
        / source_key
        / f"{slug}-{digest}.png"
    )


def delete_media_thumbnail(
    thumbnails_root: Path,
    source: object,
    media_id: object,
) -> bool:
    path = media_thumbnail_path(
        thumbnails_root,
        source,
        media_id,
    )
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True



def clear_media_thumbnail_source_cache(
    thumbnails_root: Path,
    source: object,
) -> bool:
    """Remove every persistent Media thumbnail owned by one source."""

    source_key = _normalized_media_source(source)
    path = (
        media_thumbnail_cache_root(thumbnails_root)
        / source_key
    )

    if not path.exists():
        return False

    shutil.rmtree(path)
    return True
