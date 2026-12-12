"""Actual Qt collection routing and explicit checkbox selection."""
import time
import unittest
from PySide6.QtCore import Qt, QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
from chi_rho_studio.component_package_update_dialog import ComponentPackageUpdateDialog
from chi_rho_studio.image_collection_updates import ImageCollectionUpdate
import test_image_collection_updates as fixtures

class Translator:
    def tr(self,key,default,**values):return default.format(**values)

class ImageDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.fixture=fixtures.ImageUpdateTests(methodName='runTest');self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.dialogs=[];self.addCleanup(self.cleanup_dialogs)

    def wait(self,d):
        deadline=time.monotonic()+6
        while d._task is not None and time.monotonic()<deadline:
            self.app.processEvents();time.sleep(.001)
        self.assertIsNone(d._task)

    def cleanup_dialogs(self):
        for d in self.dialogs:
            self.wait(d);d.dispose();d.close();d.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def dialog(self,archive):
        d=ComponentPackageUpdateDialog(self.fixture.manager,archive,Translator())
        self.dialogs.append(d);self.wait(d);return d

    def test_collection_uses_review_and_updates_only_checked_image(self):
        f=self.fixture;f.manager.install_image_collection(f.archive())
        d=self.dialog(f.archive('2.0.0',color='blue'))
        self.assertIsInstance(d.session,ImageCollectionUpdate)
        self.assertFalse(d.update_button.isEnabled());self.assertEqual(len(d.selected()),0)
        self.assertFalse(d.authorize_script.isVisible())
        self.assertEqual(d.table.headerItem().text(0),'Installed image')
        row=d.table.topLevelItem(1);row.setCheckState(0,Qt.CheckState.Checked)
        self.assertTrue(d.update_button.isEnabled())
        self.assertIn('Keep local names',d.details.toPlainText())
        d._apply();self.wait(d)
        self.assertEqual(d.updated_ids,['example.image.1'])
        items=f.manager._read_image_library()['items']
        self.assertEqual(items[0]['collection_version'],'1.0.0')
        self.assertEqual(items[1]['collection_version'],'2.0.0')

    def test_cancel_review_and_no_matches_leave_library_unchanged(self):
        f=self.fixture;f.manager.install_image_collection(f.archive());before=f.snapshot()
        d=self.dialog(f.archive('2.0.0'));d.reject()
        self.assertEqual(before,f.snapshot())
        empty=self.dialog(f.archive('2.0.0',collection='unrelated.collection'))
        self.assertIn('No matching installed images',empty.details.toPlainText())
        self.assertFalse(empty.update_button.isEnabled());self.assertEqual(before,f.snapshot())

if __name__=='__main__':unittest.main()
