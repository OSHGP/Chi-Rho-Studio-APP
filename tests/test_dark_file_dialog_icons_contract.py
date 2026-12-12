"""Check real file-dialog icons against the explicit dark widget palette."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest

from PySide6.QtCore import QRect
from PySide6.QtGui import QIcon, QImage, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QFileDialog, QStyle, QStyleOptionButton, QToolButton
from chi_rho_studio.application_appearance import apply_application_appearance


class DarkFileDialogIconsContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        apply_application_appearance(self.app, "light")

    def test_real_toolbar_has_visible_enabled_and_disabled_icons(self):
        apply_application_appearance(self.app, "dark")
        dialog = QFileDialog()
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
        try:
            for name in ("backButton", "forwardButton", "toParentButton",
                         "newFolderButton", "listModeButton", "detailModeButton"):
                button = dialog.findChild(QToolButton, name)
                self.assertIsNotNone(button, name)
                for mode, expected in ((QIcon.Mode.Normal, 240), (QIcon.Mode.Disabled, 133)):
                    image = button.icon().pixmap(24, 24, mode).toImage()
                    pixels = [image.pixelColor(x, y) for y in range(image.height())
                              for x in range(image.width())
                              if image.pixelColor(x, y).alpha() > 200]
                    self.assertTrue(pixels, (name, mode))
                    self.assertTrue(all(abs(c.red() - expected) <= 1 for c in pixels),
                                    (name, mode))
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_switching_modes_retains_readable_indicators(self):
        # An application stylesheet can wrap the proxy style that draws these
        # primitives; app.style() need not expose its Python class directly.
        def render(primitive, state):
            option = QStyleOptionButton()
            option.rect = QRect(0, 0, 18, 18)
            option.palette = self.app.palette()
            option.state = QStyle.StateFlag.State_Enabled | state
            image = QImage(18, 18, QImage.Format.Format_ARGB32)
            image.fill(option.palette.color(QPalette.ColorRole.Base))
            painter = QPainter(image)
            self.app.style().drawPrimitive(primitive, option, painter)
            painter.end()
            return image

        for mode in ("dark", "light", "dark", "light", "dark"):
            apply_application_appearance(self.app, mode)
            self.assertEqual(self.app.property("crsApplicationAppearance"), mode)
            for primitive in (QStyle.PrimitiveElement.PE_IndicatorCheckBox,
                              QStyle.PrimitiveElement.PE_IndicatorRadioButton,
                              QStyle.PrimitiveElement.PE_IndicatorItemViewItemCheck):
                with self.subTest(mode=mode, primitive=primitive):
                    off = render(primitive, QStyle.StateFlag.State_Off)
                    on = render(primitive, QStyle.StateFlag.State_On)
                    partial = render(primitive, QStyle.StateFlag.State_NoChange)
                    self.assertNotEqual(off, on)
                    self.assertNotEqual(on, partial)
                    self.assertNotEqual(off, partial)
            # The no-op path must leave the rendered behavior intact too.
            apply_application_appearance(self.app, mode)
            self.assertNotEqual(
                render(QStyle.PrimitiveElement.PE_IndicatorCheckBox,
                       QStyle.StateFlag.State_Off),
                render(QStyle.PrimitiveElement.PE_IndicatorCheckBox,
                       QStyle.StateFlag.State_On),
            )


if __name__ == "__main__":
    unittest.main()
