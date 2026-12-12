"""Check real indicator painting and legend refresh across appearance changes."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton

from chi_rho_studio.application_appearance import apply_application_appearance
from chi_rho_studio.operator_controls import PaletteIconLabel


def luminance(color):
    channels = [value / 255 for value in (color.red(), color.green(), color.blue())]
    channels = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
    return sum(v * weight for v, weight in zip(channels, (.2126, .7152, .0722)))


class IndicatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        apply_application_appearance(self.app, "dark")

    def render(self, primitive, state):
        option = QStyleOptionButton()
        option.rect = QRect(0, 0, 18, 18)
        option.palette = self.app.palette()
        option.state = state
        image = QImage(18, 18, QImage.Format.Format_ARGB32)
        image.fill(option.palette.color(QPalette.ColorRole.Base))
        painter = QPainter(image)
        self.app.style().drawPrimitive(primitive, option, painter)
        painter.end()
        return image

    def test_visible_distinct_check_radio_and_table_states(self):
        for mode in ("light", "dark"):
            apply_application_appearance(self.app, mode)
            for primitive in (QStyle.PrimitiveElement.PE_IndicatorCheckBox,
                              QStyle.PrimitiveElement.PE_IndicatorItemViewItemCheck,
                              QStyle.PrimitiveElement.PE_IndicatorRadioButton):
                for enabled in (False, True):
                    with self.subTest(mode=mode, primitive=primitive, enabled=enabled):
                        state = QStyle.StateFlag.State_Enabled if enabled else QStyle.StateFlag.State_None
                        images = [self.render(primitive, state | flag) for flag in
                                  (QStyle.StateFlag.State_Off, QStyle.StateFlag.State_On,
                                   QStyle.StateFlag.State_NoChange)]
                        self.assertNotEqual(images[0], images[1])
                        self.assertNotEqual(images[1], images[2])
                        base = luminance(self.app.palette().color(QPalette.ColorRole.Base))
                        for image in images:
                            contrasting = 0
                            for y in range(18):
                                for x in range(18):
                                    pixel = luminance(image.pixelColor(x, y))
                                    ratio = (max(base, pixel) + .05) / (min(base, pixel) + .05)
                                    contrasting += ratio >= (3 if enabled else 1.8)
                            self.assertGreater(contrasting, 20)

    def test_disabled_mark_differs_from_enabled_mark(self):
        for mode in ("light", "dark"):
            apply_application_appearance(self.app, mode)
            primitive = QStyle.PrimitiveElement.PE_IndicatorCheckBox
            self.assertNotEqual(self.render(primitive, QStyle.StateFlag.State_On),
                self.render(primitive, QStyle.StateFlag.State_On | QStyle.StateFlag.State_Enabled))

    def test_existing_legends_follow_palette_without_reopening(self):
        apply_application_appearance(self.app, "dark")
        labels = [PaletteIconLabel(kind) for kind in ("visual_animated", "visual_static")]
        for label in labels:
            label.show()
        self.app.processEvents()
        dark = [label.pixmap().toImage() for label in labels]
        apply_application_appearance(self.app, "light")
        self.app.processEvents()
        for label, old in zip(labels, dark):
            self.assertNotEqual(label.pixmap().toImage(), old)
            label.close()


if __name__ == "__main__":
    unittest.main()
