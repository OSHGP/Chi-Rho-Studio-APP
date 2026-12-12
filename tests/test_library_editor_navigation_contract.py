from pathlib import Path

source = Path('chi_rho_studio/main_window.py').read_text(encoding='utf-8')
templates = Path('chi_rho_studio/template_manager.py').read_text(encoding='utf-8')

# Shared save-and-move navigation stays inside one live dialog. Prev/Next must
# call navigation callbacks instead of ending/recreating the QDialog.
assert source.count('self.translator.tr("common.previous", "Prev")') >= 3
assert source.count('self.translator.tr("common.next", "Next")') >= 3
assert source.count('navigation_callback: Callable[[int, dict], dict | None] | None = None') >= 3
assert source.count('lambda _checked=False: self._navigate(-1)') >= 3
assert source.count('lambda _checked=False: self._navigate(1)') >= 3
assert 'LIBRARY_PREVIOUS_RESULT' not in source
assert 'LIBRARY_NEXT_RESULT' not in source

# Media: browse table + Details/Edit owns name changes; checkbox remains bulk-selection.
assert 'self.settings_media_edit_button = QPushButton(' in source
assert 'self.settings_media_edit_button.clicked.connect(self._settings_show_selected_media_details)' in source
assert '_settings_media_name_editors' not in source
assert 'settings_media_update_button' not in source
assert 'def load_media(' in source
assert 'self.load_media(**payload)' in source
assert 'def _settings_media_visible_ids(' in source
assert 'self, source: str | None = None' in source
assert 'def _settings_media_double_clicked(self, row: int, column: int) -> None:' in source
assert 'checked = set(self._checked_settings_media_ids())' in source
assert 'media_id = self._selected_settings_media_id()' in source

# Front library buttons rely on the tab context and use the same compact label.
assert 'self.i18n.tr("bible.manage_bibles", "Manage…")' in source
assert 'self.i18n.tr("hymns.manage_library", "Manage…")' in source
assert 'self.i18n.tr("media.manage_library", "Manage…")' in source

# Front Hymn Library: sort key stays in the combo; ascending/descending is
# explicitly controlled from the ☰ filter menu.
assert 'self.hymn_sort_combo = QComboBox()' in source
assert 'self.i18n.tr("hymns.sort_page_number", "Page Number"), "number"' in source
assert 'self.i18n.tr("hymns.title", "Title"), "title"' in source
assert 'self.i18n.tr("hymns.sort_first_line", "First Line"), "first_line"' in source
assert 'self.i18n.tr("hymns.author", "Author"), "author"' in source
assert 'self._hymn_sort_key = "number"' in source
assert 'self.hymn_sort_combo.activated.connect(self._hymn_sort_activated)' in source
assert 'def _hymn_sort_activated(self, index: int) -> None:' in source
assert 'self.hymn_sort_ascending_action = hymn_filter_menu.addAction(' in source
assert 'self.hymn_sort_descending_action = hymn_filter_menu.addAction(' in source
assert 'self._set_hymn_sort_descending(False)' in source
assert 'self._set_hymn_sort_descending(True)' in source
assert 'if selected != current:' in source
assert 'self._hymn_sort_descending = False' in source

# Details navigation captures the displayed table order once when the editor
# opens. A save may rebuild/re-sort the live table, but the open dialog keeps
# walking its captured list instead of recalculating between clicks.
assert 'visible_ids = self._settings_media_visible_ids(source_key)' in source
assert 'self._settings_hymn_visible_keys()' in source
assert 'visible_keys = self._settings_scene_package_visible_keys()' in source

# Hymns: the Details icon opens the real editor; visible/search order drives in-place Prev/Next.
assert 'def _settings_hymn_visible_ids(self) -> list[int]:' in source
assert 'def _selected_settings_hymn_key(self) -> tuple[str, int] | None:' in source
assert 'def _settings_hymn_visible_keys(self) -> list[tuple[str, int]]:' in source
assert 'def _settings_edit_hymn(' in source
assert 'self, hymn_id: int | tuple[str, int] | None = None' in source
assert 'def _load_hymn_record(' in source
assert 'self._load_hymn_record(**payload)' in source
assert 'table.setItem(row, 6, details_item)' in source
assert 'table.setCellWidget(row, 6, details_button)' in source
assert 'lambda _checked=False, item_key=hymn_key:' in source
assert 'self._settings_edit_hymn(item_key)' in source

# Backgrounds & Cards: no inline title editing; installed metadata edits are local;
# Prev/Next rebuild only the dialog body, not the top-level window.
assert 'QAbstractItemView.EditTrigger.NoEditTriggers' in source
assert 'self.scene_package_edit_button = QPushButton(' in source
assert 'def _settings_scene_package_visible_keys(self) -> list[tuple[str, str]]:' in source
assert 'def load_component(' in source
assert 'self.load_component(**payload)' in source
assert 'self.title_entry = QLineEdit(raw_title)' in source
assert 'self.author_entry = QLineEdit(str(self.component.get("author", "")))' in source
assert 'self.description_entry = QLineEdit(raw_description)' in source
assert 'self.keywords_entry = QLineEdit(' in source
assert 'update_component_metadata(' in source
assert 'def update_component_metadata(' in templates
assert 'entry["name"] = cleaned_name' in templates
assert 'entry["description"] = str(description or "").strip()[:1000]' in templates

print('Library editor/navigation contract tests passed.')
