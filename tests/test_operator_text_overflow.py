"""Regression coverage for compact operator rows without modifying model text."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import ast
from pathlib import Path
import unittest
from PySide6.QtCore import Qt, QEvent, QPoint
from PySide6.QtGui import QFontMetrics, QTextDocument, QPalette, QFontMetricsF, QHelpEvent
from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QStyleOptionViewItem, QStyle, QToolTip
from chi_rho_studio.operator_text import (
    CompactListDelegate, ElidingLabel, configure_compact_list, elide_item_option, elide_with_suffix,
)
from chi_rho_studio.media_bake_indicator import _MediaBakeIconDelegate, BAKE_WARNING_ROLE, rebake_oven_icon

ROOT = Path(__file__).resolve().parents[1]
LONG = "1234567890" * 20
app = QApplication.instance() or QApplication([])


class OperatorTextOverflowTests(unittest.TestCase):
    def test_suffix_is_reserved_before_title_elision(self):
        metrics = QFontMetrics(app.font())
        for suffix in (" — UP NEXT", " — END REACHED", " ★ — UP NEXT", " — СЛЕДУЮЩИЙ"):
            full = "[Text] " + LONG + suffix
            width = metrics.horizontalAdvance("[Text] 1234…" + suffix)
            visible = elide_with_suffix(metrics, full, suffix, width)
            self.assertTrue(visible.endswith(suffix))
            self.assertIn("…", visible)
            self.assertLessEqual(metrics.horizontalAdvance(visible), width)
            self.assertEqual(elide_with_suffix(metrics, full, suffix, metrics.horizontalAdvance(full)+10), full)
        # If not even the suffix fits, prefer it over the title.
        tiny = metrics.horizontalAdvance("UP N…")
        self.assertTrue(elide_with_suffix(metrics, LONG+" — UP NEXT", " — UP NEXT", tiny).startswith("UP"))

    def test_viewport_geometry_and_unmodified_model(self):
        for media in (False, True):
            for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
                view = QListWidget()
                self.addCleanup(view.close)
                configure_compact_list(view)
                delegate = _MediaBakeIconDelegate(view, rebake_oven_icon()) if media else CompactListDelegate(view)
                view.setItemDelegate(delegate)
                view.setLayoutDirection(direction)
                item = QListWidgetItem("[Video] " + LONG)
                item.setData(Qt.ItemDataRole.UserRole, {"media_id": "example"})
                item.setData(BAKE_WARNING_ROLE, media)
                view.addItem(item)
                view.addItems(["Short name"] * 40)
                view.setCurrentRow(0)
                for width in (190, 360, 160):
                    view.resize(width, 160)
                    view.show()
                    app.processEvents()
                    rect = view.visualItemRect(item)
                    self.assertLessEqual(rect.width(), view.viewport().width())
                    self.assertEqual(view.horizontalScrollBar().maximum(), 0)
                    self.assertFalse(view.horizontalScrollBar().isVisible())
                    self.assertEqual(item.text(), "[Video] " + LONG)
                    self.assertEqual(item.data(Qt.ItemDataRole.UserRole), {"media_id": "example"})
                    self.assertEqual(view.currentRow(), 0)
                    self.assertFalse(view.grab().isNull())

    def test_full_media_tooltip_preserves_status_and_literal_name(self):
        view = QListWidget()
        self.addCleanup(view.close)
        configure_compact_list(view)
        delegate = _MediaBakeIconDelegate(view, rebake_oven_icon())
        view.setItemDelegate(delegate)
        name = "[HTML] " + LONG + '<img src="probe">'
        item = QListWidgetItem(name)
        item.setToolTip("Needs Re-Bake")
        view.addItem(item)
        view.resize(200, 120)
        view.show()
        app.processEvents()
        index = view.model().index(0, 0)
        rect = view.visualItemRect(item)
        option = QStyleOptionViewItem()
        option.initFrom(view)
        option.rect = rect
        event = QHelpEvent(QEvent.Type.ToolTip, rect.center(), view.viewport().mapToGlobal(rect.center()))
        self.assertTrue(delegate.helpEvent(event, view, option, index))
        doc = QTextDocument()
        doc.setHtml(QToolTip.text())
        self.assertEqual(doc.toPlainText(), name + "\nNeeds Re-Bake")
        QToolTip.hideText()
        self.assertEqual(item.toolTip(), "Needs Re-Bake")

    def test_label_elides_on_resize_and_tooltip_is_literal(self):
        label = ElidingLabel("Text -- 1 of 3 points -- " + LONG + '<img src="probe">')
        self.addCleanup(label.close)
        label.resize(180, 40)
        label.show()
        app.processEvents()
        before = label.text()
        self.assertIn("…", before)
        self.assertTrue(before.startswith("Text"))
        label.resize(480, 40)
        app.processEvents()
        self.assertGreater(len(label.text()), len(before))
        doc = QTextDocument()
        doc.setHtml(label.toolTip())
        self.assertEqual(doc.toPlainText(), "Text -- 1 of 3 points -- " + LONG + '<img src="probe">')
        label.setWordWrap(True)
        label.setText("A longer operator warning: " + LONG)
        self.assertEqual(label.text(), "A longer operator warning: " + LONG)
        label.clear()
        self.assertEqual(label.text(), "")
        self.assertEqual(label.toolTip(), "")

    def test_queue_delegate_reserves_suffix_and_keeps_model(self):
        source = (ROOT / "chi_rho_studio/main_window.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_QueueDividerDelegate")
        namespace = dict(globals())
        exec(compile(ast.Module(body=[node], type_ignores=[]), "queue delegate", "exec"), namespace)
        delegate_class = namespace["_QueueDividerDelegate"]
        view = QListWidget()
        self.addCleanup(view.close)
        configure_compact_list(view)
        delegate = delegate_class(view)
        view.setItemDelegate(delegate)
        text = "[Text] " + LONG + " — UP NEXT"
        item = QListWidgetItem(text)
        item.setData(delegate_class.STATUS_SUFFIX_ROLE, " — UP NEXT")
        view.addItem(item)
        view.resize(250, 100)
        view.show()
        app.processEvents()
        opt = QStyleOptionViewItem()
        opt.initFrom(view)
        opt.widget = view
        opt.rect = view.visualItemRect(item)
        delegate.initStyleOption(opt, view.model().index(0, 0))
        elide_item_option(opt, suffix=item.data(delegate_class.STATUS_SUFFIX_ROLE))
        self.assertTrue(opt.text.endswith(" — UP NEXT"))
        self.assertEqual(item.text(), text)


if __name__ == "__main__":
    unittest.main()
