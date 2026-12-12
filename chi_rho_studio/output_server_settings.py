"""Workspace-local browser output preferences, never Service Plan content."""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT_OUTPUT_PORT = 8765


def normalize_output_server_settings(value: object) -> dict:
    data = value if isinstance(value, dict) else {}
    port = data.get("port", DEFAULT_OUTPUT_PORT)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        port = DEFAULT_OUTPUT_PORT
    return {"port": port, "auto_select_port": data.get("auto_select_port") is True}


def load_output_server_settings(workspace_root: Path) -> dict:
    try:
        value = json.loads((Path(workspace_root) / "browser_output.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = {}
    return normalize_output_server_settings(value)


def save_output_server_settings(workspace_root: Path, value: dict) -> dict:
    settings = normalize_output_server_settings(value)
    target = Path(workspace_root) / "browser_output.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    return settings
