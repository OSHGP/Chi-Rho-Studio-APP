"""Resolve the installed package home for a Custom HTML entry URL."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlsplit


def html_package_root_for_url(media_root: Path, source_url: str) -> Path | None:
    """Return an installed HTML package root, or None for other URLs.

    Invalid /user-assets/ HTML paths raise ValueError so callers cannot
    silently fall back to an unrestricted browser load.
    """
    parsed = urlsplit(str(source_url).strip())
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/user-assets/"):
        return None
    if parsed.query or parsed.fragment:
        raise ValueError("HTML package entry URL cannot contain a query or fragment")

    relative = unquote(parsed.path.removeprefix("/user-assets/"))
    if not relative or "\\" in relative:
        raise ValueError("Invalid HTML package entry path")
    parts = relative.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("HTML package entry path is not portable")
    try:
        items_index = parts.index("items")
    except ValueError as error:
        raise ValueError("HTML entry is not in an installed package") from error
    if len(parts) < items_index + 3 or not parts[items_index + 1]:
        raise ValueError("HTML entry has no package home")
    if Path(parts[-1]).suffix.lower() not in {".html", ".htm"}:
        raise ValueError("HTML package entry must be HTML or HTM")

    media_root = Path(media_root).resolve()
    package = media_root.joinpath(*parts[: items_index + 2])
    entry = media_root.joinpath(*parts)
    # Reject symlinks that change the package's identity, or let a file
    # resolve into another installed package or elsewhere in the workspace.
    if package.resolve() != package or not package.is_dir():
        raise ValueError("HTML package home is missing or redirected")
    if not entry.is_file() or not entry.resolve().is_relative_to(package):
        raise ValueError("HTML package entry is missing or outside its package")
    return package
