"""Real Qt bounded reports and production bulk-import integration checks."""
import ast
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPlainTextEdit, QWidget
from chi_rho_studio.import_results import ImportResultStatus
from chi_rho_studio.package_messages import package_error_text


class Translator:
    def tr(self, key, default, **values):
        return default.format(**values)

    def hymn_import_aliases(self):
        return {}


ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
SETTINGS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')


def method(name, namespace):
    namespace['package_error_text'] = package_error_text
    node = next(n for n in SETTINGS.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])),
                 '<production import method>', 'exec'), namespace)
    return namespace[name]


class ResultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.widget = ImportResultStatus(Translator())
        self.addCleanup(self.widget.close)

    def test_large_batch_does_not_grow_status_and_all_names_remain_available(self):
        self.widget.set_result('Import', completed=['First'])
        height = self.widget.sizeHint().height()
        names = [f'Card {i}' for i in range(300)]
        self.widget.set_result('Import', completed=names)
        # A wider count may wrap once; imported names must never add rows.
        self.assertLessEqual(self.widget.sizeHint().height(),
                             height + self.widget.fontMetrics().lineSpacing())
        self.assertIn('300', self.widget.text())
        self.assertNotIn('Card 299', self.widget.text())
        dialog = self.widget.create_details_dialog()
        self.addCleanup(dialog.close)
        text = dialog.findChild(QPlainTextEdit)
        self.assertTrue(text.isReadOnly())
        self.assertIn('Card 299', text.toPlainText())
        self.assertLessEqual(dialog.height(), 500)

    def test_failures_and_notices_open_one_combined_report_and_are_plain_text(self):
        with patch.object(self.widget, 'show_details') as show:
            self.widget.set_result('Import', completed=['Good'], reused=['Known'],
                declined=['Declined'], skipped=['Existing image'], failures=['<b>Bad</b>'], notices=['Needs review'])
            show.assert_called_once()
        dialog = self.widget.create_details_dialog()
        self.addCleanup(dialog.close)
        self.assertIn('<b>Bad</b>', dialog.findChild(QPlainTextEdit).toPlainText())
        for heading in ['Added', 'Already in library', 'Declined', 'Skipped', 'Failed', 'Notices']:
            self.assertIn(heading, dialog.findChild(QPlainTextEdit).toPlainText())

    def test_declined_skipped_and_reused_are_independent_and_do_not_open_report(self):
        with patch.object(self.widget, 'show_details') as show:
            self.widget.set_result('Import', reused=['Known hymn'],
                                   declined=['Canceled package'], skipped=['Existing image'])
            show.assert_not_called()
        report = self.widget._report[2]
        for text in ('Already in library (1)\nKnown hymn',
                     'Declined (1)\nCanceled package',
                     'Skipped (1)\nExisting image'):
            self.assertIn(text, report)
        self.assertIn('Added: 0; declined: 1; failed: 0.', self.widget.text())
        self.assertIn('Already in library: 1.', self.widget.text())
        self.assertIn('Skipped: 1.', self.widget.text())

    def test_decline_count_only_appears_when_the_importer_supports_it(self):
        self.widget.set_result('Hymns', reused=['Existing hymn'])
        self.assertNotIn('declined', self.widget.text().lower())
        self.assertIn('Already in library: 1.', self.widget.text())
        self.widget.set_result('Media', completed=['New image'])
        self.assertEqual(self.widget.text(), 'Added: 1; failed: 0.')
        self.widget.set_result('Packages', installed=True, declined=[])
        self.assertEqual(self.widget.text(), 'Installed: 0; declined: 0; failed: 0.')

    def test_on_demand_report_preserves_inline_status_and_opens_only_on_request(self):
        self.widget.label.setText("Status: Unable to Check")
        detail = r"Check C:\new\{file}" + "\n<raw>& details"
        with patch.object(QDialog, "exec", return_value=0) as execute:
            self.widget.set_details("Catalog", "Unable to refresh", detail)
            execute.assert_not_called()
            self.assertEqual(self.widget.text(), "Status: Unable to Check")
            self.assertFalse(self.widget.details_button.isHidden())
            self.widget.details_button.click()
            execute.assert_called_once()
        dialog = self.widget.create_details_dialog()
        self.addCleanup(dialog.close)
        text = dialog.findChild(QPlainTextEdit)
        self.assertTrue(text.isReadOnly())
        self.assertEqual(text.toPlainText(), detail)
        text.selectAll()
        self.assertEqual(text.textCursor().selection().toPlainText(), detail)

    def test_later_status_clears_stale_report_and_button(self):
        self.widget.set_result('Import', completed=['Earlier'])
        self.widget.setText('Saved item')
        self.assertTrue(self.widget.details_button.isHidden())
        self.assertIsNone(self.widget.create_details_dialog())

    def test_reopening_details_uses_snapshot_and_button_opens_dialog(self):
        names = ['Original']
        self.widget.set_result('Import', completed=names)
        names.append('Later mutation')
        with patch.object(QDialog, 'exec', return_value=0) as execute:
            self.widget.details_button.click()
            execute.assert_called_once()
        dialog = self.widget.create_details_dialog()
        self.addCleanup(dialog.close)
        self.assertNotIn('Later mutation', dialog.findChild(QPlainTextEdit).toPlainText())


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def status(self):
        status = ImportResultStatus(Translator())
        self.addCleanup(status.close)
        status.show_details = lambda: None
        return status

    def settings(self):
        return SimpleNamespace(translator=Translator(),guest_mode=False,
            workspace=SimpleNamespace(paths=SimpleNamespace(imports=Path('/imports'))),
            _dialog_initial_path=lambda *a: '', _remember_dialog_selection=lambda *a: None,
            parent_window=None)

    def test_thirty_scene_packages_report_all_results_without_inline_name_list(self):
        status = self.status()
        settings = self.settings()
        settings.scene_package_status = status
        settings.refresh_scene_components = lambda: None
        settings._scene_package_manifest_from_archive = lambda p: {'package_type': 'card', 'id': Path(p).stem}
        settings.template_manager = SimpleNamespace(guest_root=None,list_cards=lambda: [],
            install=lambda p, *a, **kw: {'name': p.stem, 'id': p.stem, 'theme_compatibility': 'full'})
        namespace = dict(Path=Path, json=json, zipfile=zipfile,
            QFileDialog=SimpleNamespace(getOpenFileNames=lambda *a: ([f'/Card{i}.zip' for i in range(30)], '')),
            TemplateManager=SimpleNamespace(graphics_demand=lambda manifest: 'low'))
        method('_install_scene_packages', namespace)(settings)
        self.assertIn('Installed: 30', status.text())
        self.assertIn('Card29', status._report[2])
        self.assertNotIn('Card29', status.text())

    def test_collection_skips_and_completed_images_are_counted_individually(self):
        status = self.status()
        settings = self.settings()
        settings.scene_package_status = status
        settings.refresh_scene_components = lambda: None
        settings._scene_package_manifest_from_archive = lambda p: {'schema': 'chi-rho-studio.image-collection'}
        settings.template_manager = SimpleNamespace(guest_root=None,list_scene_images=lambda role: [],
            inspect_image_collection=lambda p: {'items': [{'id': 'new', 'type': 'card', 'title': 'New'},
                                                         {'id': 'old', 'type': 'card', 'title': 'Old'}]},
            install_image_collection=lambda *a, **kw: [{'id': 'new', 'name': 'New'}])
        namespace = dict(Path=Path, json=json, zipfile=zipfile,
            QFileDialog=SimpleNamespace(getOpenFileNames=lambda *a: (['/collection.zip'], '')))
        method('_install_scene_packages', namespace)(settings)
        self.assertIn('Installed: 1; declined: 0; failed: 0. Skipped: 1.', status.text())
        self.assertIn('Old', status._report[2])
        self.assertIn('New images start disabled', status._report[2])

    def test_declining_worker_permission_reports_declined_without_installing(self):
        status = self.status()
        settings = self.settings()
        settings.scene_package_status = status
        settings.refresh_scene_components = lambda: None
        settings._scene_package_manifest_from_archive = lambda p: {
            'package_type': 'background', 'id': 'worker', 'worker_script': 'draw.js'}
        def unexpected_install(*args, **kwargs):
            self.fail('Declined worker must not be installed')
        settings.template_manager = SimpleNamespace(guest_root=None,list_backgrounds=lambda: [], install=unexpected_install)
        namespace = dict(Path=Path, json=json, zipfile=zipfile,
            QFileDialog=SimpleNamespace(getOpenFileNames=lambda *a: (['/worker.zip'], '')),
            TemplateManager=SimpleNamespace(graphics_demand=lambda manifest: 'low'),
            QMessageBox=SimpleNamespace(warning=lambda *a: 2, StandardButton=SimpleNamespace(Yes=1, No=2)))
        method('_install_scene_packages', namespace)(settings)
        self.assertIn('Installed: 0; declined: 1; failed: 0.', status.text())
        self.assertNotIn('Skipped', status._report[2])
        self.assertIn('Declined (1)', status._report[2])
        self.assertIn('worker.zip', status._report[2])

    def test_direct_image_batch_reports_success_and_failure(self):
        status = self.status()
        settings = self.settings()
        settings.scene_package_status = status
        settings._refresh_settings_scene_packages = lambda **kw: None
        def import_image(path, *args, **kwargs):
            if path.name == 'bad.png':
                raise ValueError('Unreadable image')
            return {'id': 'good', 'name': 'Good image'}
        settings.template_manager = SimpleNamespace(guest_root=None,import_scene_image=import_image)
        namespace = dict(Path=Path,
            QFileDialog=SimpleNamespace(getOpenFileNames=lambda *a: (['/good.png', '/bad.png'], '')),
            QInputDialog=SimpleNamespace(getItem=lambda *a: ('Card Image', True),
                                        getText=lambda *a: ('Author', True)))
        method('_settings_add_scene_images', namespace)(settings)
        self.assertIn('Added: 1; failed: 1.', status.text())
        self.assertIn('bad.png: Unreadable image', status._report[2])
        self.assertIn('Good image', status._report[2])

    def test_hymn_import_preserves_reused_failures_warnings_and_format_example(self):
        status = self.status()
        settings = self.settings()
        settings.hymn_library_status = status
        settings._invalidate_appearance_hymn_preview = lambda: None
        settings._refresh_settings_hymn_results = lambda **kw: None
        settings.hymn_database = SimpleNamespace(
            import_hymnal_zip=lambda *a, **kw: ([1, 2], [3], ['Bad hymn'], ['Review title']),
            get=lambda identity: {'title': f'Hymn {identity}'})
        namespace = dict(Path=Path, sqlite3=sqlite3)
        method('_settings_import_hymn_paths', namespace)(settings, [Path('hymnal.zip')])
        for fragment in ['Added: 2', 'failed: 1', 'Already in library: 1', 'Notices: 1']:
            self.assertIn(fragment, status.text())
        self.assertIn('hymnal.zip: Bad hymn', status._report[2])
        self.assertIn('Hymn 3', status._report[2])
        self.assertTrue(callable(status._report[3]))

    def test_media_all_failures_replace_previous_success_report(self):
        status = self.status()
        status.set_result('Earlier', completed=['Old'])
        self.assertIn('Old', status._report[2])
        settings = self.settings()
        settings.settings_media_status = status
        library = SimpleNamespace(root=Path('/library'), list_items=Mock(return_value=[]))
        settings._settings_media_managed_library = lambda: library
        settings._checked_settings_media_ids = lambda: []
        namespace = dict(Path=Path, VIDEO_EXTENSIONS={'.mp4'}, IMAGE_EXTENSIONS={'.png'},
            HTML_PACKAGE_EXTENSIONS={'.zip'}, QApplication=QApplication,
            QFileDialog=SimpleNamespace(getOpenFileNames=lambda *a: (['/bad1.bin', '/bad2.bin'], '')))
        settings._media_import_kind = method('_media_import_kind', namespace).__func__
        method('_settings_import_media', namespace)(settings)
        library.list_items.assert_called_once_with()
        self.assertIn('Added: 0; failed: 2.', status.text())
        self.assertIn('bad1.bin: unsupported media type', status._report[2])
        self.assertIn('bad2.bin: unsupported media type', status._report[2])
        self.assertNotIn('Old', status._report[2])


if __name__ == '__main__':
    unittest.main()
