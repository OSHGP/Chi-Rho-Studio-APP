from __future__ import annotations

import ast
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QFrame, QLabel, QListWidget, QVBoxLayout, QWidget
from shiboken6 import isValid
from chi_rho_studio.operator_text import wrap_popup_caption, wrap_popup_warning

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
CLASSES = [n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name in
           {'_SceneImageThumbnailToolTip', '_ServiceQueueThumbnailToolTip'}]
NAMESPACE = dict(globals(), SCENE_IMAGE_THUMBNAIL_SIZE=QSize(320, 180), QUEUE_THUMBNAIL_SIZE=QSize(320, 180))
exec(compile(ast.Module(body=CLASSES, type_ignores=[]), 'Production thumbnail popups', 'exec'), NAMESPACE)


class ThumbnailPopupParentContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_library_preview_has_owner_and_shows_cached_image(self):
        window = QWidget()
        combo = QComboBox(window)
        helper = NAMESPACE['_SceneImageThumbnailToolTip'](combo)
        window.show()
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'thumbnail.png')
            image = QPixmap(80, 40)
            image.fill(Qt.GlobalColor.blue)
            self.assertTrue(image.save(path))
            self.assertTrue(helper._show_path(path, QPoint(20, 20)))
            self.app.processEvents()
            self.assertIs(helper._popup.parentWidget(), window)
            self.assertIs(helper._popup.windowHandle().transientParent(), window.windowHandle())
            self.assertFalse(helper._image_label.pixmap().isNull())
            self.assertFalse(helper._show_path(str(Path(folder) / 'missing.png'), QPoint(20, 20)))
            self.assertFalse(helper._popup.isVisible())
        window.close()

    def test_queue_preview_has_owner_and_detaches(self):
        window = QWidget()
        queue = QListWidget(window)
        image = QPixmap(320, 180)
        image.fill(Qt.GlobalColor.blue)
        helper = NAMESPACE['_ServiceQueueThumbnailToolTip'](queue, lambda row: (image, 'Preview'))
        window.show()
        self.assertTrue(helper._show_row(0, QPoint(20, 20)))
        self.app.processEvents()
        self.assertIs(helper._popup.parentWidget(), window)
        self.assertIs(helper._popup.windowHandle().transientParent(), window.windowHandle())
        helper.detach()
        self.assertFalse(helper._popup.isVisible())
        self.assertIsNone(helper._queue_viewport)
        window.close()

    def test_owner_destruction_removes_popup(self):
        window = QWidget()
        helper = NAMESPACE['_SceneImageThumbnailToolTip'](QComboBox(window))
        popup = helper._popup
        window.destroy()
        from shiboken6 import delete
        delete(window)
        self.assertFalse(isValid(popup))


if __name__ == '__main__':
    unittest.main()
