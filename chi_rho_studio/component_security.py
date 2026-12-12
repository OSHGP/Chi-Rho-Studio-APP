"""Static package dependency checks; these are not a runtime sandbox."""
from __future__ import annotations

from pathlib import Path

from .html_security import (
    _HtmlSecurityParser, _new_html_security_detection,
    _scan_css, _scan_javascript, _record_external_resource,
)


class _ComponentParser(_HtmlSecurityParser):
    def _handle_tag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        super()._handle_tag(tag, attrs)
        # HTML's image scanner does not include SVG image/use references.
        if tag.casefold() in {"image", "use"}:
            for name, value in attrs:
                if name.casefold() in {"href", "xlink:href"}:
                    _record_external_resource(value=value, detected=self.detected,
                                              root=self.root, source_path=self.source_path,
                                              base_url=self._base_url)


def validate_component_resources(root: Path) -> None:
    """Reject detected missing, outside, and web dependencies in decoration packages.

    Computed JavaScript URLs cannot be proved safe by static analysis.
    Runtime confinement remains a separate requirement.
    """
    root = root.resolve()
    detected = _new_html_security_detection()
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError("Component package symlinks and outside assets are not allowed.")
        if not path.is_file():
            continue
        suffix = path.suffix.casefold()
        if suffix not in {".html", ".htm", ".svg", ".css", ".js", ".mjs"}:
            continue
        text = path.read_text(encoding="utf-8", errors="strict")
        if suffix == ".css":
            _scan_css(text, detected, root=root, source_path=path)
        elif suffix in {".js", ".mjs"}:
            _scan_javascript(text, detected, root=root, source_path=path)
        else:
            parser = _ComponentParser(detected, root=root, source_path=path)
            parser.feed(text)
            parser.close()
    if detected["local_file_directories"] or detected["missing_local_resources"]:
        raise ValueError("Card/Background assets must exist inside their own package.")
    if detected["external_resource_origins"] or detected["external_embed_origins"]:
        raise ValueError("Card/Background packages cannot load web-hosted resources or embeds.")
