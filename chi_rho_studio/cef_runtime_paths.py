"""Platform-specific CEF helper lookup without importing Qt."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resolve_cef_helper(application_root: Path) -> Path:
    windows = sys.platform == "win32"
    name = "crs_cef_osr_helper.exe" if windows else "crs_cef_osr_helper"
    override = str(os.environ.get("CRS_CEF_HELPER", "")).strip()
    candidates = []
    if override:
        candidates.append(Path(override).expanduser())
    if windows:
        candidates.append(application_root / "cef_custom_html_runtime" / "stage-windows" / name)
    candidates.extend([
        application_root / "cef_custom_html_runtime" / "stage" / name,
        application_root / "stage" / name,
    ])
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved.is_file() and os.access(resolved, os.X_OK):
            return resolved
    return candidates[0].resolve()


def cef_build_hint() -> str:
    if sys.platform == "win32":
        return "Install the complete Windows CEF runtime beside the application first."
    return "Run cef_custom_html_runtime/build_linux.sh first."
