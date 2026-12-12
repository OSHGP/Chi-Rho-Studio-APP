"""Optional, literal import-name hints; full package validation stays authoritative."""

from __future__ import annotations

import json
from pathlib import PurePosixPath
import stat
import unicodedata
import zipfile

SUGGESTED_NAME_ERROR = (
    "crs-scene.json suggested_name must be a non-empty string of at most "
    "120 characters without control characters."
)
MAX_NAME_MANIFEST_BYTES = 256 * 1024


def normalize_suggested_name(value):
    if not isinstance(value, str):
        raise ValueError(SUGGESTED_NAME_ERROR)
    text = unicodedata.normalize("NFC", value).strip()
    if (
        not text
        or len(text) > 120
        or any(unicodedata.category(c).startswith("C") for c in text)
    ):
        raise ValueError(SUGGESTED_NAME_ERROR)
    return text


def suggested_html_package_name(path):
    """Read only a bounded name hint, honoring the existing ZIP wrapper layout.

    This does not approve, extract or install a package. The established import
    validator still rejects invalid paths/resources/manifests during import.
    An absent or unreadable hint simply leaves the import name empty.
    """
    from .html_scene_manifest import CRS_SCENE_SCHEMA, CRS_SCENE_VERSION

    try:
        with zipfile.ZipFile(path) as archive:
            files = []
            seen = set()
            for info in archive.infolist():
                if info.is_dir():
                    continue
                member = PurePosixPath(info.filename)
                if member.parts and (
                    member.parts[0] == "__MACOSX" or member.name == ".DS_Store"
                ):
                    continue
                if (
                    not member.parts
                    or "\\" in info.filename
                    or member.is_absolute()
                    or ".." in member.parts
                    or info.flag_bits & 1
                    or stat.S_ISLNK(info.external_attr >> 16)
                ):
                    return ""
                key = member.as_posix().casefold()
                if key in seen or len(files) >= 2048:
                    return ""
                seen.add(key)
                files.append((info, member))
            roots = {member.parts[0] for _, member in files}
            wrapped = len(roots) == 1 and all(
                len(member.parts) > 1 for _, member in files
            )
            candidates = [
                info
                for info, member in files
                if (PurePosixPath(*member.parts[1:]) if wrapped else member).as_posix()
                == "crs-scene.json"
            ]
            if (
                len(candidates) != 1
                or candidates[0].file_size > MAX_NAME_MANIFEST_BYTES
            ):
                return ""
            with archive.open(candidates[0]) as stream:
                data = stream.read(MAX_NAME_MANIFEST_BYTES + 1)
            if len(data) > MAX_NAME_MANIFEST_BYTES:
                return ""
            payload = json.loads(data.decode("utf-8"))
            if (
                not isinstance(payload, dict)
                or payload.get("schema") != CRS_SCENE_SCHEMA
                or type(payload.get("version")) is not int
                or payload["version"] != CRS_SCENE_VERSION
                or "suggested_name" not in payload
            ):
                return ""
            return normalize_suggested_name(payload["suggested_name"])
    except (
        OSError,
        RuntimeError,
        ValueError,
        UnicodeError,
        zipfile.BadZipFile,
        NotImplementedError,
    ):
        return ""


def next_package_name(used_names, render):
    """Generate a localized batch fallback without colliding with used names."""
    used = {str(name).strip().casefold() for name in used_names}
    number = 1
    while True:
        candidate = render(number)
        if candidate.strip().casefold() not in used:
            return candidate
        number += 1
