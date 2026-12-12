"""Russian package errors/warnings through real dialogs and result boundaries."""
import ast
import json
import os
from pathlib import Path
import string
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.component_package_update_dialog import ComponentPackageUpdateDialog
from chi_rho_studio.html_package_update_dialog import HtmlPackageUpdateDialog
from chi_rho_studio.media_library import MediaLibraryError, _validate_html_package_resources
from chi_rho_studio.package_messages import (
    MESSAGE_TEMPLATES, package_error_text, package_warning_text,
)
from chi_rho_studio.template_manager import TemplateManager
import test_component_package_updates as components
import test_html_package_updates as html
import test_component_package_update_entrypoint as entry
import test_bulk_import_results as bulk

ROOT = Path(__file__).resolve().parents[1]
APP = QApplication.instance() or QApplication([])


class PackageMessageTests(unittest.TestCase):
    def setUp(self):
        self.ru = TranslationManager(ROOT / 'locales', 'ru-RU')
        self.en = TranslationManager(ROOT / 'locales', 'en-US')

    def test_every_registered_message_has_matching_locale_placeholders_and_formats(self):
        english = json.loads((ROOT/'locales/en-US.json').read_text())['package_messages']
        russian = json.loads((ROOT/'locales/ru-RU.json').read_text())['package_messages']
        def fields(value):
            return {name for _, name, _, _ in string.Formatter().parse(value) if name}
        for key, source in MESSAGE_TEMPLATES.items():
            with self.subTest(key=key):
                self.assertEqual(english[key], source)
                self.assertEqual(fields(source), fields(russian[key]))
                self.assertRegex(russian[key], '[А-Яа-я]')
                values = {name: 'Literal {braces}: каталог/<b>asset</b>.png' for name in fields(source)}
                message = source.format(**values)
                self.assertEqual(package_error_text(self.en, message), message)
                self.assertEqual(package_error_text(self.ru, message), russian[key].format(**values))

    def test_manifest_control_and_source_id_errors_translate_nested_reason(self):
        for raw in (
            'crs-scene.json control items[2].message: default must be within min and max.',
            'crs-scene.json control: entries must be JSON objects.',
            'crs-scene.json package_id: Package source ID must be 2-128 lowercase letters, numbers, dots, dashes or underscores.',
        ):
            text = package_error_text(self.ru, raw)
            self.assertIn('crs-scene.json', text)
            self.assertRegex(text, '[А-Яа-я]')
            self.assertNotIn('Technical details', text)
            self.assertNotIn('must be', text)
            self.assertNotIn('Технические сведения', text)

    def test_oversized_rights_document_is_rejected_with_localized_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = TemplateManager(root / 'installed', root / 'bundled')
            archive_path = root / 'package.zip'
            relative = 'Пакет {A}/NOTICE.md'
            with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(relative, b'x' * (2 * 1024 * 1024 + 1))
            with self.assertRaisesRegex(ValueError, 'Package rights document is too large') as raised:
                manager.install(archive_path)
            self.assertIn(str(Path(relative)), package_error_text(self.ru, raised.exception))
            self.assertIn('Документ о правах', package_error_text(self.ru, raised.exception))
            self.assertEqual(manager.list_backgrounds(), [])

    def test_outside_html_entry_is_rejected_with_localized_diagnostic(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / 'package'
            package.mkdir()
            outside = root / 'index.html'
            outside.write_text('<p>Outside</p>', encoding='utf-8')
            with self.assertRaisesRegex(MediaLibraryError, 'entry is outside') as raised:
                _validate_html_package_resources(package, outside)
            self.assertIn('за пределами пакета', package_error_text(self.ru, raised.exception))

    def test_warnings_translate_prose_but_preserve_authored_control_ids_and_values(self):
        name = '<b>rows[2].message</b> {Sunday}'
        removed = package_warning_text(self.ru, name + ': removed or changed control; previous value will not carry over.')
        self.assertTrue(removed.startswith(name + ': '))
        self.assertIn('не будет перенесено', removed)
        self.assertEqual(package_warning_text(self.ru, 'Animate: On -> Off'), 'Анимация: Вкл. -> Выкл.')
        self.assertEqual(package_warning_text(self.ru, 'Motion mode: scroll -> sway'), 'Режим движения: Прокрутка -> Покачивание')
        self.assertIn('больше не поддерживает', package_warning_text(self.ru, 'Animation: the incoming package no longer supports this capability.'))

    def test_unknown_error_and_json_keep_diagnostic_and_add_readable_explanation(self):
        for raw, reason in (
            ('Unexpected decoder failure: /tmp/English {Title}/<b>x</b>', 'Не удалось обработать пакет'),
            ('Expecting value: line 2 column 3 (char 4)', 'неверный JSON'),
            ("[Errno 13] Permission denied: '/tmp/path'", 'Нет доступа'),
        ):
            text = package_error_text(self.ru, raw)
            self.assertIn(reason, text)
            self.assertIn(raw, text)
        self.assertEqual(package_error_text(self.en, 'Unrecognized decoder error'), 'Unrecognized decoder error')

    def test_backend_diagnostic_catalog_coverage(self):
        """New parser/update errors must not quietly reintroduce English gaps."""
        def template(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            if isinstance(node, ast.JoinedStr):
                parts, fields = [], {}
                for part in node.values:
                    if isinstance(part, ast.Constant):
                        parts.append(part.value)
                    elif isinstance(part, ast.FormattedValue):
                        if isinstance(part.value, ast.Name) and part.value.id == 'CRS_SCENE_MANIFEST_FILENAME':
                            parts.append('crs-scene.json')
                        else:
                            expression = ast.unparse(part.value)
                            fields.setdefault(expression, chr(97 + len(fields)))
                            parts.append('{' + fields[expression] + '}')
                return ''.join(parts)
        known = set(MESSAGE_TEMPLATES.values()) | {
            'Could not read crs-scene.json: {a}', 'crs-scene.json package_id: {a}',
        }
        modules = ('component_package_updates', 'html_package_updates', 'image_collection_updates',
                   'image_collections', 'component_security', 'template_manager',
                   'html_scene_manifest', 'html_scene_values', 'package_origin', 'package_storage',
                   'media_library')
        for name in modules:
            tree = ast.parse((ROOT/'chi_rho_studio'/(name+'.py')).read_text())
            nodes = list(ast.walk(tree))
            if name == 'media_library':
                names = {'_validate_html_package_resources', '_copy_html_tree', '_extract_html_package_archive',
                         '_portable_relative', 'normalize_managed_record', 'source_path', '_normalize_item',
                         '_restore_html_security_approvals', 'import_html_package'}
                nodes = [node for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef) and fn.name in names
                         for node in ast.walk(fn)]
            for node in nodes:
                if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call) or not node.exc.args:
                    continue
                args = node.exc.args
                value = template(args[1] if getattr(node.exc.func, 'id', '') == '_control_error' and len(args)>1 else args[0])
                if value:
                    self.assertIn(value, known, (name, node.lineno, value))


class DialogLocalizationTests(unittest.TestCase):
    def setUp(self):
        self.ru = TranslationManager(ROOT / 'locales', 'ru-RU')
        self.dialogs = []
        self.addCleanup(self.close_dialogs)

    def finish(self, dialog):
        deadline = time.monotonic()+6
        while dialog._task is not None and time.monotonic()<deadline:
            APP.processEvents()
            time.sleep(.002)
        self.assertIsNone(dialog._task, 'Package worker did not finish')

    def close_dialogs(self):
        for dialog in self.dialogs:
            self.finish(dialog)
            dialog.dispose(); dialog.close(); dialog.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def fixture(self, cls):
        fixture = cls(methodName='runTest')
        fixture.setUp()
        # Close sessions/dialogs before temporary workspace cleanup.
        self.addCleanup(fixture.doCleanups)
        return fixture

    def dialog(self, cls, library, archive):
        dialog = cls(library, archive, self.ru)
        self.dialogs.append(dialog)
        self.finish(dialog)
        return dialog

    def test_background_and_card_missing_manifest_review(self):
        fixture = self.fixture(components.ComponentUpdateTests)
        archive = fixture.root/'English {Sunday} 名字.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('index.html', 'Hello')
        dialog = self.dialog(ComponentPackageUpdateDialog, fixture.manager, archive)
        self.assertIn('Пакет должен содержать ровно один файл manifest.json', dialog.details.toPlainText())
        self.assertNotIn('Expected one bounded', dialog.details.toPlainText())
        self.assertFalse(dialog.update_button.isEnabled())
        self.assertEqual(fixture.manager.list_backgrounds(), [])

    def test_media_missing_source_id_review(self):
        fixture = self.fixture(html.PackageUpdateTests)
        dialog = self.dialog(HtmlPackageUpdateDialog, fixture.library, fixture.archive(identity=None))
        self.assertIn('не указан постоянный package_id', dialog.details.toPlainText())
        self.assertNotIn('This ZIP', dialog.details.toPlainText())

    def test_background_reset_warning_and_failed_apply_use_russian(self):
        fixture = self.fixture(components.ComponentUpdateTests)
        item = fixture.manager.install(fixture.archive(), display_name='<b>English {Title}</b>')
        fixture.manager.update_component_visual_defaults('background', item['id'], dict(motion_angle=30))
        archive = fixture.archive(version='2', capabilities=dict(animation=False, angle_max=5))
        dialog = self.dialog(ComponentPackageUpdateDialog, fixture.manager, archive)
        dialog.table.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)
        self.assertIn('Угол: 30 -> 5', dialog.details.toPlainText())
        self.assertIn('<b>English {Title}</b>', dialog.details.toPlainText())
        self.assertFalse(dialog.update_button.isEnabled())
        dialog.accept_resets.setChecked(True)
        self.assertTrue(dialog.update_button.isEnabled())
        with patch.object(dialog.session, '_apply_one', side_effect=ValueError('Incoming package changed after review. Reopen Update Packages.')):
            dialog._apply()
            self.finish(dialog)
        self.assertIn('После проверки пакет обновления изменился', dialog.details.toPlainText())
        self.assertNotIn('Incoming package', dialog.details.toPlainText())
        self.assertEqual(fixture.manager.get_background(item['id'])['version'], '1')

    def test_media_removed_control_warning_requires_same_consent(self):
        fixture = self.fixture(html.PackageUpdateTests)
        fixture.add(controls=[html.TEXT])
        dialog = self.dialog(HtmlPackageUpdateDialog, fixture.library, fixture.archive(controls=[]))
        dialog.table.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)
        self.assertIn('message: элемент управления удалён', dialog.details.toPlainText())
        self.assertFalse(dialog.update_button.isEnabled())
        dialog.accept_resets.setChecked(True)
        self.assertTrue(dialog.update_button.isEnabled())

    def test_candidate_error_translated_in_row_and_details(self):
        fixture = self.fixture(components.ComponentUpdateTests)
        item = fixture.manager.install(fixture.archive())
        (fixture.target(item)/'manifest.json').unlink()
        dialog = self.dialog(ComponentPackageUpdateDialog, fixture.manager, fixture.archive(version='2'))
        row = dialog.table.topLevelItem(0)
        self.assertIn('Не найден необходимый файл', row.text(3))
        self.assertIn('Не найден необходимый файл', dialog.details.toPlainText())
        self.assertFalse(row.flags() & Qt.ItemFlag.ItemIsEnabled)

    def test_settings_update_summary_translates_raw_errors_preserving_names(self):
        fixture = entry.EntryTests(methodName='runTest')
        fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.settings.translator = self.ru
        module = sys.modules['chi_rho_studio.component_package_update_dialog']
        original = module.ComponentPackageUpdateDialog
        class FailedDialog(original):
            def __init__(self, *args):
                super().__init__(*args)
                self.updated_ids=[]
                self.result_report={'updated': [], 'failed': [('<b>English {Title}</b>', 'The package is already installed.')]}
                self.review_error='Expected one bounded manifest.json.'
        with patch.object(module, 'ComponentPackageUpdateDialog', FailedDialog):
            fixture.run_entry('/tmp/English {Sunday} 名字.zip')
        failures = fixture.settings._last_scene_package_update_failures
        self.assertTrue(failures[0].startswith('<b>English {Title}</b>: Пакет уже установлен.'))
        self.assertTrue(failures[1].startswith('English {Sunday} 名字.zip: Пакет должен содержать'))

    def test_install_result_translates_manifest_error(self):
        fixture = bulk.IntegrationTests(methodName='runTest')
        settings = fixture.settings()
        status = fixture.status()
        self.addCleanup(status.close)
        settings.translator=self.ru
        settings.scene_package_status=status
        settings.refresh_scene_components=lambda: None
        def invalid(_path):
            raise ValueError('The package must contain exactly one manifest.json.')
        settings._scene_package_manifest_from_archive=invalid
        settings.template_manager=SimpleNamespace(guest_root=None)
        namespace=dict(Path=Path,json=json,zipfile=zipfile,
            QFileDialog=SimpleNamespace(getOpenFileNames=lambda *a: (['/English {Sunday}.zip'],'')))
        bulk.method('_install_scene_packages',namespace)(settings)
        self.assertIn('English {Sunday}.zip: Пакет должен содержать', status._report[2])


if __name__ == '__main__':
    unittest.main()
