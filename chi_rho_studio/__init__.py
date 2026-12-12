"""Chi Rho Studio package metadata."""

from __future__ import annotations

import json
from pathlib import Path


def _load_version() -> str:
    """Load the application version from the project-level version.json."""
    version_file = Path(__file__).resolve().parent.parent / "version.json"
    try:
        payload = json.loads(version_file.read_text(encoding="utf-8"))
        version = str(payload["version"]).strip()
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to load Chi Rho Studio version from {version_file}") from exc

    if not version:
        raise RuntimeError(f"Chi Rho Studio version is empty in {version_file}")
    return version


__version__ = _load_version()
