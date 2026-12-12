"""Native selected-copy review, using real isolated component ZIPs."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import time
import unittest
from pathlib import Path
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication

from chi_rho_studio.component_package_update_dialog import ComponentPackageUpdateDialog
import test_component_package_updates as fixtures


class Translator:
    def tr(self, key, default, **values):return default.format(**values)


class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.fixture=fixtures.ComponentUpdateTests(methodName='runTest');self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.dialogs=[]
        self.addCleanup(self.cleanup_dialogs)

    def cleanup_dialogs(self):
        for dialog in self.dialogs:
            self.wait(dialog);dialog.dispose();dialog.close();dialog.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def wait(self, dialog):
        deadline=time.monotonic()+6
        while dialog._task is not None and time.monotonic()<deadline:
            self.app.processEvents();time.sleep(.001)
        self.assertIsNone(dialog._task,'Background review/action did not finish')

    def dialog(self, archive):
        dialog=ComponentPackageUpdateDialog(self.fixture.manager,archive,Translator())
        self.dialogs.append(dialog);self.wait(dialog);return dialog

    def test_worker_update_requires_explicit_selection_and_script_consent(self):
        f=self.fixture;item=f.manager.install(f.archive(worker=True),display_name='<b>Morning</b>')
        dialog=self.dialog(f.archive(version='2',worker=True))
        self.assertFalse(dialog.update_button.isEnabled())
        self.assertEqual(dialog.table.topLevelItem(0).text(0),'<b>Morning</b>')
        row=dialog.table.topLevelItem(0);row.setCheckState(0,Qt.CheckState.Checked)
        self.assertFalse(dialog.update_button.isEnabled())
        dialog.authorize_script.setChecked(True);self.assertTrue(dialog.update_button.isEnabled())
        dialog._apply();self.assertFalse(dialog.close_button.isEnabled())
        with self.assertRaises(RuntimeError):dialog.dispose()
        self.wait(dialog)
        self.assertEqual(dialog.updated_ids,[item['id']])
        self.assertEqual(f.manager.get_background(item['id'])['version'],'2')

    def test_selecting_other_copy_clears_association_reset_and_script_consents(self):
        f=self.fixture
        f.manager.install(f.archive(worker=True),install_copy=True,display_name='First')
        f.manager.install(f.archive(worker=True),install_copy=True,display_name='Second')
        dialog=self.dialog(f.archive(version='2',worker=True))
        dialog.table.topLevelItem(0).setCheckState(0,Qt.CheckState.Checked)
        dialog.associate.setChecked(True);dialog.accept_resets.setChecked(True);dialog.authorize_script.setChecked(True)
        dialog.table.topLevelItem(1).setCheckState(0,Qt.CheckState.Checked)
        self.assertFalse(dialog.associate.isChecked());self.assertFalse(dialog.accept_resets.isChecked())
        self.assertFalse(dialog.authorize_script.isChecked());self.assertFalse(dialog.update_button.isEnabled())

    def test_cancel_review_leaves_installed_copies_unchanged(self):
        f=self.fixture;item=f.manager.install(f.archive(),display_name='Unchanged')
        before=fixtures.tree_checksum(f.target(item));metadata=f.manager.library_metadata_path.read_bytes()
        dialog=self.dialog(f.archive(version='2'));dialog.reject()
        self.assertEqual(dialog.updated_ids,[])
        self.assertEqual(fixtures.tree_checksum(f.target(item)),before)
        self.assertEqual(f.manager.library_metadata_path.read_bytes(),metadata)

    def test_invalid_package_review_shows_error_without_mutation(self):
        f=self.fixture;item=f.manager.install(f.archive());before=fixtures.tree_checksum(f.target(item))
        dialog=self.dialog(f.archive(version='2',native_renderer=True))
        self.assertTrue(dialog.review_error);self.assertFalse(dialog.update_button.isEnabled())
        self.assertEqual(fixtures.tree_checksum(f.target(item)),before)


if __name__=='__main__':unittest.main()
