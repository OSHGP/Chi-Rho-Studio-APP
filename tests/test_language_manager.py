import unittest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget, QListWidget, QListWidgetItem, QComboBox, QPushButton, QLabel
from chi_rho_studio.download import DownloadCancelled
from chi_rho_studio.download_messages import download_error_text, download_failure_payload
from chi_rho_studio.language_manager import LanguageManager, inventory

app = QApplication.instance() or QApplication([])

class Translator:
    locale = 'en-US'
    def tr(self, key, fallback, **kw):
        return fallback.format(**kw)
    def locale_details(self):
        return [dict(locale='en-US', name='English', version='1', builtin=True, native_review='reviewed'),
                dict(locale='ru-RU', name='русский', version='1', builtin=False),
                dict(locale='he-IL', name='עברית', version='test', builtin=False)]

class Owner(QWidget):
    def __init__(self):
        super().__init__()
        self.translator = Translator()
        self._installed_languages = {info['locale']: info for info in self.translator.locale_details()}
        self._language_catalog_entries = [dict(locale='ru-RU', name='русский', version='2'), dict(locale='de-DE', name='Deutsch', version='1')]
        self.installed_language_list = QListWidget(self)
        for row in self.translator.locale_details():
            item = QListWidgetItem(row['name'])
            item.setData(Qt.ItemDataRole.UserRole, row['locale'])
            self.installed_language_list.addItem(item)
        self.available_language_combo = QComboBox(self)
        for row in self._language_catalog_entries:
            self.available_language_combo.addItem(row['name'], row['locale'])
        self.language_combo = QComboBox(self)
        self.language_combo.addItem('English','en-US')
        for name in ['language_import_button', 'language_catalog_install_button', 'language_remove_button', 'language_refresh_button']:
            setattr(self, name, QPushButton(self))
        self.language_catalog_details = QLabel(self)
    def _language_catalog_state(self, row):
        return 'update' if row['locale']=='ru-RU' else 'available'
    def _language_catalog_state_text(self, state):
        return state
    def _language_catalog_selection_changed(self):
        self.language_catalog_install_button.setEnabled(self.available_language_combo.currentIndex()>=0)

class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.owner = Owner()
        self.widget = LanguageManager(self.owner)
        self.widget.rebuild()
    def tearDown(self):
        self.owner.close()
    def select(self, code):
        for row in range(self.widget.table.rowCount()):
            if self.widget.table.item(row,0).data(Qt.ItemDataRole.UserRole)==code:
                self.widget.table.selectRow(row)
                return
        self.fail(code)
    def test_inventory_keeps_local_import_and_merges_catalog(self):
        self.assertEqual(self.widget.table.rowCount(),4)
        self.assertEqual(len(inventory(self.owner.translator.locale_details(), self.owner._language_catalog_entries)),4)
    def test_native_english_code_search_and_clear(self):
        for query in ['русский','Russian','ru-RU']:
            self.widget.search.setText(query)
            self.assertEqual(self.widget.table.rowCount(),1)
        self.widget.search.clear()
        self.assertEqual(self.widget.table.rowCount(),4)
    def test_selection_routes_existing_install_and_remove_paths(self):
        self.select('ru-RU')
        self.assertEqual(self.owner.available_language_combo.currentData(),'ru-RU')
        self.assertEqual(self.owner.installed_language_list.currentItem().data(Qt.ItemDataRole.UserRole),'ru-RU')
        self.assertTrue(self.owner.language_catalog_install_button.isEnabled())
        self.assertTrue(self.owner.language_remove_button.isEnabled())
        self.select('de-DE')
        self.assertTrue(self.owner.language_catalog_install_button.isEnabled())
        self.assertFalse(self.owner.language_remove_button.isEnabled())
        self.select('he-IL')
        self.assertFalse(self.owner.language_catalog_install_button.isEnabled())
        self.assertTrue(self.owner.language_remove_button.isEnabled())
    def test_builtin_and_pending_active_are_protected(self):
        self.select('en-US')
        self.assertFalse(self.owner.language_remove_button.isEnabled())
        self.owner.language_combo.addItem('Russian','ru-RU')
        self.owner.language_combo.setCurrentIndex(1)
        self.select('ru-RU')
        self.assertFalse(self.owner.language_remove_button.isEnabled())
    def test_filtering_selected_row_clears_action_target(self):
        self.select('ru-RU')
        self.widget.filters['installed'].setChecked(False)
        self.widget.filters['update'].setChecked(False)
        self.assertEqual(self.widget.selected_locale(),'')
        self.assertFalse(self.owner.language_remove_button.isEnabled())
        self.assertFalse(self.owner.language_catalog_install_button.isEnabled())
        self.assertIsNone(self.owner.installed_language_list.currentItem())
        self.assertEqual(self.owner.available_language_combo.currentIndex(),-1)
    def test_installed_filter_includes_installed_updates(self):
        self.widget.filters['available'].setChecked(False)
        self.widget.filters['update'].setChecked(False)
        self.assertEqual(self.widget.table.rowCount(),3)

    def test_empty_and_all_filters_count(self):
        for action in self.widget.filters.values(): action.setChecked(False)
        self.assertEqual(self.widget.table.rowCount(),0)
        self.widget.reset_filters()
        self.assertEqual(self.widget.count.text(),'4 shown / 4 languages')
    def test_rebuild_keeps_visible_selection(self):
        self.select('he-IL')
        self.widget.rebuild()
        self.assertEqual(self.widget.selected_locale(),'he-IL')
    def test_review_unknown_without_metadata_and_readonly(self):
        self.select('en-US')
        self.assertEqual(self.widget.table.item(self.widget.table.currentRow(),7).text(),'Reviewed')
        self.select('ru-RU')
        self.assertEqual(self.widget.table.item(self.widget.table.currentRow(),7).text(),'Unknown')
        self.assertEqual(self.widget.table.editTriggers(),self.widget.table.EditTrigger.NoEditTriggers)

    def test_all_checkbox_tracks_children_both_directions(self):
        self.widget.all_filter.setChecked(False)
        self.assertTrue(all(not a.isChecked() for a in self.widget.filters.values()))
        self.assertEqual(self.widget.table.rowCount(),0)
        self.widget.all_filter.setChecked(True)
        self.assertEqual(self.widget.table.rowCount(),4)
        self.widget.filters['installed'].setChecked(False)
        self.assertFalse(self.widget.all_filter.isChecked())
        self.widget.filters['installed'].setChecked(True)
        self.assertTrue(self.widget.all_filter.isChecked())

    def test_header_sort_preserves_action_target_and_rebuild_order(self):
        self.select('ru-RU')
        self.widget.table.sortItems(1, Qt.SortOrder.DescendingOrder)
        self.assertEqual(self.widget.table.item(0,1).text(),'Russian')
        self.assertEqual(self.widget.selected_locale(),'ru-RU')
        self.widget.rebuild()
        self.assertEqual(self.widget.table.item(0,1).text(),'Russian')
        self.assertEqual(self.widget.selected_locale(),'ru-RU')
        self.assertEqual(self.owner.available_language_combo.currentData(),'ru-RU')

    def test_version_sort_numeric(self):
        self.owner._language_catalog_entries += [dict(locale='fr-FR', name='Français', version='1.0.10'),dict(locale='es-ES',name='Español',version='1.0.9')]
        self.widget.rebuild()
        self.widget.table.sortItems(5, Qt.SortOrder.AscendingOrder)
        codes=[self.widget.table.item(row,3).text() for row in range(self.widget.table.rowCount())]
        self.assertLess(codes.index('es-ES'),codes.index('fr-FR'))

    def test_refresh_list_is_not_in_action_row(self):
        self.assertTrue(self.owner.language_refresh_button.isHidden())

class RefreshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ast
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        source = root / "chi_rho_studio" / "main_window.py"
        tree = ast.parse(source.read_bytes())
        names = {
            "_refresh_language_catalog", "_language_catalog_refresh_completed",
            "_language_catalog_refresh_failed", "_show_settings_action_feedback",
        }
        functions=[node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name in names]
        cls.methods={}
        for node in functions:
            namespace = {
                "download_error_text": download_error_text,
                "download_failure_payload": download_failure_payload,
            }
            exec(compile(ast.Module(body=[node],type_ignores=[]),'refresh-method','exec'),namespace)
            cls.methods[node.name]=namespace[node.name]
    def test_offline_keeps_cached_entries_and_uses_footer(self):
        from functools import partial
        from unittest.mock import Mock

        owner = Mock()
        owner.translator = Translator()
        owner._language_catalog_entries = [{"locale": "ru-RU"}]
        owner._settings_action_feedback_timer = None
        timer = Mock()
        show_feedback = self.methods["_show_settings_action_feedback"]
        show_feedback.__globals__["QTimer"] = Mock(return_value=timer)
        owner._show_settings_action_feedback = partial(show_feedback, owner)

        self.methods["_language_catalog_refresh_failed"](owner, "network unavailable")

        self.assertEqual(owner._language_catalog_entries, [{"locale": "ru-RU"}])
        owner.language_catalog_refresh_button.setEnabled.assert_called_once_with(True)
        owner.language_catalog.mark_refresh_failed.assert_called_once_with()
        owner._refresh_language_catalog_time_labels.assert_called_once_with()
        owner._populate_language_catalog.assert_not_called()
        owner.settings_action_status.setText.assert_called_once_with(
            "Could not refresh language catalog. Showing installed languages and cached results."
        )
        owner.settings_action_status.setVisible.assert_called_once_with(True)
        timer.setSingleShot.assert_called_once_with(True)
        timer.start.assert_called_once_with(8000)
        owner.language_catalog_report.set_details.assert_called_once_with(
            "Language Catalog",
            "Could not refresh language catalog. Showing installed languages and cached results.",
            "network unavailable",
        )
        report_calls = owner.language_catalog_report.mock_calls.copy()

        clear_footer = timer.timeout.connect.call_args.args[0]
        clear_footer()
        owner.settings_action_status.setText.assert_called_with("")
        owner.settings_action_status.setVisible.assert_called_with(False)
        timer.start.assert_called_once_with(8000)
        self.assertEqual(owner.language_catalog_report.mock_calls, report_calls)
    def test_success_refreshes_table_and_footer(self):
        from unittest.mock import Mock
        owner=Mock();owner.translator=Translator();owner.language_catalog.entries.return_value=[{'locale':'de-DE'}]
        self.methods['_language_catalog_refresh_completed'](owner, {"status": "updated"})
        self.assertEqual(owner._language_catalog_entries,[{'locale':'de-DE'}])
        owner._populate_language_catalog.assert_called_once()
        owner._show_settings_action_feedback.assert_called_once_with("Language list and catalog refreshed.")
        owner.language_catalog_report.set_details.assert_called_once_with(
            "Language Catalog", "Language list and catalog refreshed.",
            "Status: Updated\nCatalog entries: 1",
        )
        owner.language_catalog_report.show_details.assert_not_called()
    def test_refresh_rescans_locals_before_worker_and_guards_duplicate(self):
        from unittest.mock import Mock

        refresh = self.methods["_refresh_language_catalog"]
        owner = Mock()
        owner.translator = Translator()
        owner._language_catalog_refresh_thread = None
        url = "https://example.invalid/languages.json"
        owner.language_catalog_url_entry.text.return_value = url
        owner.language_catalog.refresh_from_url.side_effect = OSError("offline")
        signals = Mock()
        create_signals = Mock(return_value=signals)
        worker = Mock()
        worker.is_alive.return_value = True

        def start_worker(_target, *, name):
            owner._refresh_installed_languages.assert_called_once_with()
            owner.language_catalog_refresh_button.setEnabled.assert_called_once_with(False)
            return worker

        start_download_worker = Mock(side_effect=start_worker)
        refresh.__globals__.update(
            CatalogRefreshSignals=create_signals,
            DownloadCancelled=DownloadCancelled,
            start_download_worker=start_download_worker,
        )

        refresh(owner)

        target = start_download_worker.call_args.args[0]
        start_download_worker.assert_called_once_with(target, name="chi-rho-language-catalog")
        self.assertIs(owner._language_catalog_refresh_thread, worker)
        signals.completed.connect.assert_called_once_with(owner._language_catalog_refresh_completed)
        signals.failed.connect.assert_called_once_with(owner._language_catalog_refresh_failed)
        target()
        owner.language_catalog.refresh_from_url.assert_called_once_with(url)
        signals.failed.emit.assert_called_once_with("offline")
        signals.completed.emit.assert_not_called()

        refresh(owner)

        worker.is_alive.assert_called_once_with()
        owner._refresh_installed_languages.assert_called_once_with()
        create_signals.assert_called_once_with()
        start_download_worker.assert_called_once_with(target, name="chi-rho-language-catalog")


if __name__ == "__main__":
    unittest.main()
