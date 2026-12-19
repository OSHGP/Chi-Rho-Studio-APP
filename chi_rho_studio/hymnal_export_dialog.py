"""Compact Hymnal selection without altering the underlying collection names."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout,
)

from .text_safety import plain_text_tooltip


class HymnalExportDialog(QDialog):
    """Select by index, even when two full titles elide to the same label."""

    def __init__(self, labels: list[str], translator, parent=None):
        super().__init__(parent)
        self.setWindowTitle(translator.tr("hymns.export_hymnal_title", "Export Hymnal"))

        screen = self.screen()
        available_width = screen.availableGeometry().width() if screen else 640
        width = min(640, max(1, available_width - 40))
        self.setFixedWidth(width)

        layout = QVBoxLayout(self)
        label = QLabel(translator.tr("hymns.select_hymnal", "Select hymnal to export:"), self)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)

        self.combo = QComboBox(self)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(1)
        self.combo.setMaxVisibleItems(14)
        self.combo.view().setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.combo.view().setTextElideMode(Qt.TextElideMode.ElideMiddle)
        metrics = self.combo.fontMetrics()
        text_width = max(1, width - 100)
        for index, full_label in enumerate(labels):
            # Elide the middle so editions and Host/Guest suffixes stay visible.
            display = metrics.elidedText(full_label, Qt.TextElideMode.ElideMiddle, text_width)
            self.combo.addItem(display, index)
            self.combo.setItemData(index, plain_text_tooltip(full_label), Qt.ItemDataRole.ToolTipRole)

        self.combo.currentIndexChanged.connect(self._update_tooltip)
        self._update_tooltip()
        layout.addWidget(self.combo)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(labels))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.adjustSize()

    def _update_tooltip(self, *_args):
        self.combo.setToolTip(self.combo.currentData(Qt.ItemDataRole.ToolTipRole) or "")

    def selected_index(self) -> int | None:
        return self.combo.currentData() if self.combo.currentIndex() >= 0 else None
