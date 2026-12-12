"""Use the established selected-copy review window for scene packages."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QLabel

from .component_package_updates import ComponentPackageUpdate
from .image_collection_updates import ImageCollectionUpdate, is_image_collection
from .html_package_update_dialog import HtmlPackageUpdateDialog


class ComponentPackageUpdateDialog(HtmlPackageUpdateDialog):
    def __init__(self, manager, archive, translator, parent=None):
        self.result_report = None
        self.review_error = ''
        super().__init__(manager, archive, translator, parent)
        self.authorize_script = QCheckBox(self.tr_text('allow_script',
            'Allow this package’s JavaScript to run in an isolated drawing worker.'))
        self.authorize_script.setVisible(False)
        self.authorize_script.toggled.connect(self._selection_changed)
        self.layout().insertWidget(self.layout().count()-1, self.authorize_script)
        self.demand_notice = QLabel(self.tr_text('high_demand',
            'The author declares high graphics demand. Reduce effects or animation if playback slows.'))
        self.demand_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.demand_notice.setWordWrap(True)
        self.demand_notice.setVisible(False)
        self.layout().insertWidget(2, self.demand_notice)

    def _finished(self):
        task, phase = self._task, self._phase
        super()._finished()
        if task.error:
            self.review_error = task.error
        elif phase == 'apply':
            self.result_report = task.result
        elif self.session is not None:
            if isinstance(self.session, ImageCollectionUpdate):
                self.table.headerItem().setText(0, self.tr_text('image_copy', 'Installed image'))
                if not self.candidates:
                    self.details.setPlainText(self.tr_text('no_images', 'No matching installed images. Use Install Packages to add images from this collection.'))
            self.demand_notice.setVisible(self.session.graphics_demand == 'high')

    def tr_text(self, key, default, **values):
        defaults = {
            'title': 'Update Backgrounds & Cards',
            'note': 'Select only the installed copies to update. Names and compatible settings are preserved. Built-in and Guest packages cannot be updated here.',
            'associate': 'These are copies of this package.',
            'unassociated': 'Not linked yet',
            'association_note': 'Link this copy only if it belongs to the incoming package. Its name was not used to infer a match.',
        }
        return self.translator.tr('settings.templates.package_updates.'+key,
                                  defaults.get(key, default), **values)

    def _review(self, progress):
        backend = ImageCollectionUpdate if is_image_collection(self.archive) else ComponentPackageUpdate
        session = backend(self.library, Path(self.archive))
        try:
            return session, session.candidates()
        except BaseException:
            session.close()
            raise

    def _selection_changed(self, *_args):
        super()._selection_changed(*_args)
        control = getattr(self, 'authorize_script', None)
        if control is None or self._task is not None or self._applied:
            return
        if isinstance(self.session, ImageCollectionUpdate) and self.selected():
            note = self.tr_text('image_note', 'Replace only checked image content and update its collection version. Keep local names, settings, Enabled state and order. Other images are unchanged.')
            self.details.appendPlainText(note)
            for candidate in self.selected():
                self.details.appendPlainText(self.tr_text('image_version', '{name}: {before} -> {after}',
                    name=candidate.title, before=candidate.version or '?', after=self.session.version))
        needs_script = bool(self.session and self.session.requires_script and self.selected())
        control.setVisible(needs_script)
        if needs_script and not control.isChecked():
            self.update_button.setEnabled(False)

    def _checks_changed(self, *_args):
        control = getattr(self, 'authorize_script', None)
        if control is not None:
            control.blockSignals(True)
            control.setChecked(False)
            control.blockSignals(False)
        super()._checks_changed(*_args)

    def _apply(self):
        selected = self.selected()
        allow_resets = self.accept_resets.isChecked()
        allow_association = self.associate.isChecked()
        allow_script = self.authorize_script.isChecked()
        self.authorize_script.setEnabled(False)
        self._start('apply', lambda progress: self.session.apply(selected,
            allow_resets=allow_resets, allow_association=allow_association,
            allow_script=allow_script, progress=progress))
