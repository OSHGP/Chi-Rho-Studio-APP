from __future__ import annotations

import time
import threading
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import QApplication

from chi_rho_studio.html_package_update_dialog import HtmlPackageUpdateDialog
import test_html_package_updates as fixtures


APP = QApplication.instance() or QApplication([])


class Translator:
    def tr(self, key, fallback, **values):
        return fallback.format(**values)


class UpdateDialogTests(unittest.TestCase):
    archive = fixtures.PackageUpdateTests.archive
    add = fixtures.PackageUpdateTests.add

    def setUp(self):
        fixtures.PackageUpdateTests.setUp(self)

    def finish_task(self, dialog):
        deadline = time.monotonic() + 5
        while dialog._task is not None and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(.005)
        self.assertIsNone(dialog._task, 'worker did not complete')

    def dialog(self, archive):
        dialog = HtmlPackageUpdateDialog(self.library, archive, Translator())
        self.finish_task(dialog)
        self.addCleanup(self.dispose_dialog, dialog)
        return dialog

    def dispose_dialog(self, dialog):
        dialog.close()
        dialog.dispose()
        dialog.deleteLater()
        APP.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_legacy_selection_needs_confirmation_and_consent_resets_when_selection_changes(self):
        self.add(identity=None); self.add('Evening', identity=None)
        dialog = self.dialog(self.archive())
        self.assertEqual(dialog.table.topLevelItemCount(), 2)
        self.assertFalse(dialog.selected())
        self.assertFalse(dialog.update_button.isEnabled())
        dialog.table.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)
        self.assertFalse(dialog.update_button.isEnabled())
        dialog.associate.setChecked(True)
        self.assertTrue(dialog.update_button.isEnabled())
        dialog.table.topLevelItem(1).setCheckState(0, Qt.CheckState.Checked)
        self.assertFalse(dialog.associate.isChecked())
        self.assertFalse(dialog.update_button.isEnabled())

    def test_update_only_checked_copy_with_plain_text_report(self):
        self.add('<b>Morning</b>'); self.add('Evening')
        dialog = self.dialog(self.archive())
        dialog.table.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)
        selected_id = dialog.selected()[0].item_id
        dialog.update_button.click()
        self.finish_task(dialog)
        self.assertEqual(dialog.updated_ids, [selected_id])
        self.assertIn('<b>Morning</b>', dialog.details.toPlainText())
        self.assertFalse(dialog.update_button.isEnabled())
        self.assertFalse(dialog.table.isEnabled())

    def test_incompatible_value_requires_reset_consent(self):
        self.add(controls=[fixtures.TEXT])
        dialog = self.dialog(self.archive(controls=[]))
        dialog.table.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)
        self.assertFalse(dialog.update_button.isEnabled())
        self.assertIn('message', dialog.details.toPlainText())
        dialog.accept_resets.setChecked(True)
        self.assertTrue(dialog.update_button.isEnabled())

    def test_busy_dialog_cannot_close_or_dispose_and_review_uses_worker_thread(self):
        self.add()
        gate = threading.Event()
        entered = threading.Event()
        original = HtmlPackageUpdateDialog._review
        thread_ids = []
        def slow_review(dialog, progress):
            thread_ids.append(threading.get_ident()); entered.set()
            gate.wait(3)
            return original(dialog, progress)
        with patch.object(HtmlPackageUpdateDialog, '_review', slow_review):
            dialog = HtmlPackageUpdateDialog(self.library, self.archive(), Translator())
            self.assertTrue(entered.wait(1))
            try:
                dialog.reject()
                self.assertIsNotNone(dialog._task)
                with self.assertRaises(RuntimeError):
                    dialog.dispose()
            finally:
                gate.set(); self.finish_task(dialog); self.dispose_dialog(dialog)
        self.assertNotEqual(thread_ids, [threading.get_ident()])

    def test_invalid_package_shows_error_without_mutation(self):
        item = self.add()
        before = self.library.get(item['id'])
        dialog = self.dialog(self.archive(identity=None))
        self.assertIn('stable package_id', dialog.details.toPlainText())
        self.assertFalse(dialog.update_button.isEnabled())
        self.assertEqual(self.library.get(item['id']), before)


if __name__ == '__main__':
    unittest.main()
