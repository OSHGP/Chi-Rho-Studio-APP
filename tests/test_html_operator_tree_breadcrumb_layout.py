"""Native TreeView breadcrumb row and navigation regression; no CEF/package needed."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QHBoxLayout
from chi_rho_studio.html_operator_widgets import TreeControl

APP = QApplication.instance() or QApplication([])


class Translator:
    def tr(self, _key, fallback):
        return fallback


def definition():
    return {
        "id": "destinations",
        "type": "tree",
        "label": "Atlas destinations",
        "enabled": True,
        "current": None,
        "nodes": [
            {
                "id": "collections",
                "label": "Collections",
                "enabled": True,
                "children": [
                    {
                        "id": "regions",
                        "label": "Regions",
                        "enabled": True,
                        "children": [
                            {"id": "galilee", "label": "Galilee", "enabled": True}
                        ],
                    }
                ],
            }
        ],
    }


class TreeBreadcrumbLayoutTests(unittest.TestCase):
    def setUp(self):
        self.dispatched = []
        self.control = TreeControl(
            definition(), Translator(), self.dispatched.append
        )
        self.addCleanup(self.control.deleteLater)

    def test_breadcrumb_occupies_own_row_after_back_home(self):
        layout = self.control.layout()
        row = layout.itemAt(1).layout()
        self.assertIsInstance(row, QHBoxLayout)
        self.assertIs(row.itemAt(0).widget(), self.control.back)
        self.assertIs(row.itemAt(1).widget(), self.control.home)
        # Third item is stretch, NOT the breadcrumb.
        self.assertIsNone(row.itemAt(2).widget())
        self.assertEqual(row.count(), 3)
        self.assertIs(layout.itemAt(2).widget(), self.control.breadcrumb)
        self.assertIs(layout.itemAt(3).widget(), self.control.tree)
        self.assertEqual(self.control.breadcrumb.path, "Atlas destinations")
        self.assertFalse(self.control.back.isEnabled())
        self.assertFalse(self.control.home.isEnabled())

    def test_breadcrumb_updates_and_navigation_remains_local(self):
        tree = self.control
        tree.enter(tree.items["collections"])
        self.assertEqual(tree.breadcrumb.path, "Atlas destinations / Collections")
        self.assertTrue(tree.back.isEnabled())
        self.assertTrue(tree.home.isEnabled())
        tree.enter(tree.items["regions"])
        self.assertEqual(
            tree.breadcrumb.path, "Atlas destinations / Collections / Regions"
        )
        tree.back.click()
        self.assertEqual(tree.breadcrumb.path, "Atlas destinations / Collections")
        tree.home.click()
        self.assertEqual(tree.breadcrumb.path, "Atlas destinations")
        self.assertFalse(tree.back.isEnabled())
        self.assertFalse(tree.home.isEnabled())
        self.assertEqual(self.dispatched, [])


if __name__ == "__main__":
    unittest.main()
