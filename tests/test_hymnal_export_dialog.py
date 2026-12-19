"""Long titles must not resize the Hymnal picker or change selection identity."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from chi_rho_studio.hymnal_export_dialog import HymnalExportDialog
from chi_rho_studio.text_safety import plain_text_tooltip


class Translator:
    def tr(self, key, default):
        return default


class HymnalExportDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_dialog_width_elision_tooltip_and_selection_identity(self):
        labels = [
            "Short title",
            "А" * 400 + "<one>" + "Б" * 400 + " [Host]",
            "А" * 400 + "<two>" + "Б" * 400 + " [Host]",
        ]
        dialog = HymnalExportDialog(labels, Translator())
        self.addCleanup(dialog.deleteLater)
        self.assertLessEqual(dialog.maximumWidth(), 640)
        self.assertEqual(dialog.minimumWidth(), dialog.maximumWidth())
        self.assertEqual(dialog.combo.count(), len(labels))
        self.assertEqual(dialog.combo.itemText(0), labels[0])
        for index in (1, 2):
            self.assertNotEqual(dialog.combo.itemText(index), labels[index])
            self.assertIn("…", dialog.combo.itemText(index))
            self.assertEqual(dialog.combo.itemData(index, Qt.ItemDataRole.ToolTipRole),
                             plain_text_tooltip(labels[index]))
            dialog.combo.setCurrentIndex(index)
            self.assertEqual(dialog.selected_index(), index)
            self.assertEqual(dialog.combo.toolTip(), plain_text_tooltip(labels[index]))
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.selected_index(), 2)

    def test_empty_and_cancel(self):
        empty = HymnalExportDialog([], Translator())
        self.addCleanup(empty.deleteLater)
        self.assertIsNone(empty.selected_index())
        dialog = HymnalExportDialog(["One"], Translator())
        self.addCleanup(dialog.deleteLater)
        dialog.reject()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)


if __name__ == "__main__":
    unittest.main()
