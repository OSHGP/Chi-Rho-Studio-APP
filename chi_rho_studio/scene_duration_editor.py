"""Duration text entry for scene controls; unrelated text fields are unchanged."""
from __future__ import annotations

import re

from PySide6.QtWidgets import QLineEdit, QStyle


def duration_seconds(value: str) -> int | None:
    """Accept whole seconds or mm:ss, from zero through one hour."""
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,4}", value):
        seconds = int(value)
    elif match := re.fullmatch(r"([0-9]{1,3}):([0-5][0-9])", value):
        seconds = int(match[1]) * 60 + int(match[2])
    else:
        return None
    return seconds if seconds <= 3600 else None


class SceneDurationEdit(QLineEdit):
    """Keep invalid drafts visible while preview/save retain the last valid time."""

    def __init__(self, parent=None, *, translator=None):
        super().__init__(parent)
        self._valid_text = "00:00"
        fallback = "Enter seconds or mm:ss (0–3600 seconds). The last valid value is kept until corrected."
        self._error_text = translator.tr("media.scene_duration_invalid", fallback) if translator else fallback
        self._error_action = self.addAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning),
            QLineEdit.ActionPosition.TrailingPosition,
        )
        self._error_action.setToolTip(self._error_text)
        self._error_action.setVisible(False)
        self.textChanged.connect(self._validate_draft)
        self.editingFinished.connect(self._normalize_display)

    def _validate_draft(self, draft: str) -> None:
        seconds = duration_seconds(draft)
        valid = seconds is not None
        if valid:
            self._valid_text = f"{seconds // 60:02d}:{seconds % 60:02d}"
        self._error_action.setVisible(not valid)
        self.setToolTip("" if valid else self._error_text)
        self.setAccessibleDescription("" if valid else self._error_text)

    def _normalize_display(self) -> None:
        if duration_seconds(super().text()) is not None:
            self.setText(self._valid_text)

    def text(self) -> str:
        # Production scene editors read text() for both preview and Save.
        return self._valid_text
