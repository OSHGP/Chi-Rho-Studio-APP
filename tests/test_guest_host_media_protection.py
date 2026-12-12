"""Host write protection and real portable archive boundary tests."""
import ast
import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAIN = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))


def method(class_name, name, scope=None):
    cls = next(n for n in MAIN.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    namespace = {} if scope is None else dict(scope)
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), node], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(ROOT / 'chi_rho_studio/main_window.py'), 'exec'), namespace)
    return namespace[name]


def nested(name, scope):
    cls = next(n for n in MAIN.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
    outer = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_settings_show_media_details')
    node = next(n for n in outer.body if isinstance(n, ast.FunctionDef) and n.name == name)
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), node], type_ignores=[])
    namespace = dict(scope)
    exec(compile(ast.fix_missing_locations(module), 'media_callbacks', 'exec'), namespace)
    return namespace[name]


def forbidden(*args, **kwargs):
    raise AssertionError('protected mutation path reached')


class ProtectionTests(unittest.TestCase):
    def test_host_guest_write_matrix(self):
        writable = method('SettingsDialog', '_settings_media_source_writable')
        for guest_mode, source, expected in [(False, 'host', True), (True, 'host', False), (True, 'guest', True), (False, 'unknown', False)]:
            self.assertEqual(writable(SimpleNamespace(guest_mode=guest_mode), source), expected)

    def test_host_save_bake_and_asset_callbacks_refuse_direct_calls(self):
        scope = {'self': SimpleNamespace(_settings_media_source_writable=lambda source: False),
                 'source_key': 'host', 'library': SimpleNamespace(editable_source_for=forbidden),
                 'save_current': forbidden}
        self.assertFalse(nested('save_current', scope)('id', {}))
        self.assertIsNone(nested('bake_current', scope)({}, {}))
        self.assertIsNone(nested('install_scene_image', scope)('id', Path('image.png')))
        self.assertIsNone(nested('install_scene_audio', scope)('id', Path('audio.mp3')))

    def test_read_only_navigation_keeps_preview_payload_without_saving(self):
        state = {'index': 0, 'media_id': 'first'}
        target = {'media': {'id': 'second'}}
        navigate = nested('navigate', {'read_only': True, 'save_current': forbidden,
                                      'state': state, 'visible_ids': ['first', 'second'],
                                      'payload_for': lambda index: target if index == 1 else None})
        self.assertIs(navigate(1, {'title': 'attempted edit'}), target)
        self.assertEqual(state['media_id'], 'second')

    def test_direct_relink_remove_and_host_video_defaults_are_blocked(self):
        settings = SimpleNamespace(_selected_settings_media_source=lambda: 'host',
                                   _settings_media_managed_source=lambda: 'host',
                                   _settings_media_source_writable=lambda source: False)
        method('SettingsDialog', '_settings_relink_media')(settings)
        method('SettingsDialog', '_settings_remove_media')(settings)
        main = SimpleNamespace(_is_guest_plan=lambda: True, _selected_media_source=lambda: 'host')
        method('MainWindow', '_save_selected_video_settings_as_defaults')(main)

    def test_read_only_dialog_rejects_save_and_direct_bake(self):
        results = []
        dialog = SimpleNamespace(read_only=True, done=results.append, _validate=forbidden, _scene_bake_callback=forbidden)
        qdialog = SimpleNamespace(DialogCode=SimpleNamespace(Rejected=0))
        method('MediaDetailsDialog', '_finish', {'QDialog': qdialog})(dialog, 1)
        method('MediaDetailsDialog', '_bake_scene')(dialog)
        self.assertEqual(results, [0])


# Load the complete production exporter without application-only relative imports.
# These tests have no Bible/Hymn/thumbnail resources; their adapters are unused.
EXPORT_TREE = ast.parse((ROOT / 'chi_rho_studio/service_plans.py').read_text(encoding='utf-8'))
EXPORT_TREE.body = [n for n in EXPORT_TREE.body if not (isinstance(n, ast.ImportFrom) and n.level)]
from chi_rho_studio.html_view_state import preset_default, view_definition
EXPORT = {'MediaLibraryError': ValueError,
          'preset_default': preset_default, 'view_definition': view_definition}
exec(compile(EXPORT_TREE, str(ROOT / 'chi_rho_studio/service_plans.py'), 'exec'), EXPORT)


class ArchiveTests(unittest.TestCase):
    def test_both_origins_export_published_html_and_required_asset_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            class Library:
                def __init__(self, label):
                    self.root = root / label
                    (self.root / 'published').mkdir(parents=True)
                    (self.root / 'source').mkdir()
                    (self.root / 'source' / 'private-editor.txt').write_text('source-only')
                    (self.root / 'published' / 'index.html').write_text('<img src="image.svg">')
                    (self.root / 'published' / 'image.svg').write_text('<svg/>')
                def get(self, key):
                    return {'id': key, 'kind': 'html', 'title': 'Published',
                            'source': {'type': 'local_html', 'root': 'published', 'entry_point': 'index.html'},
                            'crs_scene_bake': {'snapshot': 'provenance'}}
                def source_path(self, record):
                    return self.root / record['source']['root'] / record['source']['entry_point']
            target = root / 'guest-copy.chirho'
            EXPORT['save_service_plan'](target, name='Copy', app_version='test',
                queue=[{'type': 'media', 'media_id': 'same'}, {'type': 'media', 'media_id': 'same', '_guest_media': True}],
                media_library=Library('host'), guest_media_library=Library('guest'))
            with zipfile.ZipFile(target) as archive:
                names = archive.namelist()
                self.assertEqual(sum(n.endswith('/index.html') for n in names), 2)
                self.assertEqual(sum(n.endswith('/image.svg') for n in names), 2)
                self.assertFalse(any('private-editor' in n for n in names))
                self.assertNotIn(b'crs_scene_manifest', archive.read('manifest.json'))
                self.assertNotIn(b'_guest_media', archive.read('queue.json'))

    def test_editable_source_rejected_without_overwriting_existing_plan(self):
        for guest in (False, True):
            with self.subTest(guest=guest), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / 'existing.chirho'
                target.write_bytes(b'original plan')
                library = SimpleNamespace(get=lambda key: {'id': key, 'kind': 'html', 'crs_scene_manifest': {}}, source_path=forbidden)
                with self.assertRaisesRegex(EXPORT['ServicePlanError'], 'Editable CRS HTML'):
                    EXPORT['save_service_plan'](target, name='Copy', app_version='test',
                        queue=[{'type': 'media', 'media_id': 'source', '_guest_media': guest}],
                        media_library=library, guest_media_library=library)
                self.assertEqual(target.read_bytes(), b'original plan')


os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication, QLineEdit, QGroupBox, QPushButton
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, 'PySide6 unavailable')
class QtReadOnlyTests(unittest.TestCase):
    def test_edit_controls_disabled_without_disabling_preview_navigation(self):
        app = QApplication.instance() or QApplication([])
        h = SimpleNamespace(read_only=True, name_entry=QLineEdit(), scene_controls_group=QGroupBox(),
                            html_security_group=QGroupBox(), save_button=QPushButton(), bake_scene_button=QPushButton(),
                            previous_button=QPushButton(), next_button=QPushButton(), preview=QPushButton())
        apply = method('MediaDetailsDialog', '_apply_media_read_only')
        try:
            apply(h)
            self.assertTrue(h.name_entry.isReadOnly())
            for name in ('scene_controls_group', 'html_security_group', 'save_button', 'bake_scene_button'):
                self.assertFalse(getattr(h, name).isEnabled())
            for name in ('previous_button', 'next_button', 'preview'):
                self.assertTrue(getattr(h, name).isEnabled())
            h.read_only = False
            apply(h)
            self.assertFalse(h.name_entry.isReadOnly())
            self.assertTrue(h.save_button.isEnabled())
        finally:
            for widget in vars(h).values():
                if hasattr(widget, 'deleteLater'):
                    widget.deleteLater()
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
