"""Read-only comparison of a queued HTML revision with its named source."""

from __future__ import annotations


def newer_named_bake(queued: dict, library):
    """Return a newer successful bake of the same Host preset, if it exists.

    Queue occurrences retain immutable artifact IDs.  A source rename, another
    preset's bake, or a Guest-owned ordinary HTML item must never flag a row.
    """
    if (
        not isinstance(queued, dict)
        or queued.get("_guest_media")
        or str(queued.get("type", "")).casefold() not in {"media", "announcement"}
        or str(queued.get("media_kind", "")).casefold() != "html"
        or library is None
    ):
        return None
    old_id = str(queued.get("media_id") or "")
    old = library.get(old_id) if old_id else None
    owner = library.named_owner(old_id) if old else None
    if (
        not isinstance(old, dict)
        or old.get("kind") != "html"
        or not isinstance(old.get("crs_scene_bake"), dict)
        or not isinstance(owner, dict)
        or not isinstance(owner.get("crs_named_bakes"), list)
    ):
        return None

    preset_id = str(old.get("crs_named_bake_id") or "")
    if not preset_id:
        revisions = owner.get("crs_named_revision_ids") or []
        if revisions and old_id == revisions[0]:
            preset_id = str(owner.get("crs_named_legacy_entry_id") or "")
    entry = next(
        (entry for entry in owner["crs_named_bakes"]
         if isinstance(entry, dict) and entry.get("id") == preset_id),
        None,
    )
    latest_id = str(entry.get("baked_media_id") or "") if entry else ""
    if not latest_id or latest_id == old_id:
        return None
    latest = library.get(latest_id)
    if (
        not isinstance(latest, dict)
        or latest.get("kind") != "html"
        or not isinstance(latest.get("crs_scene_bake"), dict)
        or latest.get("crs_named_bake_id") != preset_id
    ):
        return None
    return latest
