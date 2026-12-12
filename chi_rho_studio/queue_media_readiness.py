"""Readiness of exact saved Media occurrences, independent of picker eligibility."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .html_package_policy import html_package_root_for_url
from .html_security import html_security_review_status


UNRESOLVED_MEDIA_IDENTITY = "unresolved_media_identity"
_MEDIA_CHECKSUM_FIELDS = {
    "html": "package_checksum_sha256",
    "image": "checksum_sha256",
    "video": "checksum_sha256",
}


def portable_media_identity(asset: dict) -> dict:
    """Keep the archive's identity even when no payload could be restored."""
    kind = str(asset.get("kind", "")).casefold()
    field = _MEDIA_CHECKSUM_FIELDS.get(kind)
    if field is None:
        return {}
    checksum = str(asset.get(field) or "").strip().lower()
    record = asset.get("record")
    if not checksum and isinstance(record, dict):
        checksum = str(record.get(field) or "").strip().lower()
    return {"kind": kind, "sha256": checksum}


def media_record_matches(item: dict, record: dict | None) -> bool:
    """Check a preserved occurrence identity against indexed metadata."""
    if UNRESOLVED_MEDIA_IDENTITY not in item:
        return True
    expected = item[UNRESOLVED_MEDIA_IDENTITY]
    if not isinstance(expected, dict) or record is None:
        return False
    kind = record.get("kind")
    field = _MEDIA_CHECKSUM_FIELDS.get(kind)
    checksum = expected.get("sha256")
    return (
        field is not None and kind == expected.get("kind")
        and isinstance(checksum, str) and re.fullmatch(r"[0-9a-f]{64}", checksum) is not None
        and str(record.get(field, "")).strip().lower() == checksum
    )


def matching_preserved_media_record(item, library, detached_record=None) -> dict | None:
    """Resolve a marked occurrence within its owning library, without hashing files."""
    if library is None:
        return None
    record = library.get(str(item.get("media_id", "")))
    candidates = (record,)
    if not item.get("_guest_media") and detached_record is not None:
        kind = detached_record["kind"]
        url = item.get(f"{kind}_url") or item.get("media_url")
        if url == library.source_url(detached_record):
            candidates = (record, detached_record)
    for candidate in candidates:
        if candidate is None or not media_record_matches(item, candidate):
            continue
        try:
            if library.source_path(candidate).is_file():
                return candidate
        except (OSError, RuntimeError, ValueError):
            continue
    return None


def saved_media_issue(item, library, assets_root, detached_record=None):
    """Return a repair reason, or an empty string for a usable occurrence."""
    if library is None:
        return "missing"
    guest = bool(item.get("_guest_media"))
    preserved = UNRESOLVED_MEDIA_IDENTITY in item
    if preserved:
        record = matching_preserved_media_record(item, library, detached_record)
        if record is None:
            return "identity"
    else:
        record = library.get(str(item.get("media_id", "")))
    kind = str(item.get("media_kind") or "video").casefold()
    url = item.get(f"{kind}_url") or (item.get("media_url") if kind != "video" else "")
    try:
        if record is not None and (preserved or library.source_path(record).is_file()):
            kind = record["kind"]
            url = library.source_url(record)
        elif record is not None and record.get("kind") == "html":
            # A different saved path cannot stand in for an unavailable exact
            # registered HTML revision or inherit its review.
            return "missing"
        elif record is None and detached_record is not None:
            if url == library.source_url(detached_record):
                record = detached_record

        parsed = urlsplit(str(url or ""))
        prefix = "/user-assets/"
        if parsed.scheme or parsed.netloc or not parsed.path.startswith(prefix):
            return "missing"
        relative = Path(unquote(parsed.path[len(prefix):]))
        if relative.is_absolute() or ".." in relative.parts:
            return "missing"
        source = (assets_root / relative).resolve()
        if not source.is_relative_to(library.root) or not source.is_file():
            return "missing"
        if not guest and source.is_relative_to(library.root / ".guest-session"):
            return "missing"
        if kind == "html" and html_package_root_for_url(assets_root, str(url)) is None:
            return "missing"
    except (OSError, RuntimeError, ValueError):
        return "missing"

    if kind != "html":
        return ""
    if record is None:
        return "unreviewed"
    if isinstance(record.get("crs_scene_manifest"), dict):
        return "editable"
    status = html_security_review_status(record)
    return "" if status == "ready" else status
