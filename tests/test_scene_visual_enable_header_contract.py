"""Visible-only Enable header behavior using production Qt header and methods."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, Signal, QPoint, QRect, QEvent, QCoreApplication
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHeaderView, QWidget, QStyleOptionButton, QStyleOptionHeader, QStyle, QTableWidget, QTableWidgetItem
ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
classes = [n for n in source.body if isinstance(n, ast.ClassDef) and n.name in {'CheckableHeaderView','ScenePackageHeaderView'}]
names = {'_settings_set_visible_scene_package_enabled', '_refresh_settings_scene_package_header_checkbox', '_settings_scene_package_key_at_row'}
methods = [n for n in ast.walk(source) if isinstance(n, ast.FunctionDef) and n.name in names]
ns = dict(Qt=Qt, QRect=QRect, QPalette=QPalette, QStyleOptionHeader=QStyleOptionHeader, Signal=Signal, QWidget=QWidget, QHeaderView=QHeaderView, QStyleOptionButton=QStyleOptionButton, QStyle=QStyle)
exec(compile(ast.fix_missing_locations(ast.Module(body=classes+[ast.ClassDef(name='Harness', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])), '<Enable header>', 'exec'), ns)

class EnableHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])
    def setUp(self):
        self.f = f = ns['Harness']()
        self.table = f.scene_package_table = QTableWidget(0, 6)
        self.header = ns['ScenePackageHeaderView'](Qt.Horizontal, self.table)
        self.table.setHorizontalHeader(self.header)
        self.table.setHorizontalHeaderLabels(['', 'Title', 'Type', 'Enable', 'Author', 'Details'])
        self.table.setColumnWidth(3, 110)
        self.calls = []
        f._settings_scene_package_apply_enabled = lambda updates: self.calls.append(updates)
        self.header.enableToggleRequested.connect(f._settings_set_visible_scene_package_enabled)
    def tearDown(self):
        self.table.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    def row(self, identity, enabled, selected=False, editable=True):
        row = self.table.rowCount(); self.table.insertRow(row)
        for column, checked in [(0, selected), (3, enabled)]:
            item = QTableWidgetItem()
            item.setData(Qt.UserRole, ('card_image', identity))
            item.setFlags(Qt.ItemIsEnabled | (Qt.ItemIsUserCheckable if editable else Qt.NoItemFlags))
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            self.table.setItem(row, column, item)
    def click(self):
        self.table.resize(800, 300); self.table.show(); self.app.processEvents()
        x = self.header.sectionViewportPosition(3) + self.header.sectionSize(3)//2
        QTest.mouseClick(self.header.viewport(), Qt.LeftButton, pos=QPoint(x, self.header.height()//2))
    def test_mixed_enable_then_disable_only_visible(self):
        self.row('visible-a', True, selected=True)
        self.row('visible-b', False)
        self.f._refresh_settings_scene_package_header_checkbox()
        self.assertEqual(self.header._enable_state, Qt.PartiallyChecked)
        self.click()
        self.assertEqual(self.calls[-1], {('card_image','visible-a'):True, ('card_image','visible-b'):True})
        self.assertEqual(self.table.item(0,0).checkState(), Qt.Checked)
        self.assertEqual(self.table.item(1,0).checkState(), Qt.Unchecked)
        for row in range(2): self.table.item(row,3).setCheckState(Qt.Checked)
        self.f._refresh_settings_scene_package_header_checkbox(); self.click()
        self.assertEqual(self.calls[-1], {('card_image','visible-a'):False, ('card_image','visible-b'):False})
    def test_empty_filter_and_read_only_rows(self):
        self.f._refresh_settings_scene_package_header_checkbox()
        self.assertFalse(self.header._enable_available)
        self.click(); self.assertEqual(self.calls, [])
        self.row('read-only', True, editable=False)
        self.f._refresh_settings_scene_package_header_checkbox()
        self.assertFalse(self.header._enable_available)
        self.f._settings_set_visible_scene_package_enabled(False)
        self.assertEqual(self.calls[-1], {})
    def test_select_and_enable_states_independent_in_rtl(self):
        self.row('one', False, selected=True)
        self.table.setLayoutDirection(Qt.RightToLeft)
        self.f._refresh_settings_scene_package_header_checkbox()
        self.assertEqual(self.header._check_state, Qt.Checked)
        self.assertEqual(self.header._enable_state, Qt.Unchecked)
        self.click()
        self.assertEqual(self.calls[-1], {('card_image','one'):True})
        self.assertEqual(self.header._check_state, Qt.Checked)

if __name__ == '__main__': unittest.main()
