"""Native, scrollable selection/review UI for local HTML source updates."""
from __future__ import annotations

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .html_package_updates import HtmlPackageUpdate
from .package_messages import package_error_text, package_warning_text


class UpdateTask(QThread):
    progress = Signal(str)

    def __init__(self, action, parent):
        super().__init__(parent)
        self.action = action
        self.result = None
        self.error = ''

    def run(self):
        try:
            self.result = self.action(self.progress.emit)
        except Exception as error:
            self.error = str(error)
        finally:
            self.action = None


class HtmlPackageUpdateDialog(QDialog):
    def __init__(self, library, archive, translator, parent=None):
        super().__init__(parent)
        self.library = library
        self.archive = archive
        self.translator = translator
        self.session = None
        self.candidates = []
        self.updated_ids = []
        self._task = None
        self._phase = ''
        self._applied = False
        self.setWindowTitle(self.tr_text('title', 'Update HTML Packages'))
        self.resize(820, 620)
        if self.screen() is not None:
            area = self.screen().availableGeometry()
            self.resize(min(820, max(320, area.width() - 48)), min(620, max(300, area.height() - 80)))
        layout = QVBoxLayout(self)
        self.status = QLabel(self.tr_text('reviewing', 'Reviewing package and installed copies…'))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        note = QLabel(self.tr_text('note', 'Select only the copies to update. Names, compatible settings and selected assets are preserved. Existing baked output stays available until you explicitly Re-Bake.'))
        note.setTextFormat(Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setHeaderLabels([
            self.tr_text('copy', 'Installed copy'), self.tr_text('version', 'Installed version'),
            self.tr_text('source', 'Source association'), self.tr_text('changes', 'Review'),
        ])
        self.table.setColumnWidth(0, 230)
        self.table.setColumnWidth(1, 120)
        self.table.setColumnWidth(2, 150)
        self.table.itemChanged.connect(self._checks_changed)
        layout.addWidget(self.table, 2)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)
        self.associate = QCheckBox(self.tr_text('associate', 'I confirm the selected unassociated copies belong to this source package.'))
        self.accept_resets = QCheckBox(self.tr_text('resets', 'I accept the listed setting resets for the selected copies.'))
        for control in (self.associate, self.accept_resets):
            control.setVisible(False)
            control.toggled.connect(self._selection_changed)
            layout.addWidget(control)
        buttons = QHBoxLayout()
        self.update_button = QPushButton(self.tr_text('update', 'Update Selected'))
        self.close_button = QPushButton(self.tr_text('close', 'Close'))
        self.update_button.setEnabled(False)
        self.update_button.clicked.connect(self._apply)
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.update_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        self._start('review', self._review)

    def tr_text(self, key, default, **values):
        return self.translator.tr('media.package_updates.' + key, default, **values)

    def _review(self, progress):
        session = HtmlPackageUpdate(self.library, self.archive)
        try:
            return session, session.candidates()
        except BaseException:
            session.close()
            raise

    def _start(self, phase, action):
        self._phase = phase
        self.close_button.setEnabled(False)
        self.update_button.setEnabled(False)
        self.table.setEnabled(False)
        self.associate.setEnabled(False)
        self.accept_resets.setEnabled(False)
        self._task = UpdateTask(action, self)
        self._task.progress.connect(self.status.setText)
        self._task.finished.connect(self._finished)
        self._task.start()

    def _finished(self):
        task = self._task
        task.wait()
        self._task = None
        self.close_button.setEnabled(True)
        if task.error:
            self.status.setText(self.tr_text('failed', 'Update review/action failed. No automatic retry.'))
            self.details.setPlainText(package_error_text(self.translator, task.error))
            task.deleteLater()
            return
        if self._phase == 'review':
            self.session, self.candidates = task.result
            self.status.setText(self.tr_text('incoming', 'Incoming source: {source} | Version: {version}',
                                             source=self.session.source_id, version=self.session.version))
            self.table.blockSignals(True)
            for index, candidate in enumerate(self.candidates):
                association = self.tr_text('unassociated', 'Unassociated') if candidate.association_required else self.tr_text('associated', 'Matching source')
                summary = (package_error_text(self.translator, candidate.error) if candidate.error
                           else self.tr_text('setting_changes', 'Setting changes') if candidate.warnings
                           else self.tr_text('compatible', 'Compatible settings'))
                row = QTreeWidgetItem([candidate.title, candidate.version, association, summary])
                row.setData(0, Qt.ItemDataRole.UserRole, index)
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(0, Qt.CheckState.Unchecked)
                if candidate.error:
                    row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                self.table.addTopLevelItem(row)
            self.table.blockSignals(False)
            self.table.setEnabled(True)
            self.associate.setEnabled(True)
            self.accept_resets.setEnabled(True)
            self._selection_changed()
        else:
            self._applied = True
            result = task.result
            self.updated_ids.extend(result['updated_ids'])
            lines = [self.tr_text('updated', 'Updated ({count})', count=len(result['updated']))]
            lines.extend(result['updated'])
            if result['failed']:
                lines += ['', self.tr_text('failures', 'Failed ({count})', count=len(result['failed']))]
                lines.extend(title + ': ' + package_error_text(self.translator, error)
                             for title, error in result['failed'])
            self.status.setText(self.tr_text('complete', 'Update attempt complete. Close and reopen to review another attempt.'))
            self.details.setPlainText('\n'.join(lines))
        task.deleteLater()

    def selected(self):
        selected = []
        for index in range(self.table.topLevelItemCount()):
            row = self.table.topLevelItem(index)
            candidate = self.candidates[row.data(0, Qt.ItemDataRole.UserRole)]
            if not candidate.error and row.checkState(0) == Qt.CheckState.Checked:
                selected.append(candidate)
        return selected

    def _selection_changed(self, *_args):
        if self._task is not None or self._applied:
            return
        selected = self.selected()
        needs_association = any(c.association_required for c in selected)
        needs_reset = any(c.warnings for c in selected)
        self.associate.setVisible(needs_association)
        self.accept_resets.setVisible(needs_reset)
        lines = []
        for candidate in selected:
            lines.append(candidate.title)
            if candidate.association_required:
                lines.append(self.tr_text('association_note', 'Confirm this copy belongs to the incoming source; its title was not used to infer a match.'))
            lines.extend(package_warning_text(self.translator, warning)
                         for warning in candidate.warnings)
            lines.append('')
        if not selected:
            lines.append(self.tr_text('choose', 'No copies selected. Check only the copies you want to update.'))
            for candidate in self.candidates:
                if candidate.error:
                    lines.append(candidate.title + ': ' + package_error_text(self.translator, candidate.error))
        self.details.setPlainText('\n'.join(lines))
        self.update_button.setEnabled(bool(selected) and (not needs_association or self.associate.isChecked())
                                      and (not needs_reset or self.accept_resets.isChecked()))

    def _checks_changed(self, *_args):
        # Consent is for the reviewed selection, not a later expanded batch.
        for control in (self.associate, self.accept_resets):
            control.blockSignals(True)
            control.setChecked(False)
            control.blockSignals(False)
        self._selection_changed()

    def _apply(self):
        selected = self.selected()
        allow_resets = self.accept_resets.isChecked()
        allow_association = self.associate.isChecked()
        self._start('apply', lambda progress: self.session.apply(selected, allow_resets=allow_resets,
                     allow_association=allow_association, progress=progress))

    def reject(self):
        if self._task is None:
            super().reject()

    def closeEvent(self, event):
        if self._task is not None:
            event.ignore()
        else:
            super().closeEvent(event)

    def dispose(self):
        if self._task is not None:
            raise RuntimeError('Cannot dispose an active package update.')
        if self.session is not None:
            self.session.close()
            self.session = None
