"""Verify HTML preview bounds and Contain for portrait/square static media."""
import ast
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())


def method(cls, name, extra=None):
    owner = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == cls)
    node = next(n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name == name)
    env = dict(globals(), **(extra or {}))
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<production preview method>', 'exec'), env)
    return env[name]


class PreviewStandIn(QWidget):
    set_preview_bounds = method('AppearancePreviewPanel', 'set_preview_bounds')

    def __init__(self, server, cef, translator, *, parent, compact):
        super().__init__(parent)
        self.preview_frame = QFrame(self)
        self.preview = None
        self._preview_minimum_size = QSize(360, 203)
        self._preview_maximum_size = QSize(480, 270)

    def _ensure_preview(self):
        self.preview = QWidget(self.preview_frame)
        self.preview.setMinimumSize(self._preview_minimum_size)
        self.preview.setMaximumSize(self._preview_maximum_size)


class MediaPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_html_bounds_match_static_preview_before_and_after_deferred_host(self):
        owner = QWidget()
        self.addCleanup(owner.close)
        owner.media = {'kind': 'html', 'video_fit': 'cover'}
        owner._preview_server = owner._preview_cef_manager = owner._preview_state_provider = object()
        owner.translator = object()
        owner.preview_container = QWidget(owner)
        owner.preview_layout = QVBoxLayout(owner.preview_container)
        owner.static_preview_label = QLabel(owner.preview_container)
        owner._live_preview_state = lambda: {'video_fit': 'cover'}
        owner._refresh_scene_preview_controls = lambda: None
        build = method('MediaDetailsDialog', '_build_live_preview', {'AppearancePreviewPanel': PreviewStandIn})
        build(owner)
        panel = owner.live_preview_panel
        self.assertEqual(panel.preview_frame.minimumSize(), QSize(480, 270))
        self.assertEqual(panel.preview_frame.maximumSize(), QSize(480, 270))
        self.assertIsNone(panel.preview)
        self.app.processEvents()
        self.assertEqual(panel.preview.minimumSize(), QSize(480, 270))
        self.assertEqual(panel.preview.maximumSize(), QSize(480, 270))
        self.assertEqual(panel._state_provider(None), {'video_fit': 'cover'})
        self.assertEqual(owner.media['video_fit'], 'cover')

    def test_portrait_square_and_landscape_image_video_thumbnails_contain_without_cropping(self):
        load = method('MediaDetailsDialog', '_load_static_preview')
        with tempfile.TemporaryDirectory() as directory:
            for kind in ('image', 'video'):
                for width, height in ((90, 160), (100, 100), (160, 90), (200, 100)):
                    image = QImage(width, height, QImage.Format.Format_RGB32)
                    image.fill(QColor('navy'))
                    corners = ((0, 0, 'red'), (width - 1, 0, 'green'),
                               (0, height - 1, 'blue'), (width - 1, height - 1, 'yellow'))
                    for x, y, color in corners:
                        for dx in range(8):
                            for dy in range(8):
                                image.setPixelColor(x - dx if x else dx, y - dy if y else dy, QColor(color))
                    path = Path(directory) / 'thumbnail.png'
                    self.assertTrue(image.save(str(path)))
                    owner = QWidget()
                    self.addCleanup(owner.close)
                    owner.media = {'kind': kind, 'video_fit': 'cover'}
                    owner.static_preview_label = QLabel(owner)
                    owner.static_preview_label.setFixedSize(480, 270)
                    load(owner, str(path))
                    result = owner.static_preview_label.pixmap()
                    self.assertFalse(result.isNull())
                    self.assertLessEqual(result.width(), 480)
                    self.assertLessEqual(result.height(), 270)
                    self.assertAlmostEqual(result.width() / result.height(), width / height, delta=.01)
                    pixels = result.toImage()
                    for x, y, color in corners:
                        self.assertEqual(pixels.pixelColor(pixels.width() - 1 if x else 0,
                                                           pixels.height() - 1 if y else 0), QColor(color))
                    self.assertEqual(owner.static_preview_label.size(), QSize(480, 270))
                    self.assertEqual(owner.media['video_fit'], 'cover')


if __name__ == '__main__':
    unittest.main()
