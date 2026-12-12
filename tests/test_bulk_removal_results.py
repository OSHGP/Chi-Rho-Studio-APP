"""Bounded removal UI and the three production removal handlers."""
import ast
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QPlainTextEdit
from chi_rho_studio.import_results import ImportResultStatus, confirm_library_removal
from test_bulk_import_results import Translator, method


class RemovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def status(self):
        status = ImportResultStatus(Translator())
        self.addCleanup(status.close)
        status.show_details = Mock()
        return status

    def test_large_success_report_is_bounded_reopenable_and_plain_text(self):
        status = self.status()
        names = [f'<b>Item {i}</b>' for i in range(300)]
        status.set_removal_result('Remove', removed=names)
        names.append('After snapshot')
        self.assertEqual(status.text(), 'Removed: 300; failed: 0.')
        status.show_details.assert_not_called()
        for _ in range(2):
            dialog = status.create_details_dialog()
            self.addCleanup(dialog.close)
            text = dialog.findChild(QPlainTextEdit)
            self.assertTrue(text.isReadOnly())
            self.assertIn('<b>Item 299</b>', text.toPlainText())
            self.assertNotIn('After snapshot', text.toPlainText())
            self.assertLessEqual(dialog.height(), 500)
            dialog.resize(400, 250)
            dialog.show()
            self.app.processEvents()
            self.assertGreater(text.verticalScrollBar().maximum(), 0)

    def test_mixed_and_all_failed_reports_replace_import_and_open_once(self):
        status = self.status()
        status.set_result('Import', completed=['Old import'])
        status.set_removal_result('Remove', removed=['Good'], skipped=['Missing'], failures=['Bad: denied'])
        self.assertEqual(status.text(), 'Removed: 1; failed: 1. Skipped: 1.')
        status.show_details.assert_called_once()
        self.assertNotIn('Old import', status._report[2])
        status.show_details.reset_mock()
        status.set_removal_result('Remove', failures=['Other: denied'])
        self.assertEqual(status.text(), 'Removed: 0; failed: 1.')
        self.assertNotIn('Good', status._report[2])
        status.show_details.assert_called_once()
        status.setText('Updated')
        self.assertIsNone(status.create_details_dialog())
        self.assertTrue(status.details_button.isHidden())

    def test_confirmation_uses_scrollable_literal_names_and_defaults_to_no(self):
        parent = self.status()
        def inspect(dialog):
            self.assertEqual(dialog.windowTitle(), 'Remove')
            dialog.show()
            self.app.processEvents()
            text = dialog.findChild(QPlainTextEdit)
            self.assertTrue(text.isReadOnly())
            self.assertIn('<b>Item 299</b>', text.toPlainText())
            self.assertLessEqual(dialog.height(), 500)
            buttons = dialog.findChild(QDialogButtonBox)
            self.assertTrue(buttons.button(QDialogButtonBox.StandardButton.No).isDefault())
            return QDialog.DialogCode.Rejected
        with patch.object(QDialog, 'exec', new=inspect):
            self.assertFalse(confirm_library_removal(parent, Translator(), 'Remove', 'Continue?',
                             [f'<b>Item {i}</b>' for i in range(300)]))
        with patch.object(QDialog, 'exec', return_value=QDialog.DialogCode.Accepted):
            self.assertTrue(confirm_library_removal(parent, Translator(), 'Remove', 'Continue?', ['One']))

    def hymn_settings(self):
        status = self.status()
        keys = [('host', i) for i in range(1, 4)]
        database = SimpleNamespace(delete=Mock(side_effect=[None, sqlite3.Error('denied')]))
        settings = SimpleNamespace(translator=Translator(), hymn_library_status=status,
            _checked_settings_hymn_keys=lambda: keys,
            _settings_hymn_is_read_only=lambda key: False,
            _settings_hymn_record_for_key=lambda key: {'title': f'Hymn {key[1]}'},
            _settings_hymn_database_for_source=lambda source: database,
            _invalidate_appearance_hymn_preview=Mock(),
            _refresh_settings_hymn_results=lambda **kw: status.setText('Refreshed'))
        return settings, database

    def test_hymn_partial_failure_preserves_refresh_and_captured_names(self):
        settings, database = self.hymn_settings()
        database.delete.side_effect = [None, sqlite3.Error('denied'), None]
        confirm = Mock(return_value=True)
        method('_settings_delete_hymn', dict(sqlite3=sqlite3, confirm_library_removal=confirm))(settings)
        self.assertEqual(settings.hymn_library_status.text(), 'Removed: 2; failed: 1.')
        self.assertIn('Hymn 2: denied', settings.hymn_library_status._report[2])
        self.assertTrue(settings._hymn_library_changed)
        settings._invalidate_appearance_hymn_preview.assert_called_once()
        self.assertEqual(confirm.call_args.args[-1], ['Hymn 1', 'Hymn 2', 'Hymn 3'])

    def test_hymn_read_only_and_missing_database_are_not_deleted(self):
        settings, database = self.hymn_settings()
        settings._settings_hymn_is_read_only = lambda key: key[1] == 1
        settings._settings_hymn_database_for_source = lambda source: None
        method('_settings_delete_hymn', dict(sqlite3=sqlite3, confirm_library_removal=lambda *a: True))(settings)
        database.delete.assert_not_called()
        self.assertEqual(settings.hymn_library_status.text(), 'Removed: 0; failed: 0. Skipped: 2.')
        self.assertNotIn('Hymn 1', settings.hymn_library_status._report[2])

    def media_settings(self, protected=False):
        status = self.status()
        records = {name: {'id': name, 'title': name, 'kind': 'image'} for name in ('Good', 'Bad', 'Gone')}
        library = SimpleNamespace(get=records.get, logical_item_ids=lambda key: [key],
            remove_logical_item=Mock(side_effect=[True, OSError('denied'), False]))
        parent = SimpleNamespace(_register_detached_media=Mock(return_value='previous'),
                                 _restore_detached_media_registration=Mock())
        settings = SimpleNamespace(translator=Translator(), settings_media_status=status,
            _settings_media_source_writable=lambda source: True,
            _settings_media_managed_source=lambda: 'host',
            _settings_media_managed_library=lambda: library,
            _checked_settings_media_ids=lambda: list(records),
            _settings_media_item_queue_protected=lambda *a: protected,
            parent_window=parent,
            _refresh_settings_media_results=lambda **kw: status.setText('Refreshed'),
            _refresh_settings_media_dependents=Mock())
        return settings, library, parent

    def test_media_reports_partial_failure_and_preserves_queue_detachment_and_rollback(self):
        settings, library, parent = self.media_settings(protected=True)
        method('_settings_remove_media', dict(MediaLibraryError=ValueError,
                confirm_library_removal=lambda *a: True))(settings)
        self.assertEqual(settings.settings_media_status.text(), 'Removed: 1; failed: 1. Skipped: 1.')
        self.assertEqual([call.kwargs['delete_files'] for call in library.remove_logical_item.call_args_list],
                         [False, False, False])
        self.assertEqual(parent._register_detached_media.call_count, 3)
        self.assertEqual(parent._restore_detached_media_registration.call_count, 2)
        settings._refresh_settings_media_dependents.assert_called_once()
        self.assertTrue(settings._media_library_changed)

    def test_media_host_write_protection_blocks_confirmation_and_mutation(self):
        settings, library, parent = self.media_settings()
        settings._settings_media_source_writable = lambda source: False
        confirm = Mock()
        method('_settings_remove_media', dict(MediaLibraryError=ValueError,
                confirm_library_removal=confirm))(settings)
        confirm.assert_not_called()
        library.remove_logical_item.assert_not_called()

    def component_settings(self):
        status = self.status()
        components = [dict(package_type=kind, id=name, name=name, **extra)
            for kind, name, extra in [('background', 'Stock', {'built_in': True}),
             ('background', 'Host', {}), ('card', 'Guest', {'guest': True}),
             ('background_image', 'Image', {}), ('card', 'Bad', {})]]
        def remove(kind, key):
            if key == 'Bad':
                raise OSError('denied')
        manager = SimpleNamespace(remove=Mock(side_effect=remove), remove_guest=Mock(), remove_scene_image=Mock())
        parent = SimpleNamespace(_remove_scene_visual_thumbnail=Mock(), _repair_removed_scene_packages=Mock())
        settings = SimpleNamespace(translator=Translator(), scene_package_status=status,
            _checked_settings_scene_package_keys=lambda: [(c['package_type'], c['id']) for c in components],
            _scene_package_component=lambda kind, key: next(c for c in components if c['id'] == key),
            template_manager=manager, parent_window=parent,
            _repair_removed_scene_package_choices=Mock(),
            refresh_scene_components=lambda: status.setText('Refreshed'))
        return settings, manager, parent

    def test_components_report_images_guest_and_host_without_removing_stock(self):
        settings, manager, parent = self.component_settings()
        confirm = Mock(return_value=True)
        method('_remove_selected_scene_packages', dict(json=json, confirm_library_removal=confirm))(settings)
        self.assertEqual(settings.scene_package_status.text(), 'Removed: 3; failed: 1.')
        self.assertNotIn('Stock', confirm.call_args.args[-1])
        manager.remove_guest.assert_called_once_with('card', 'Guest')
        manager.remove_scene_image.assert_called_once_with('background_image', 'Image')
        expected = [('background', 'Host'), ('card', 'Guest')]
        settings._repair_removed_scene_package_choices.assert_called_once_with(expected)
        parent._repair_removed_scene_packages.assert_called_once_with(expected)

    def test_thumbnail_cleanup_notice_does_not_double_count_or_prevent_fallback_repair(self):
        settings, manager, parent = self.component_settings()
        parent._remove_scene_visual_thumbnail.side_effect = OSError('busy')
        method('_remove_selected_scene_packages', dict(json=json, confirm_library_removal=lambda *a: True))(settings)
        self.assertEqual(settings.scene_package_status.text(), 'Removed: 3; failed: 1. Notices: 2.')
        self.assertIn('Host: removed, but thumbnail cleanup failed: busy', settings.scene_package_status._report[2])
        parent._repair_removed_scene_packages.assert_called_once()
        settings, library, parent = self.media_settings(protected=True)
        library.get('Good')['kind'] = 'html'
        parent._remove_media_html_thumbnail = Mock(side_effect=OSError('busy'))
        method('_settings_remove_media', dict(MediaLibraryError=ValueError,
                confirm_library_removal=lambda *a: True))(settings)
        self.assertEqual(settings.settings_media_status.text(), 'Removed: 1; failed: 1. Skipped: 1. Notices: 1.')
        self.assertEqual(parent._restore_detached_media_registration.call_count, 2)

    def test_canceling_each_confirmation_leaves_library_and_previous_report_alone(self):
        for name in ('_settings_delete_hymn', '_settings_remove_media', '_remove_selected_scene_packages'):
            with self.subTest(handler=name):
                if name == '_settings_delete_hymn':
                    settings, adapter = self.hymn_settings()
                    status, mutation = settings.hymn_library_status, adapter.delete
                elif name == '_settings_remove_media':
                    settings, adapter, _ = self.media_settings()
                    status, mutation = settings.settings_media_status, adapter.remove_logical_item
                else:
                    settings, adapter, _ = self.component_settings()
                    status, mutation = settings.scene_package_status, adapter.remove
                status.set_result('Previous import', completed=['Keep report'])
                previous = status._report
                method(name, dict(sqlite3=sqlite3, json=json, MediaLibraryError=ValueError,
                                  confirm_library_removal=lambda *a: False))(settings)
                mutation.assert_not_called()
                self.assertEqual(status._report, previous)


if __name__ == '__main__':
    unittest.main()
