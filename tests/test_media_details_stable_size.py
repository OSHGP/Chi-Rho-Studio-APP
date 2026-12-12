"""Check production Media Details geometry across kind changes, without CEF."""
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

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
NODE = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'MediaDetailsDialog')
namespace = dict(globals())
future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
exec(compile(ast.fix_missing_locations(ast.Module(body=[future, NODE], type_ignores=[])),
             '<production Media Details>', 'exec'), namespace)
ProductionDialog = namespace['MediaDetailsDialog']


class Translator:
    def tr(self, key, fallback, **kwargs):
        return fallback.format(**kwargs)


class StableSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def dialog(self, kind='html', available_height=1008, read_only=False):
        class Dialog(ProductionDialog):
            def screen(inner):
                return SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1280, available_height))
            def _load_scene_controls(inner):
                inner.scene_controls_group.setVisible(inner.media.get('kind') == 'html')
            def _scene_control_values(inner):
                return {}
            def _refresh_scene_bake_state(inner, **kwargs):
                inner.bake_scene_button.setVisible(inner.media.get('kind') == 'html')
            def _load_html_security_controls(inner):
                pass
            def _refresh_html_security_status(inner, *args):
                pass
            def _load_static_preview(inner, path):
                pass
            def _build_live_preview(inner):
                inner.static_preview_label.show()
                inner.preview_container.show()
                inner.scene_preview_toolbar.setVisible(inner.media.get('kind') == 'html')
        dialog = Dialog({'kind': kind, 'title': kind}, kind_name=kind,
                        managed_path='test', absolute_path='/test', file_status='Available',
                        translator=Translator(), read_only=read_only)
        self.addCleanup(dialog.close)
        dialog.show()
        self.app.processEvents()
        return dialog

    def load(self, dialog, kind):
        dialog.load_media({'kind': kind, 'title': kind}, kind_name=kind, managed_path='test',
                          absolute_path='/test', file_status='Available',
                          can_previous=True, can_next=True)
        self.app.processEvents()

    def assert_actions_inside(self, dialog):
        buttons = [dialog.previous_button, dialog.next_button]
        buttons += [button for box in dialog.findChildren(QDialogButtonBox) for button in box.buttons()]
        for button in buttons:
            self.assertTrue(dialog.rect().contains(QRect(button.mapTo(dialog, QPoint()), button.size())))

    def test_all_kinds_start_at_same_screen_bounded_size(self):
        for height in (672, 720, 1008):
            expected = QSize(650, min(650, height - 80))
            for kind in ('image', 'video', 'html'):
                dialog = self.dialog(kind, available_height=height)
                self.assertEqual(dialog.size(), expected)
                self.assert_actions_inside(dialog)
                dialog.close()

    def test_kind_navigation_preserves_size_position_values_and_buttons(self):
        for read_only in (False, True):
            dialog = self.dialog(read_only=read_only)
            ids = [id(button) for button in dialog.findChildren(QPushButton)]
            geometry = QRect(dialog.geometry())
            for kind in ('video', 'image', 'html', 'video', 'html'):
                self.load(dialog, kind)
                self.assertEqual(dialog.geometry(), geometry)
                self.assertEqual(dialog.name_entry.text(), kind)
                self.assertEqual(ids, [id(button) for button in dialog.findChildren(QPushButton)])
                self.assert_actions_inside(dialog)

    def test_operator_resize_is_not_replaced_by_next_item(self):
        dialog = self.dialog('video')
        dialog.resize(740, 700)
        dialog.move(40, 50)
        self.app.processEvents()
        geometry = QRect(dialog.geometry())
        for kind in ('html', 'image', 'video'):
            self.load(dialog, kind)
            self.assertEqual(dialog.geometry(), geometry)
            self.assert_actions_inside(dialog)


if __name__ == '__main__':
    unittest.main()
