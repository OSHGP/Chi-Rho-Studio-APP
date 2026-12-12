"""Check actual Info group geometry without loading the application window."""
import ast
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGroupBox, QStyle, QStyleOptionGroupBox, QToolButton

ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text())
info_group = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == "_InfoGroupBox")
namespace = dict(QGroupBox=QGroupBox, QWidget=object, QStyle=QStyle,
                 QStyleOptionGroupBox=QStyleOptionGroupBox, Qt=Qt,
                 _InfoToolButton=QToolButton)
exec(compile(ast.Module(body=[info_group], type_ignores=[]), "InfoGroupBox", "exec"), namespace)


class InfoGeometryTests(unittest.TestCase):
    def test_button_stays_outside_title_in_both_directions(self):
        app = QApplication.instance() or QApplication([])
        for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
            for title in ("Queue Item Settings", "הגדרות פריט בתור"):
                with self.subTest(direction=direction, title=title):
                    group = namespace["_InfoGroupBox"](title)
                    group.setLayoutDirection(direction)
                    group.info_button.setFixedSize(18, 18)
                    group.resize(360, 160)
                    group.show()
                    app.processEvents()
                    for width in (360, 480):
                        group.resize(width, 160)
                        app.processEvents()
                        option = QStyleOptionGroupBox()
                        group.initStyleOption(option)
                        label = group.style().subControlRect(
                            QStyle.ComplexControl.CC_GroupBox, option,
                            QStyle.SubControl.SC_GroupBoxLabel, group)
                        button = group.info_button.geometry()
                        self.assertFalse(button.intersects(label))
                        self.assertTrue(group.rect().contains(button))
                        if direction == Qt.LayoutDirection.RightToLeft:
                            self.assertLess(button.right(), label.left())
                        else:
                            self.assertGreater(button.left(), label.right())
                    group.close()


if __name__ == "__main__":
    unittest.main()
