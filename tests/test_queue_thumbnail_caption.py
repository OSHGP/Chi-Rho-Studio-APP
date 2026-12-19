"""Real Qt coverage of the bounded Service Queue thumbnail caption."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPixmap
from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QWidget
from chi_rho_studio.main_window import (
    QUEUE_THUMBNAIL_SIZE, _QueueDividerDelegate, _ServiceQueueThumbnailToolTip,
)
from chi_rho_studio.operator_text import wrap_popup_caption, wrap_popup_warning

app = QApplication.instance() or QApplication([])


class QueueThumbnailCaptionTests(unittest.TestCase):
    def test_word_wrap_and_short_titles(self):
        fonts = [app.font()]
        for point_size in (8, 12, 24, 32):
            font = QFont(app.font())
            font.setPointSize(point_size)
            fonts.append(font)
        for font in fonts:
            with self.subTest(point_size=font.pointSize()):
                metrics = QFontMetrics(font)
                short = "[Bible] John 3:16"
                short_width = metrics.horizontalAdvance(short) + 8
                self.assertEqual(wrap_popup_caption(font, short, short_width), short)

                first = "[Hymn] Amazing Grace"
                second = "How Sweet the Sound"
                text = first + " " + second
                # Both halves fit, but the full text must wrap, independently
                # of the platform's default offscreen font or font scale.
                width = max(metrics.horizontalAdvance(first), metrics.horizontalAdvance(second)) + 8
                self.assertGreater(metrics.horizontalAdvance(text), width)
                lines = wrap_popup_caption(font, text, width).splitlines()
                self.assertGreater(len(lines), 1)
                self.assertLessEqual(len(lines), 3)
                self.assertEqual(" ".join(lines), text)
                self.assertNotIn("…", "\n".join(lines))

    def test_long_unbroken_title_and_unicode_status(self):
        font = app.font()
        metrics = QFontMetrics(font)
        for content in ("1234567890" * 20, "😀漢字" * 100, "A very long hymn name " * 30):
            for suffix in ("", " — UP NEXT", " ★ — END REACHED", " — СЛЕДУЮЩИЙ"):
                with self.subTest(content=content[:12], suffix=suffix):
                    text = "[Text] " + content + suffix
                    visible = wrap_popup_caption(font, text, 290, suffix=suffix)
                    lines = visible.splitlines()
                    self.assertLessEqual(len(lines), 3)
                    self.assertIn("…", visible)
                    self.assertTrue(visible.startswith("[Text]"))
                    self.assertTrue(visible.endswith(suffix))
                    for line in lines:
                        self.assertLessEqual(metrics.horizontalAdvance(line), 290)

    def test_unusually_wide_status_wraps_without_loss(self):
        suffix = " — " + "LONG TRANSLATED STATUS " * 10
        visible = wrap_popup_caption(app.font(), "[Bible] " + "x" * 300 + suffix, 130, suffix=suffix)
        self.assertIn("…", visible)
        self.assertIn(" ".join(suffix.split()), " ".join(visible.split()))

    def test_warning_has_no_line_limit(self):
        warning = "Unavailable: " + "long_filename" * 30 + "\nSelect replacements or reinstall the Bible."
        font = app.font()
        width = 200
        visible = wrap_popup_warning(font, warning, width)
        self.assertGreater(len(visible.splitlines()), 3)
        self.assertNotIn("…", visible)
        self.assertEqual("".join(visible.split()), "".join(warning.split()))
        for line in visible.splitlines():
            self.assertLessEqual(QFontMetrics(font).horizontalAdvance(line), width + 1)

    def test_real_popup_caption_status_warning_geometry_and_reuse(self):
        window = QWidget()
        self.addCleanup(window.close)
        queue = QListWidget(window)
        image = QPixmap(QUEUE_THUMBNAIL_SIZE)
        image.fill(Qt.GlobalColor.blue)
        suffix = " — UP NEXT"
        title = "[Text] " + "1234567890" * 20 + suffix
        warning = "Unavailable: " + "long_filename" * 30 + "\nSelect replacements."
        item = QListWidgetItem(title)
        item.setData(_QueueDividerDelegate.STATUS_SUFFIX_ROLE, suffix)
        item.setToolTip(warning)
        queue.addItem(item)
        queue.addItem("[Bible] John 3:16")
        helper = _ServiceQueueThumbnailToolTip(queue, lambda row: (image, queue.item(row).text()))
        self.addCleanup(helper.detach)
        window.show()
        self.assertTrue(helper._show_row(0, QPoint(20, 20)))
        app.processEvents()
        visible_title, visible_warning = helper._caption_label.text().split("\n\n", 1)
        self.assertLessEqual(len(visible_title.splitlines()), 3)
        self.assertIn("…", visible_title)
        self.assertTrue(visible_title.endswith(suffix))
        self.assertEqual("".join(visible_warning.split()), "".join(warning.split()))
        self.assertEqual(helper._caption_label.accessibleName(), title + "\n\n" + warning)
        self.assertEqual(helper._caption_label.width(), QUEUE_THUMBNAIL_SIZE.width())
        self.assertEqual(helper._image_label.size(), QUEUE_THUMBNAIL_SIZE)
        self.assertEqual(item.text(), title)
        self.assertEqual(item.toolTip(), warning)
        old_height = helper._popup.height()
        self.assertTrue(helper._show_row(1, QPoint(20, 20)))
        app.processEvents()
        self.assertEqual(helper._caption_label.text(), "[Bible] John 3:16")
        self.assertLess(helper._popup.height(), old_height)


if __name__ == "__main__":
    unittest.main()
