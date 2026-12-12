"""Exercise real Details layouts without starting CEF, audio or libraries."""
import ast
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
from chi_rho_studio.details_dialog_size import configure_details_dialog_size

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
TREE = ast.parse(SOURCE.read_text())


class Translator:
    def tr(self, key, fallback, **kwargs):
        return fallback.format(**kwargs)


def dialog_class(name):
    node = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == name)
    env = dict(globals(), TemplateManager=SimpleNamespace(graphics_demand=lambda c: 'unknown'), localized_scene_component_text=lambda tr, c, k: str(c.get(k, '')),
               scene_visual_is_animated=lambda c: False)
    future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[future, node], type_ignores=[])),
                 '<production Details dialog>', 'exec'), env)
    return env[name]


class DetailsSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.Media = dialog_class('MediaDetailsDialog')
        cls.Package = dialog_class('ScenePackageDetailsDialog')

    def screen(self, width=1280, height=672):
        return SimpleNamespace(availableGeometry=lambda: QRect(0, 0, width, height))

    def package(self, height=672):
        cls = self.Package
        # Rendering and library services are outside this layout test.
        class Package(cls):
            def screen(inner):
                return self.screen(height=height)
            def _build_live_preview(inner, layout):
                preview = QLabel('Background / Card')
                preview.setFixedSize(480, 270)
                layout.insertWidget(0, preview)
            def _build_visual_defaults(inner, layout):
                group = QGroupBox('Visual Defaults')
                form = QFormLayout(group)
                for n in range(10):
                    form.addRow('Control ' + str(n), QSpinBox())
                layout.addWidget(group)
        dialog = Package({'id': 'test', 'name': 'Test card', 'package_type': 'card',
                          'built_in': True, 'description': 'Long description ' * 15},
                         translator=Translator())
        self.addCleanup(dialog.close)
        return dialog

    def media(self, height=672, read_only=False):
        cls = self.Media
        class Media(cls):
            def screen(inner):
                return self.screen(height=height)
            def _load_scene_controls(inner):
                inner.scene_controls_group.show()
            def _scene_control_values(inner):
                return {}
            def _refresh_scene_bake_state(inner, **kwargs):
                pass
            def _load_html_security_controls(inner):
                pass
            def _refresh_html_security_status(inner, *args):
                pass
            def _build_live_preview(inner):
                inner.static_preview_label.show()
                inner.preview_container.show()
                inner.scene_preview_toolbar.setVisible(inner.media.get('kind') == 'html')
            def _load_static_preview(inner, path):
                pass
        dialog = Media({'kind': 'html', 'title': 'Test'}, kind_name='HTML',
                       managed_path='test/index.html', absolute_path='/test/index.html',
                       file_status='Available', translator=Translator(), read_only=read_only)
        self.addCleanup(dialog.close)
        return dialog

    def assert_actions_fit(self, dialog, height):
        dialog.show()
        self.app.processEvents()
        self.assertLessEqual(dialog.height(), height - 80)
        for button in (dialog.previous_button, dialog.next_button):
            self.assertTrue(dialog.rect().contains(QRect(button.mapTo(dialog, QPoint()), button.size())))
        for box in dialog.findChildren(QDialogButtonBox):
            for button in box.buttons():
                self.assertTrue(dialog.rect().contains(QRect(button.mapTo(dialog, QPoint()), button.size())))

    def test_background_card_scroll_and_navigation_leave_actions_visible(self):
        dialog = self.package()
        self.assert_actions_fit(dialog, 672)
        self.assertGreater(dialog.body_scroll.verticalScrollBar().maximum(), 0)
        last = dialog.body_scroll.findChildren(QSpinBox)[-1]
        dialog.body_scroll.ensureWidgetVisible(last)
        self.app.processEvents()
        self.assertTrue(dialog.body_scroll.viewport().rect().contains(
            last.mapTo(dialog.body_scroll.viewport(), last.rect().center())))
        dialog.load_component({'id': 'next', 'name': 'Next', 'package_type': 'background',
                               'built_in': True}, can_previous=True, can_next=False)
        self.assert_actions_fit(dialog, 672)
        self.assertTrue(dialog.previous_button.isEnabled())

    def test_media_html_image_video_navigation_fits_including_read_only_notice(self):
        for read_only in (False, True):
            dialog = self.media(read_only=read_only)
            self.assert_actions_fit(dialog, 672)
            dialog.details_scroll.ensureWidgetVisible(dialog.html_security_audio_check)
            self.app.processEvents()
            self.assertTrue(dialog.details_scroll.viewport().rect().contains(
                dialog.html_security_audio_check.mapTo(dialog.details_scroll.viewport(),
                                                       dialog.html_security_audio_check.rect().center())))
            for kind in ('image', 'video', 'html'):
                dialog.load_media({'kind': kind, 'title': kind}, kind_name=kind,
                                  managed_path='test', absolute_path='/test', file_status='Available',
                                  can_previous=True, can_next=True)
                self.assert_actions_fit(dialog, 672)
            self.assertEqual(dialog.name_entry.text(), 'html')

    def test_768p_simulation_and_large_screen_default_sizes(self):
        for height in (720, 1008):
            package = self.package(height=height)
            self.assert_actions_fit(package, height)
            self.assertEqual(package.height(), min(760, height - 80))
            media = self.media(height=height)
            self.assert_actions_fit(media, height)
            self.assertEqual(media.height(), min(650, height - 80))


if __name__ == '__main__':
    unittest.main()
