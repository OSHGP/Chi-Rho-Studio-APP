"""Descriptive source identity, separate from an installed instance's ID.

An author-declared ID is an update grouping hint, never authentication or
permission. Consumers must still validate packages and obtain update consent.
"""
from __future__ import annotations

import re

SOURCE_ID = re.compile(r"[a-z0-9][a-z0-9._-]{1,127}\Z")
KINDS = {"background", "card", "html"}


def normalize_source_id(value: object) -> str:
    if not isinstance(value, str) or not SOURCE_ID.fullmatch(value):
        raise ValueError("Package source ID must be 2-128 lowercase letters, numbers, dots, dashes or underscores.")
    return value


def make_package_origin(kind: str, source_id: str, version: str, name: str) -> dict:
    if kind not in KINDS:
        raise ValueError("Unsupported package source kind.")
    source_id = normalize_source_id(source_id)
    if not isinstance(version, str) or len(version) > 256:
        raise ValueError("Invalid package source version.")
    if not isinstance(name, str):
        raise ValueError("Invalid package source name.")
    return {"schema": 1, "kind": kind, "source_id": source_id,
            "version": version, "name": name[:160]}


def normalize_package_origin(value: object, *, kind: str) -> dict | None:
    """Ignore absent/invalid advisory metadata without breaking old libraries."""
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1:
        return None
    if value.get("kind") != kind:
        return None
    try:
        return make_package_origin(kind, value["source_id"], value["version"], value["name"])
    except (KeyError, TypeError, ValueError):
        return None


def package_source_key(value: object, *, kind: str) -> tuple[str, str] | None:
    origin = normalize_package_origin(value, kind=kind)
    return (kind, origin["source_id"]) if origin else None
