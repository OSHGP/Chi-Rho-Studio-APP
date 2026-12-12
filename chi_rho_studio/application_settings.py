"""Portable, application-folder preferences independent of the workspace."""

from __future__ import annotations

import json
import ntpath
from pathlib import Path
from tempfile import NamedTemporaryFile


FILENAME = "application-settings.json"
FORMAT = "chi-rho-application-settings"
VERSION = 1


def _same_executable(first: str, second: Path) -> bool:
    return ntpath.normcase(ntpath.normpath(first)) == ntpath.normcase(
        ntpath.normpath(str(second.resolve()))
    )


def _read(application_root: Path) -> dict:
    try:
        payload = json.loads((application_root / FILENAME).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    if isinstance(payload, dict) and payload.get("format") == FORMAT and payload.get("version") == VERSION:
        return payload
    return {}


def read(application_root: Path) -> dict:
    try:
        return _read(application_root)
    except OSError:
        return {}


def needs_quick_setup(application_root: Path, executable: Path) -> bool:
    """A copied or newly extracted application gets its own setup choice."""
    payload = read(application_root)
    return not (
        payload.get("setup_completed") is True
        and isinstance(payload.get("executable"), str)
        and _same_executable(payload["executable"], executable)
    )


def _update(application_root: Path, changes: dict, *, remove: tuple[str, ...] = ()) -> None:
    path = application_root / FILENAME
    payload = _read(application_root)
    for key in remove:
        payload.pop(key, None)
    payload.update(format=FORMAT, version=VERSION)
    payload.update(changes)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(payload, indent=2) + "\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def save_ui_locale(application_root: Path, locale: str) -> None:
    _update(application_root, {"ui_locale": locale}, remove=("ui_locale_migration_workspace",))


def read_queue_notes_layout(application_root: Path) -> tuple[bool, int]:
    layout = read(application_root).get("queue_notes_layout")
    if not isinstance(layout, dict):
        return False, 0
    height = layout.get("height")
    return layout.get("expanded") is True, height if type(height) is int and height > 0 else 0


def save_queue_notes_layout(application_root: Path, *, expanded: bool, height: int) -> None:
    _update(application_root, {"queue_notes_layout": {"expanded": expanded, "height": height}})


def defer_ui_locale_migration(application_root: Path, workspace_root: Path) -> None:
    _update(application_root, {"ui_locale_migration_workspace": str(workspace_root)})


def record_quick_setup(
    application_root: Path, executable: Path, *, shortcut_requested: bool
) -> None:
    """Save the completed setup without touching OS-wide preferences."""
    _update(application_root, {
        "setup_completed": True,
        "executable": str(executable.resolve()),
        "shortcut_requested": bool(shortcut_requested),
    })
