"""Preview-only role isolation, preference persistence and Qt alpha composition."""
from pathlib import Path
import ast
import importlib.util
import json
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('preview_appearance', ROOT / 'chi_rho_studio/preview_appearance.py')
prefs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prefs)


def methods(filename, classname, names, namespace):
    tree = ast.parse((ROOT / 'chi_rho_studio' / filename).read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == classname)
    nodes = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), filename, 'exec'), namespace)
    return namespace


class PreferenceTests(unittest.TestCase):
    def test_default_and_invalid_values_stay_off(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(prefs.load_preview_checkerboard(root))
            for data in ('broken', '[]', '{"checkerboard":"false"}', '{"checkerboard":1}'):
                (root / 'preview_appearance.json').write_text(data)
                self.assertFalse(prefs.load_preview_checkerboard(root))

    def test_toggle_persists_without_touching_session_or_appearance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('session.json', 'application_appearance.json'):
                (root / name).write_text('unchanged')
            for enabled in (True, False):
                prefs.save_preview_checkerboard(root, enabled)
                self.assertEqual(prefs.load_preview_checkerboard(root), enabled)
                self.assertEqual(json.loads((root / 'preview_appearance.json').read_text()), {'checkerboard': enabled})
            for name in ('session.json', 'application_appearance.json'):
                self.assertEqual((root / name).read_text(), 'unchanged')
            self.assertFalse((root / 'preview_appearance.tmp').exists())

    def test_both_local_hosts_refuse_presentation_checkerboard(self):
        for filename, classname in [('cef_custom_html.py', 'CefCompositeSceneHost'), ('native_video.py', 'NativeVideoOutput')]:
            ns = methods(filename, classname, {'set_preview_checkerboard'}, {})
            for role in ('preview', 'presentation'):
                host = type('Host', (), {'role': role, 'update': lambda self: None})()
                ns['set_preview_checkerboard'](host, True)
                self.assertEqual(host._preview_checkerboard, role == 'preview')
                ns['set_preview_checkerboard'](host, False)
                self.assertFalse(host._preview_checkerboard)


try:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipUnless(QApplication, 'Qt unavailable; run in CRS venv for pixel check')
class QtCompositionTests(unittest.TestCase):
    def test_transparent_pixels_reveal_pattern_and_opaque_pixels_cover_it(self):
        app = QApplication.instance() or QApplication([])
        image = QImage(24, 24, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor('#000000'))
        painter = QPainter(image)
        prefs.paint_preview_checkerboard(painter, QRect(0, 0, 24, 24))
        layer = QImage(24, 24, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(QColor(0, 0, 0, 0))
        layer.setPixelColor(1, 1, QColor('#ffffff'))
        painter.drawImage(0, 0, layer)
        painter.end()
        self.assertEqual(image.pixelColor(1, 1).name(), '#ffffff')
        self.assertEqual(image.pixelColor(2, 2).name(), '#55585b')
        self.assertEqual(image.pixelColor(14, 2).name(), '#46494c')


if __name__ == '__main__':
    unittest.main()
