"""Default app icons remain legible; explicit operator colors stay unchanged."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtGui import QColor, QIcon, QPalette
    from PySide6.QtWidgets import QApplication
    from chi_rho_studio.operator_controls import _operator_icon
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


def luminance(color):
    values = [value / 255 for value in (color.red(), color.green(), color.blue())]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values]
    return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


@unittest.skipUnless(HAVE_QT, "PySide6 is required")
class ControlIconContrastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        original = self.app.palette()
        self.addCleanup(self.app.setPalette, original)

    def palette(self, dark):
        palette = self.app.palette()
        palette.setColor(QPalette.ColorRole.Button, QColor("#30343b" if dark else "#f0f0f0"))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor("#f2f2f2" if dark else "#202020"))
        self.app.setPalette(palette)
        return palette.color(QPalette.ColorRole.Button)

    def test_enabled_control_glyphs_have_readable_light_and_dark_contrast(self):
        for dark in (False, True):
            background = self.palette(dark)
            for name in ("volume", "muted", "refresh", "play", "standby", "ending", "settings", "info"):
                with self.subTest(dark=dark, icon=name):
                    image = _operator_icon(name).pixmap(24, 24).toImage()
                    readable = 0
                    for y in range(image.height()):
                        for x in range(image.width()):
                            pixel = image.pixelColor(x, y)
                            if pixel.alpha() < 128:
                                continue
                            alpha = pixel.alphaF()
                            composite = QColor(*[round(a * alpha + b * (1 - alpha)) for a, b in zip(
                                (pixel.red(), pixel.green(), pixel.blue()),
                                (background.red(), background.green(), background.blue()))])
                            a, b = sorted((luminance(composite), luminance(background)))
                            if (b + .05) / (a + .05) >= 4.5:
                                readable += 1
                    self.assertGreater(readable, 12, f"{name} lacks a readable glyph")

    def test_existing_icon_repaints_when_application_palette_changes(self):
        self.palette(False)
        icon = _operator_icon("muted")
        light = icon.pixmap(24, 24).toImage()
        self.palette(True)
        dark = icon.pixmap(24, 24).toImage()
        self.assertNotEqual(light, dark)
        self.palette(False)
        self.assertEqual(icon.pixmap(24, 24).toImage(), light)
        self.assertNotEqual(icon.pixmap(24, 24, QIcon.Mode.Disabled).toImage(), light)

    def test_explicit_operator_colors_are_preserved_across_palettes(self):
        for color in ("#D7DCE1", "#e3b64b", "#ff4400"):
            with self.subTest(color=color):
                self.palette(False)
                light = _operator_icon("volume", color).pixmap(24, 24, QIcon.Mode.Normal).toImage()
                self.palette(True)
                dark = _operator_icon("volume", color).pixmap(24, 24, QIcon.Mode.Normal).toImage()
                self.assertEqual(light, dark)


if __name__ == "__main__":
    unittest.main()
