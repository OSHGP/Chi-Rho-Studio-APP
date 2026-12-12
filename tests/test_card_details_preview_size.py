"""Check Details preview bounds with real Qt frames and deferred host creation."""
import ast
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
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
        self.preview_frame.setMinimumSize(360, 203)
        self.preview_frame.setMaximumSize(480, 270)
        self.preview = None
        self._preview_minimum_size = QSize(360, 203)
        self._preview_maximum_size = QSize(480, 270)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.preview_frame)

    def _ensure_preview(self):
        self.preview = QWidget(self.preview_frame)
        self.preview.setMinimumSize(self._preview_minimum_size)
        self.preview.setMaximumSize(self._preview_maximum_size)


class PreviewSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_live_static_and_unavailable_service_fallback_have_matching_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / 'preview.png'
            pixmap = QPixmap(480, 270)
            pixmap.fill(Qt.GlobalColor.blue)
            self.assertTrue(pixmap.save(str(image)))
            build = method('ScenePackageDetailsDialog', '_build_live_preview', {
                'AppearancePreviewPanel': PreviewStandIn,
                'scene_visual_is_animated': lambda component: True})
            cached = method('ScenePackageDetailsDialog', '_build_cached_visual_preview', {
                'scene_visual_thumbnail_path': lambda *args: image})
            for component, services in (
                ({'id': 'soft_glass', 'package_type': 'card', 'capabilities': {}}, True),
                ({'id': 'frosted_glass', 'package_type': 'card', 'capabilities': {'blur': True}}, True),
                ({'id': 'gradient', 'package_type': 'background', 'capabilities': {}}, True),
                ({'id': 'frosted_glass', 'package_type': 'card', 'capabilities': {'blur': True}}, False)):
                host = QWidget()
                self.addCleanup(host.close)
                host.component = component
                host.translator = object()
                host._preview_server = object() if services else None
                host._preview_cef_manager = object() if services else None
                host._preview_state_provider = object() if services else None
                host._thumbnail_root = Path(directory)
                host._live_preview_state = lambda: {'card_blur': 42}
                host._build_cached_visual_preview = lambda layout: cached(host, layout)
                layout = QVBoxLayout(host)
                build(host, layout)
                panel = getattr(host, 'live_preview_panel', None)
                if panel is not None:
                    self.assertIsNone(panel.preview)  # No synchronous CEF startup.
                    self.assertEqual(panel.preview_frame.minimumSize(), QSize(480, 270))
                    self.assertEqual(panel.preview_frame.maximumSize(), QSize(480, 270))
                    self.assertEqual(panel._state_provider(None), {'card_blur': 42})
                    self.app.processEvents()
                    self.assertEqual(panel.preview.minimumSize(), QSize(480, 270))
                    self.assertEqual(panel.preview.maximumSize(), QSize(480, 270))
                else:
                    preview = host.findChild(QLabel)
                    self.assertEqual(preview.size(), QSize(480, 270))

    def test_late_bounds_update_applies_to_existing_host(self):
        parent = QWidget()
        self.addCleanup(parent.close)
        panel = PreviewStandIn(None, None, None, parent=parent, compact=True)
        panel._ensure_preview()
        panel.set_preview_bounds(QSize(480, 270), QSize(480, 270))
        self.assertEqual(panel.preview_frame.minimumSize(), panel.preview.minimumSize())
        self.assertEqual(panel.preview_frame.maximumSize(), panel.preview.maximumSize())

    def test_manifest_and_english_description_agree_on_blur_limit(self):
        manifest = json.loads((ROOT / 'chi_rho_studio/component_packages/bundled/cards/frosted_glass/manifest.json').read_text())
        locale = json.loads((ROOT / 'locales/en-US.json').read_text())
        descriptions = []
        def collect(value):
            if isinstance(value, dict):
                if 'frosted_glass' in value:
                    descriptions.append(value['frosted_glass']['description'])
                for child in value.values():
                    collect(child)
        collect(locale)
        self.assertEqual(descriptions, [manifest['description']])
        self.assertIn('cannot blur OBS sources behind a transparent background', manifest['description'])


if __name__ == '__main__':
    unittest.main()
