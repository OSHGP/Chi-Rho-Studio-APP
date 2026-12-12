"""Workspace-local Preview transparency aid, outside all output state."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


def load_preview_checkerboard(workspace_root: Path) -> bool:
    try:
        data = json.loads((Path(workspace_root) / "preview_appearance.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("checkerboard") is True


def save_preview_checkerboard(workspace_root: Path, enabled: bool) -> None:
    target = Path(workspace_root) / "preview_appearance.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"checkerboard": bool(enabled)}, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


@lru_cache(maxsize=1)
def _checkerboard_tile():
    # Create only on the GUI thread after QApplication exists; reuse each paint.
    from PySide6.QtGui import QColor, QPainter, QPixmap
    tile = QPixmap(24, 24)
    tile.fill(QColor("#46494c"))
    painter = QPainter(tile)
    painter.fillRect(0, 0, 12, 12, QColor("#55585b"))
    painter.fillRect(12, 12, 12, 12, QColor("#55585b"))
    painter.end()
    return tile


def paint_preview_checkerboard(painter, rect) -> None:
    painter.drawTiledPixmap(rect, _checkerboard_tile())
