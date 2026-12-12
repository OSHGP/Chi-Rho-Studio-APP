"""Combined language inventory; installation remains owned by SettingsDialog."""
import re

from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QToolButton, QLabel,
    QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView,
)
from .filter_checklist import FilterChecklistMenu
from .i18n import native_review_status


def inventory(installed, catalog):
    """Union by locale, retaining imported languages absent from the catalog."""
    local = {str(row['locale']): dict(row) for row in installed}
    remote = {str(row['locale']): dict(row) for row in catalog}
    return [(code, local.get(code), remote.get(code))
            for code in sorted(local.keys() | remote.keys())]


class LanguageTableItem(QTableWidgetItem):
    def __lt__(self, other):
        # Text is case-insensitive; digit runs compare numerically (1.0.9 < 1.0.10).
        def key(text):
            return tuple((0, int(part)) if part.isdigit() else (1, part.casefold())
                         for part in re.split(r"(\d+)", text))
        return key(self.text()) < key(other.text())


class LanguageManager(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.tr = lambda key, fallback, **kw: owner.translator.tr(
            'settings.languages.manager.' + key, fallback, **kw)
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(self.tr('search', 'Search by language, native name, or code...'))
        search_row.addWidget(self.search, 1)
        self.filter_button = QToolButton()
        self.filter_button.setText('☰')
        self.filter_button.setToolTip(self.tr('filters', 'Language filters'))
        self.filter_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = FilterChecklistMenu(self.filter_button)
        self.all_filter = menu.addAction(self.tr('all', 'All'))
        self.all_filter.setCheckable(True)
        self.all_filter.setChecked(True)
        self.all_filter.toggled.connect(self.set_all_filters)
        menu.addSeparator()
        self.filters = {}
        for code, label in [('installed', 'Installed'), ('available', 'Available to install'), ('update', 'Updates available')]:
            action = menu.addAction(self.tr(code, label))
            action.setCheckable(True)
            action.setChecked(True)
            action.toggled.connect(self.filter_changed)
            self.filters[code] = action
        self.filter_button.setMenu(menu)
        search_row.addWidget(self.filter_button)
        layout.addLayout(search_row)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([self.tr(k, v) for k, v in [
            ('current', 'Current'), ('language', 'Language'), ('native', 'Native name'),
            ('code', 'Code'), ('installed_version', 'Installed version'),
            ('available_version', 'Available version'), ('status', 'Status'), ('review', 'Native review')]])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setMinimumSectionSize(36)
        header.setStretchLastSection(False)
        for column, width in enumerate((64, 120, 210, 85, 140, 140, 145, 120)):
            self.table.setColumnWidth(column, width)
        self._restore_column_widths()
        header.sectionResized.connect(self._remember_column_widths)
        header.sectionHandleDoubleClicked.connect(self.table.resizeColumnToContents)
        self.table.setMinimumHeight(190)
        self.table.setMaximumHeight(330)
        self.table.horizontalHeader().setSortIndicator(1, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        layout.addWidget(self.table)
        self.count = QLabel()
        layout.addWidget(self.count)
        buttons = QHBoxLayout()
        for button in (owner.language_import_button, owner.language_catalog_install_button,
                       owner.language_remove_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        owner.language_refresh_button.hide()
        owner.language_remove_button.setText(self.tr('uninstall', 'Uninstall'))
        self.search.textChanged.connect(self.rebuild)
        self.rows = {}

    def _restore_column_widths(self):
        # Workspace-local UI preferences stay separate from plans and locales.
        self._column_settings = None
        workspace = getattr(self.owner, 'workspace', None)
        if workspace is None:
            return
        self._column_settings = QSettings(
            str(workspace.paths.root / 'settings_ui.ini'), QSettings.Format.IniFormat)
        saved = self._column_settings.value('language_manager/column_widths_v1', [])
        if not isinstance(saved, (list, tuple)) or len(saved) != self.table.columnCount():
            return
        widths = []
        for value in saved:
            if isinstance(value, bool) or not isinstance(value, (str, int)):
                return
            try:
                width = int(value)
            except (TypeError, ValueError, OverflowError):
                return
            if not 36 <= width <= 4096:
                return
            widths.append(width)
        for column, width in enumerate(widths):
            self.table.setColumnWidth(column, width)

    def _remember_column_widths(self, *_args):
        if self._column_settings is not None:
            self._column_settings.setValue(
                'language_manager/column_widths_v1',
                [self.table.columnWidth(column) for column in range(self.table.columnCount())])

    def hideEvent(self, event):
        if self._column_settings is not None:
            self._column_settings.sync()
        super().hideEvent(event)

    def set_all_filters(self, checked):
        for action in self.filters.values():
            action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(False)
        self.rebuild()

    def filter_changed(self, *_args):
        self.all_filter.blockSignals(True)
        self.all_filter.setChecked(all(a.isChecked() for a in self.filters.values()))
        self.all_filter.blockSignals(False)
        self.rebuild()

    def reset_filters(self):
        self.all_filter.blockSignals(True)
        self.all_filter.setChecked(True)
        self.all_filter.blockSignals(False)
        self.set_all_filters(True)

    def selected_locale(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else ''

    def rebuild(self, *_args):
        owner = self.owner
        previous = self.selected_locale()
        rows = inventory(owner._installed_languages.values(), owner._language_catalog_entries)
        self.rows = {code: (local, remote) for code, local, remote in rows}
        query = self.search.text().strip().casefold().split()
        visible = []
        for code, local, remote in rows:
            info = remote or local or {}
            locale = QLocale(code.replace('-', '_'))
            english = str(info.get('english_name') or QLocale.languageToString(locale.language()))
            native = str((local or {}).get('name') or info.get('native_name') or info.get('name') or code)
            state = owner._language_catalog_state(remote) if remote else ('builtin' if local.get('builtin') else 'installed')
            text = ' '.join((english, native, code)).casefold()
            matches = ((bool(local) and self.filters['installed'].isChecked())
                       or (not local and self.filters['available'].isChecked())
                       or (state == 'update' and self.filters['update'].isChecked()))
            if matches and all(term in text for term in query):
                visible.append((code, local, remote, english, native, state))
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        selected = -1
        for row, (code, local, remote, english, native, state) in enumerate(visible):
            self.table.insertRow(row)
            current = code == owner.translator.locale
            values = ['✓' if current else '', english, native, code,
                      self.tr('builtin', 'Built-in') if local and local.get('builtin') else str((local or {}).get('version') or '—'),
                      str((remote or {}).get('version') or '—'),
                      owner._language_catalog_state_text(state),
                      self._review_text(local, remote)]
            for column, value in enumerate(values):
                item = LanguageTableItem(value)
                item.setData(Qt.ItemDataRole.UserRole, code)
                font = item.font()
                font.setBold(current)
                item.setFont(font)
                self.table.setItem(row, column, item)
            if code == previous:
                selected = row
        self.table.setSortingEnabled(True)
        selected = next((row for row in range(self.table.rowCount())
                         if self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == previous), -1)
        if selected >= 0:
            self.table.selectRow(selected)
        else:
            self.table.setCurrentCell(-1, -1)
            self.table.clearSelection()
        self.table.blockSignals(False)
        self.count.setText(self.tr('count', '{shown} shown / {total} languages', shown=len(visible), total=len(rows)))
        filtered = not all(action.isChecked() for action in self.filters.values())
        self.filter_button.setText('☰ •' if filtered else '☰')
        self.selection_changed()

    def _review_text(self, local, remote):
        if local is not None:
            status = local.get('native_review')
        else:
            status = native_review_status((remote or {}).get('native_review'))
        if status == 'reviewed':
            return self.tr('reviewed', 'Reviewed')
        if status == 'not_reviewed':
            return self.tr('not_reviewed', 'Not reviewed')
        return self.tr('unknown', 'Unknown')

    def selection_changed(self):
        owner = self.owner
        code = self.selected_locale()
        local, remote = self.rows.get(code, (None, None))
        owner.installed_language_list.setCurrentRow(-1)
        for row in range(owner.installed_language_list.count()):
            if owner.installed_language_list.item(row).data(Qt.ItemDataRole.UserRole) == code:
                owner.installed_language_list.setCurrentRow(row)
                break
        owner.available_language_combo.setCurrentIndex(owner.available_language_combo.findData(code))
        owner._language_catalog_selection_changed()
        owner.language_remove_button.setEnabled(bool(local) and not local.get('builtin') and code not in {
            owner.translator.locale, str(owner.language_combo.currentData() or '')})
        if not remote:
            owner.language_catalog_details.setText(self.tr('local_only', 'Installed locally; no catalog entry.') if local else '')
            owner.language_catalog_install_button.setEnabled(False)
        else:
            busy = getattr(owner, '_language_download_thread', None)
            if busy is not None and busy.is_alive():
                owner.language_catalog_install_button.setEnabled(False)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() and url.toLocalFile().lower().endswith('.json') for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.isLocalFile() and url.toLocalFile().lower().endswith('.json')]
        if paths:
            self.owner._language_files_dropped(paths)
            event.acceptProposedAction()
