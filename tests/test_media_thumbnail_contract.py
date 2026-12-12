import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from chi_rho_studio.media_thumbnails import (
    MEDIA_THUMBNAIL_CACHE_VERSION,
    MEDIA_THUMBNAIL_JOB_PREFIX,
    delete_media_thumbnail,
    media_thumbnail_cache_root,
    media_thumbnail_job_id,
    media_thumbnail_path,
)


with tempfile.TemporaryDirectory() as temporary:
    thumbnails = (
        Path(temporary)
        / "movable-workspace"
        / "thumbnails"
    )

    root = media_thumbnail_cache_root(
        thumbnails
    )
    assert root == (
        thumbnails
        / "media"
        / f"v{MEDIA_THUMBNAIL_CACHE_VERSION}"
    )

    first = media_thumbnail_path(
        thumbnails,
        "host",
        "sermon opener",
    )
    repeated = media_thumbnail_path(
        thumbnails,
        "host",
        "sermon opener",
    )
    similar_slug = media_thumbnail_path(
        thumbnails,
        "host",
        "sermon_opener",
    )
    guest_copy = media_thumbnail_path(
        thumbnails,
        "guest",
        "sermon opener",
    )

    assert first.parent == root / "host"
    assert guest_copy.parent == root / "guest"
    assert first.suffix == ".png"
    assert first == repeated

    # Sanitized filenames may share the same readable slug,
    # but the full stable Media ID participates in the hash.
    assert first != similar_slug

    # Host and Guest may legitimately carry the same Media ID.
    # Their thumbnail cache ownership must remain isolated.
    assert first != guest_copy

    first.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    first.write_bytes(b"thumbnail")

    assert first.is_file()
    assert delete_media_thumbnail(
        thumbnails,
        "host",
        "sermon opener",
    )
    assert not first.exists()
    assert not delete_media_thumbnail(
        thumbnails,
        "host",
        "sermon opener",
    )


assert (
    media_thumbnail_job_id(
        "host",
        "media-123",
    )
    == (
        f"{MEDIA_THUMBNAIL_JOB_PREFIX}:"
        "host:media-123"
    )
)

assert (
    media_thumbnail_job_id(
        "guest",
        "media-123",
    )
    == (
        f"{MEDIA_THUMBNAIL_JOB_PREFIX}:"
        "guest:media-123"
    )
)


invalid_helpers = (
    lambda: media_thumbnail_job_id(
        "host",
        "",
    ),
    lambda: media_thumbnail_job_id(
        "",
        "media-123",
    ),
    lambda: media_thumbnail_job_id(
        "other",
        "media-123",
    ),
    lambda: media_thumbnail_path(
        Path("thumbnails"),
        "host",
        "",
    ),
    lambda: media_thumbnail_path(
        Path("thumbnails"),
        "other",
        "media-123",
    ),
)

for helper in invalid_helpers:
    try:
        helper()
    except ValueError:
        pass
    else:
        raise AssertionError(
            "Invalid Media thumbnail identity "
            "must be rejected"
        )


print("Media thumbnail contract tests passed.")
