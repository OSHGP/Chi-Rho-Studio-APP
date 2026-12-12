"""Check actual Qt hymn-number ordering and retained row identity."""
from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text(encoding="utf-8"))
node = next(n for n in tree.body if isinstance(n, ast.ClassDef)
            and n.name == "_HymnNumberItem")
namespace = {"QTableWidgetItem": QTableWidgetItem, "re": re}
exec(compile(ast.Module(body=[node], type_ignores=[]), "<hymn number>", "exec"), namespace)
NumberItem = namespace["_HymnNumberItem"]


class HymnNumberSortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def check_order(self, values, expected):
        table = QTableWidget(len(values), 2)
        for row, number in enumerate(values):
            item = NumberItem(number)
            item.setData(Qt.ItemDataRole.UserRole, ("host", row))
            table.setItem(row, 0, item)
            table.setItem(row, 1, QTableWidgetItem("hymn-" + str(row)))
        for order, result in (
            (Qt.SortOrder.AscendingOrder, expected),
            (Qt.SortOrder.DescendingOrder, list(reversed(expected))),
        ):
            table.sortItems(0, order)
            self.assertEqual([table.item(row, 0).text() for row in range(len(values))], result)
            for row in range(len(values)):
                item = table.item(row, 0)
                identity = item.data(Qt.ItemDataRole.UserRole)
                self.assertEqual(table.item(row, 1).text(), "hymn-" + str(identity[1]))
                self.assertEqual(item.text(), values[identity[1]])

    def test_numbers_from_report(self):
        self.check_order(
            ["7", "635", "6", "5", "5", "41", "4", "4", "363", "323",
             "3", "3", "227", "222"],
            ["3", "3", "4", "4", "5", "5", "6", "7", "41", "222", "227",
             "323", "363", "635"])

    def test_suffixes_leading_zeros_text_and_missing_numbers(self):
        self.check_order(
            ["", "12b", "10", "A10", "002", "12a", "2", "A2", "3", "12", "١٣"],
            ["002", "2", "3", "10", "12", "12a", "12b", "١٣", "A2", "A10", ""])


if __name__ == "__main__":
    unittest.main()
