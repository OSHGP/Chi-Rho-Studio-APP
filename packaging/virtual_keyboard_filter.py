"""Exclude unused Qt Virtual Keyboard binaries from the Windows candidate.

Qt Virtual Keyboard is GPLv3-only for open-source use. CRS has no direct use
of the module; fail the build if that assumption or the binary set changes.
"""
from __future__ import annotations

import importlib
from pathlib import Path


VIRTUAL_KEYBOARD_FILES = (
    "_internal/PySide6/Qt6VirtualKeyboard.dll",
    "_internal/PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll",
)
_PE_SUFFIXES = {".dll", ".exe", ".pyd"}
_SOURCE_MARKERS = (b"qtvirtualkeyboard", b"qt_im_module")


def _check_source(source_root: Path) -> None:
    paths = [source_root / "app.py", *(source_root / "chi_rho_studio").rglob("*.py")]
    for path in paths:
        if not path.is_file():
            continue
        data = path.read_bytes().lower()
        if any(marker in data for marker in _SOURCE_MARKERS):
            raise RuntimeError(f"CRS source now references Qt Virtual Keyboard: {path}")


def _imports_virtual_keyboard(path: Path, pefile_module: object) -> bool:
    pe = pefile_module.PE(str(path), fast_load=True)
    try:
        entry = pefile_module.DIRECTORY_ENTRY
        pe.parse_data_directories(directories=[
            entry["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            entry["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        imports = (*getattr(pe, "DIRECTORY_ENTRY_IMPORT", ()),
                   *getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", ()))
        return any(item.dll.decode("ascii", errors="replace").casefold()
                   == "qt6virtualkeyboard.dll" for item in imports)
    finally:
        pe.close()


def exclude_unused_virtual_keyboard(package: Path, source_root: Path,
                                    *, pefile_module: object | None = None) -> list[str]:
    """Remove only the known pair after checking source and native dependencies."""
    _check_source(source_root)
    expected = set(VIRTUAL_KEYBOARD_FILES)
    found = {path.relative_to(package).as_posix()
             for path in package.rglob("*")
             if path.is_file() and "virtualkeyboard" in path.name.casefold()}
    if found and found != expected:
        raise RuntimeError("Unexpected Qt Virtual Keyboard bundle members: "
                           + ", ".join(sorted(found ^ expected)))

    pefile_module = pefile_module or importlib.import_module("pefile")
    for path in package.rglob("*"):
        if not path.is_file() or path.suffix.casefold() not in _PE_SUFFIXES:
            continue
        if path.relative_to(package).as_posix() in expected:
            continue
        try:
            imports_keyboard = _imports_virtual_keyboard(path, pefile_module)
        except Exception as exc:
            raise RuntimeError(f"Cannot inspect native imports: {path}") from exc
        if imports_keyboard:
            raise RuntimeError(f"Native binary requires Qt Virtual Keyboard: {path}")

    for relative in VIRTUAL_KEYBOARD_FILES:
        (package / relative).unlink(missing_ok=True)
    remaining = [path for path in package.rglob("*")
                 if path.is_file() and "virtualkeyboard" in path.name.casefold()]
    if remaining:
        raise RuntimeError("Qt Virtual Keyboard remains after exclusion")
    return sorted(found)
