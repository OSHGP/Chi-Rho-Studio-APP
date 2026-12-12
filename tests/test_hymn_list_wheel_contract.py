"""Native Qt wheel delivery reproduces the nested Hymn-tab jump."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import ast
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QScrollArea, QListWidget, QLabel
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

source = ast.parse((Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py').read_text())
production = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == '_HymnLibraryListWidget')
exec(compile(ast.Module(body=[production], type_ignores=[]), 'Production hymn list', 'exec'))
app = QApplication.instance() or QApplication([])


class HymnListWheel(unittest.TestCase):
    def test_wheel_at_either_end_keeps_outer_tab_still(self):
        window = QWidget()
        outer_layout = QVBoxLayout(window)
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        content = QWidget()
        content.setMinimumHeight(1000)
        layout = QVBoxLayout(content)
        library = _HymnLibraryListWidget()
        library.setFixedHeight(180)
        library.addItems([f'Hymn {i}' for i in range(50)])
        layout.addWidget(library)
        layout.addWidget(QLabel('Output Visuals'))
        layout.addStretch()
        outer.setWidget(content)
        outer_layout.addWidget(outer)
        window.resize(400, 400)
        window.show()
        app.processEvents()
        self.addCleanup(window.close)
        self.addCleanup(window.deleteLater)
        outer.verticalScrollBar().setValue(0)
        library.setCurrentRow(49)
        app.processEvents()
        bar = library.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        position = library.viewport().mapTo(window, QPoint(20, 20))
        # At the end, the old QListWidget ignored this native wheel gesture and
        # Qt delivered it to the outer scroll area, moving the entire tab.
        QTest.wheelEvent(window.windowHandle(), position, QPoint(0, -120))
        app.processEvents()
        self.assertEqual(bar.value(), bar.maximum())
        self.assertEqual(outer.verticalScrollBar().value(), 0)
        self.assertEqual(library.currentRow(), 49)
        QTest.wheelEvent(window.windowHandle(), position, QPoint(0, 120))
        app.processEvents()
        self.assertLess(bar.value(), bar.maximum())
        self.assertEqual(outer.verticalScrollBar().value(), 0)
        bar.setValue(0)
        QTest.wheelEvent(window.windowHandle(), position, QPoint(0, 120))
        app.processEvents()
        self.assertEqual(outer.verticalScrollBar().value(), 0)
        # The page remains scrollable when the pointer is outside the library.
        outside = content.mapTo(window, QPoint(20, 250))
        QTest.wheelEvent(window.windowHandle(), outside, QPoint(0, -120))
        app.processEvents()
        self.assertGreater(outer.verticalScrollBar().value(), 0)


if __name__ == '__main__':
    unittest.main()
