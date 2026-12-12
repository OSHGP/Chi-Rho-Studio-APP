"""CRS-owned per-take view memory; package state remains opaque JSON."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from .queue_thumbnails import assign_new_occurrence_id, occurrence_id

MAX_VIEW_BYTES = 12288
_SCHEMA = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def normalize_view_definition(value):
    if (
        not isinstance(value, dict)
        or set(value) != {"version", "schema"}
        or type(value["version"]) is not int
        or value["version"] != 1
        or not isinstance(value["schema"], str)
        or not _SCHEMA.fullmatch(value["schema"])
    ):
        raise ValueError(
            "view_state must declare version 1 and a schema ID of 1–128 characters."
        )
    return dict(value)


def view_definition(record):
    if not isinstance(record, dict) or record.get("kind") != "html":
        return None
    manifest = record.get("crs_scene_manifest")
    value = (
        manifest.get("view_state")
        if isinstance(manifest, dict)
        else record.get("html_view_state")
    )
    if value is None:
        return None
    try:
        return normalize_view_definition(value)
    except ValueError:
        return None


def normalize_view(value):
    count = 0

    def visit(node, depth=0):
        nonlocal count
        count += 1
        if count > 512 or depth > 8:
            raise ValueError("View state is too complex.")
        if node is None or type(node) is bool:
            return
        if type(node) in (int, float):
            try:
                if math.isfinite(node):
                    return
            except OverflowError:
                pass
        elif isinstance(node, str):
            if len(node) <= 4096 and not any(ord(c) < 32 for c in node):
                return
        elif isinstance(node, list):
            for child in node:
                visit(child, depth + 1)
            return
        elif isinstance(node, dict):
            for key, child in node.items():
                if (
                    not isinstance(key, str)
                    or not 1 <= len(key) <= 128
                    or key in {"__proto__", "constructor", "prototype"}
                    or any(ord(c) < 32 for c in key)
                ):
                    raise ValueError("Invalid view key.")
                visit(child, depth + 1)
            return
        raise ValueError("Invalid view value.")

    if not isinstance(value, dict):
        raise ValueError("View state must be an object.")
    visit(value)
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > MAX_VIEW_BYTES:
        raise ValueError("View state is too large.")
    return copy.deepcopy(value)


def preset_default(library, record):
    if not view_definition(record):
        return False
    owner = library.named_owner(record.get("id", ""))
    if not owner:
        return record.get("html_remember_last_view_default") is True
    for entry in owner.get("crs_named_bakes", []):
        if entry.get("baked_media_id") == record.get("id") or entry.get(
            "id"
        ) == record.get("crs_named_bake_id"):
            return entry.get("remember_last_view") is True
    # An adopted pre-presets Bake has no preset ID on its immutable record.
    # It can remain queued after Re-Bake has moved the entry's current artifact.
    # Use the source-owned legacy association, never the selected preset/name.
    revisions = owner.get("crs_named_revision_ids", [])
    if (
        revisions
        and record.get("id") == revisions[0]
        and not record.get("crs_named_bake_id")
    ):
        for entry in owner.get("crs_named_bakes", []):
            if entry.get("id") == owner.get("crs_named_legacy_entry_id"):
                return entry.get("remember_last_view") is True
    return False


def prepare_view_take(item, library, record):
    """Resolve capability/key from actual media, never a foreign queue hint."""
    item.pop("html_view_key", None)
    item.pop("html_view_schema", None)
    definition = view_definition(record)
    if not definition:
        item.pop("html_remember_last_view", None)
        return
    item["html_remember_last_view"] = (
        item["html_remember_last_view"]
        if type(item.get("html_remember_last_view")) is bool
        else preset_default(library, record)
    )
    scope = "guest" if item.get("_guest_media") else "host"
    # Queue edits/reordering retain their existing occurrence ID. New copies
    # already receive a new one, and direct unqueued takes start fresh here.
    instance = occurrence_id(item) or assign_new_occurrence_id(item)
    identity = [
        scope,
        str(library.root.resolve()),
        record["id"],
        record.get("package_checksum_sha256", ""),
        definition["schema"],
        instance,
    ]
    item["html_view_key"] = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    item["html_view_schema"] = definition["schema"]
