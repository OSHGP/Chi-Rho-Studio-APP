import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QDialog, QScrollArea, QLabel, QVBoxLayout

from chi_rho_studio.settings_dialog_size import configure_settings_dialog_size


class SettingsSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_minimum_matches_opening_size_and_larger_resize_is_allowed(self):
        dialog = QDialog()
        screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1920, 1040))
        with patch.object(dialog, 'screen', return_value=screen):
            configure_settings_dialog_size(dialog)
        self.assertEqual((dialog.width(), dialog.height()), (1180, 760))
        dialog.resize(760, 200)
        self.assertEqual((dialog.width(), dialog.height()), (1180, 760))
        dialog.resize(1400, 900)
        self.assertEqual((dialog.width(), dialog.height()), (1400, 900))
        dialog.close()

    def test_small_and_offset_screens_bound_both_dimensions(self):
        for geometry in (QRect(1920, 0, 1024, 700), QRect(-1280, 0, 1280, 680)):
            with self.subTest(geometry=geometry):
                dialog = QDialog()
                screen = SimpleNamespace(availableGeometry=lambda: geometry)
                with patch.object(dialog, 'screen', return_value=screen):
                    configure_settings_dialog_size(dialog)
                expected = (min(1180, geometry.width()-40), min(760, geometry.height()-80))
                self.assertEqual((dialog.width(), dialog.height()), expected)
                self.assertEqual(dialog.minimumSize(), dialog.size())
                dialog.close()

    def test_scrolling_remains_available_for_tall_pages(self):
        dialog = QDialog()
        layout = QVBoxLayout(dialog)
        area = QScrollArea()
        content = QLabel('Settings content')
        content.setMinimumHeight(2000)
        area.setWidget(content)
        layout.addWidget(area)
        configure_settings_dialog_size(dialog)
        dialog.show()
        self.app.processEvents()
        self.assertGreater(area.verticalScrollBar().maximum(), 0)
        dialog.close()

    def test_no_screen_uses_normal_opening_dimensions(self):
        dialog = QDialog()
        with patch.object(dialog, 'screen', return_value=None):
            configure_settings_dialog_size(dialog)
        self.assertEqual((dialog.width(), dialog.height()), (1180, 760))
        dialog.close()


if __name__ == '__main__':
    unittest.main()
