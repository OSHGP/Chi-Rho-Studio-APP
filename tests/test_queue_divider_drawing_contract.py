"""Render divider rows in narrow/wide LTR/RTL queue views using real Qt."""
import ast
import os
from pathlib import Path
import unittest
from unittest.mock import Mock
from PySide6.QtTest import QTest
from chi_rho_studio.operator_text import CompactListDelegate, elide_item_option
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtGui import QPalette, QFontMetricsF, QPixmap
from PySide6.QtWidgets import (QApplication, QStyledItemDelegate, QStyleOptionViewItem,
    QStyle, QListWidget, QListWidgetItem, QWidget, QLineEdit)

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == '_QueueDividerDelegate')
ns = dict(globals())
exec(compile(ast.Module(body=[node], type_ignores=[]), 'production', 'exec'), ns)
app = QApplication.instance() or QApplication([])

class DividerDrawingContract(unittest.TestCase):
    def test_enter_in_name_field_uses_add_divider_handler(self):
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_queue_panel')
        hookup = next(n for n in method.body if isinstance(n, ast.Expr)
                      and 'queue_divider_name.returnPressed.connect' in ast.unparse(n))
        host = type('Host', (), {})()
        host.queue_divider_name = QLineEdit()
        host._add_queue_divider = Mock()
        exec(compile(ast.Module(body=[hookup], type_ignores=[]), 'production', 'exec'), {'self': host})
        host.queue_divider_name.setText('Message')
        QTest.keyClick(host.queue_divider_name, Qt.Key.Key_Return)
        host._add_queue_divider.assert_called_once_with()
        host.queue_divider_name.close()

    def test_dividers_draw_at_both_widths_and_directions_with_selection(self):
        for direction in [Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft]:
            for width in [160, 380]:
                with self.subTest(direction=direction, width=width):
                    view = QListWidget()
                    view.setLayoutDirection(direction)
                    view.setItemDelegate(ns['_QueueDividerDelegate'](view))
                    view.resize(width, 160)
                    divider = QListWidgetItem('Prayer / Closing with a long section name')
                    divider.setData(Qt.ItemDataRole.UserRole, True)
                    view.addItem(divider)
                    view.addItem('[Hymn] I Am Resolved')
                    view.setCurrentRow(0)
                    view.show()
                    app.processEvents()
                    image = view.grab().toImage()
                    self.assertFalse(image.isNull())
                    self.assertTrue(view.visualItemRect(divider).isValid())
                    self.assertTrue(divider.flags() & Qt.ItemFlag.ItemIsSelectable)
                    view.close()

if __name__ == '__main__': unittest.main()
