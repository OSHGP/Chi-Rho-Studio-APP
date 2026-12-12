"""Compact library operation status and bounded, plain-text details."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)


class ImportResultStatus(QWidget):
    """QLabel-like status surface; ordinary status updates clear old reports."""

    def __init__(self, translator, parent=None):
        super().__init__(parent)
        self.translator = translator
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.details_button = QPushButton(
            translator.tr('imports.view_details', 'View details'), self)
        self.details_button.clicked.connect(self.show_details)
        self.details_button.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.details_button, 0, Qt.AlignmentFlag.AlignTop)
        self._report = None

    def setWordWrap(self, enabled):
        self.label.setWordWrap(enabled)

    def text(self):
        return self.label.text()

    def setText(self, text):
        self._report = None
        self.details_button.hide()
        self.label.setText(str(text))

    def set_details(self, title, summary, details, *, example_callback=None):
        """Attach an on-demand report without changing the inline status."""
        self._report = (str(title), str(summary), str(details), example_callback)
        self.details_button.setVisible(bool(details))

    def set_result(self, title, *, completed=(), reused=(), declined=None, skipped=(),
                   failures=(), notices=(), installed=False, example_callback=None,
                   details_note='', completed_label=None):
        # Own a snapshot so subsequent library refreshes cannot alter this report.
        groups = [tuple(str(item) for item in group)
                  for group in (completed, reused, declined or (), skipped, failures, notices)]
        tr = self.translator.tr
        heading = completed_label or (tr('imports.installed', 'Installed') if installed else tr('imports.added', 'Added'))
        labels = [heading, tr('imports.reused', 'Already in library'),
                  tr('imports.declined', 'Declined'), tr('imports.skipped', 'Skipped'), tr('imports.failed', 'Failed'),
                  tr('imports.notices', 'Notices')]
        if declined is not None:
            summary = tr('imports.summary_decisions', '{completed}: {count}; declined: {declined}; failed: {failed}.',
                         completed=heading, count=len(groups[0]), declined=len(groups[2]), failed=len(groups[4]))
        else:
            summary = tr('imports.summary_basic', '{completed}: {count}; failed: {failed}.',
                         completed=heading, count=len(groups[0]), failed=len(groups[4]))
        for index in (1, 3, 5):
            if groups[index]:
                summary += ' ' + tr('imports.extra_count', '{label}: {count}.',
                                     label=labels[index], count=len(groups[index]))
        self.label.setText(summary)
        details = '\n\n'.join(f'{label} ({len(items)})\n' + '\n'.join(items)
                                for label, items in zip(labels, groups) if items)
        if details_note:
            details += '\n\n' + str(details_note)
        self.set_details(title, summary, details, example_callback=example_callback)
        # Failures/review notices stay visible without requiring discovery of the
        # details button. Successful operations leave the library page unobstructed.
        if groups[4] or groups[5]:
            self.show_details()

    def set_removal_result(self, title, *, removed=(), skipped=(), failures=(), notices=()):
        self.set_result(title, completed=removed, skipped=skipped, failures=failures, notices=notices,
                        completed_label=self.translator.tr('removals.removed', 'Removed'))

    def create_details_dialog(self):
        if self._report is None:
            return None
        title, summary, details, example_callback = self._report
        return _create_library_details_dialog(
            self, self.translator, title, summary, details,
            example_callback=example_callback)

    def show_details(self):
        dialog = self.create_details_dialog()
        if dialog is not None:
            dialog.exec()
            dialog.deleteLater()


def _create_library_details_dialog(parent, translator, title, summary, details,
                                   *, example_callback=None, confirmation=False):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    label = QLabel(summary, dialog)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    layout.addWidget(label)
    text = QPlainTextEdit(dialog)
    text.setReadOnly(True)
    text.setPlainText(details)
    layout.addWidget(text, 1)
    if confirmation:
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes | QDialogButtonBox.StandardButton.No,
            parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        no_button = buttons.button(QDialogButtonBox.StandardButton.No)
        no_button.setDefault(True)
        no_button.setFocus()
    else:
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        buttons.rejected.connect(dialog.reject)
    if example_callback is not None:
        example = buttons.addButton(translator.tr('hymns.view_example', 'View Example'),
                                    QDialogButtonBox.ButtonRole.ActionRole)
        example.clicked.connect(example_callback)
    layout.addWidget(buttons)
    screen = parent.screen()
    available = screen.availableGeometry() if screen else None
    dialog.resize(min(760, available.width() - 40) if available else 760,
                  min(500, available.height() - 40) if available else 500)
    return dialog


def confirm_library_removal(parent, translator, title, prompt, names):
    """Confirm a captured selection in the same bounded, plain-text report UI."""
    names = tuple(str(name) for name in names)
    heading = translator.tr('removals.selected', 'Selected for removal')
    details = f'{heading} ({len(names)})\n' + '\n'.join(names)
    dialog = _create_library_details_dialog(
        parent, translator, title, prompt, details, confirmation=True)
    try:
        return dialog.exec() == QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()
