"""Direct workspace ownership and usable minimums, without starting CEF."""
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect
from PySide6.QtWidgets import (QApplication, QMainWindow, QPushButton,
    QScrollArea, QSlider, QVBoxLayout, QWidget)
from PySide6.QtMultimediaWidgets import QVideoWidget
from chi_rho_studio.main_window_screen import (
    configure_main_window_minimum, install_main_window_scroll, main_window_screen_area)


class ScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def window(self):
        window = QMainWindow()
        self.addCleanup(window.close)
        return window

    def test_small_screen_does_not_lower_usable_minimum(self):
        window = self.window()
        for area in (QRect(0, 0, 800, 500), QRect(0, 0, 1280, 672), None):
            configure_main_window_minimum(window, area)
            self.assertEqual((window.minimumWidth(), window.minimumHeight()), (1240, 760))
            window.resize(400, 300)
            self.assertGreaterEqual(window.width(), 1240)
            self.assertGreaterEqual(window.height(), 760)

    def test_layout_can_require_more_space_than_provisional_floor(self):
        window = self.window()
        content = QWidget()
        layout = QVBoxLayout(content)
        required = QWidget()
        required.setMinimumSize(1400, 850)
        layout.addWidget(required)
        install_main_window_scroll(window, content)
        layout.activate()
        window.layout().activate()
        configure_main_window_minimum(window, QRect(0, 0, 800, 500))
        self.assertGreaterEqual(window.minimumWidth(), 1400)
        self.assertGreaterEqual(window.minimumHeight(), 850)

    def test_direct_video_ancestry_and_controls_survive_resize(self):
        window = self.window()
        content = QWidget()
        layout = QVBoxLayout(content)
        video = QVideoWidget(content)
        button = QPushButton('Open Presentation', content)
        slider = QSlider(content)
        slider.setValue(37)
        for widget in (video, button, slider):
            layout.addWidget(widget)
        calls = []
        button.clicked.connect(lambda: calls.append(True))
        handle = install_main_window_scroll(window, content)
        self.assertIsNone(handle)
        self.assertIs(window.centralWidget(), content)
        ancestor = video.parentWidget()
        while ancestor is not None:
            self.assertNotIsInstance(ancestor, QScrollArea)
            ancestor = ancestor.parentWidget()
        configure_main_window_minimum(window, None)
        window.show()
        for width, height in ((1240, 760), (1680, 960), (1400, 800)):
            window.resize(width, height)
            self.app.processEvents()
            self.assertIs(video.parentWidget(), content)
            self.assertEqual(slider.value(), 37)
            self.assertTrue(content.rect().contains(button.geometry()))
            button.click()
        self.assertEqual(len(calls), 3)

    def test_screen_budget_preserves_offset_and_unknown_screen(self):
        self.assertEqual(main_window_screen_area(QRect(1920, 0, 1920, 1008)),
                         QRect(1928, 32, 1904, 968))
        self.assertIsNone(main_window_screen_area(None))


if __name__ == '__main__':
    unittest.main()
