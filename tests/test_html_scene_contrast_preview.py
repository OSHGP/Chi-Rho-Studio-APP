from pathlib import Path
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from chi_rho_studio.html_scene_contrast_preview import HtmlSceneContrastPreview
from chi_rho_studio.media_library import MediaLibrary
from test_html_scene_image_contrast import png, manifest

APP=QCoreApplication.instance() or QCoreApplication([])


def pump_until(predicate):
    end=time.monotonic()+3
    while not predicate() and time.monotonic()<end:
        APP.processEvents()
        threading.Event().wait(.005)
    assert predicate(), 'timed out waiting for contrast worker'


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.library=MediaLibrary(self.root/'library')
        self.source=self.root/'source';self.source.mkdir()
        (self.source/'index.html').write_text('<html><body>test</body></html>')
        (self.source/'crs-scene.json').write_text(json.dumps(manifest()))
        self.media=self.library.import_html(self.source/'index.html','Contrast')
        image=self.root/'image.png';image.write_bytes(png())
        self.url=self.library.install_html_scene_image_asset(self.media['id'],image)
        self.preview=HtmlSceneContrastPreview();self.events=[]
        self.preview.changed.connect(lambda:self.events.append(True))

    def tearDown(self):
        self.preview.close();self.temp.cleanup()

    def snapshot(self,url=None):
        return self.preview.snapshot(self.library,self.media,manifest(),{'slides':[{'background':url or self.url}]})

    def test_async_result_reuse_and_actual_owner_resolver(self):
        first=self.snapshot();self.assertIsNone(first[self.url])
        pump_until(lambda:bool(self.events))
        ready=self.snapshot();self.assertEqual(ready[self.url]['luma'],'ff'*1024)
        generation=self.preview._generation
        self.snapshot();self.assertEqual(generation,self.preview._generation)
        other=self.library.import_html(self.source/'index.html','Other')
        bad=self.preview.snapshot(self.library,other,manifest(),{'slides':[{'background':self.url}]})
        self.assertIsNone(bad[self.url]);self.events.clear()
        pump_until(lambda:bool(self.events))
        self.assertIsNone(self.preview.snapshot(self.library,other,manifest(),{'slides':[{'background':self.url}]})[self.url])

    def test_latest_selection_discards_old_result_and_close_is_nonblocking(self):
        entered=threading.Event();release=threading.Event();calls=[]
        def evaluate(request):
            calls.append(request.visible_id)
            if len(calls)==1:entered.set();release.wait(3)
            return {'from':request.visible_id}
        self.preview._worker._evaluate=evaluate
        self.snapshot();self.assertTrue(entered.wait(1))
        image=self.root/'next.png';image.write_bytes(png('black'))
        second=self.library.install_html_scene_image_asset(self.media['id'],image)
        self.snapshot(second);release.set()
        pump_until(lambda:bool(self.events))
        self.assertEqual(self.snapshot(second),{second:{'from':second}})
        self.assertEqual(len(self.events),1)
        # An outstanding job cannot retain/deliver a widget callback after close.
        entered.clear();release.clear()
        def slow(request):entered.set();release.wait(3);return {'late':True}
        self.preview._worker._evaluate=slow
        self.snapshot();self.assertTrue(entered.wait(1))
        start=time.monotonic();self.preview.close();self.assertLess(time.monotonic()-start,.1)
        release.set();APP.processEvents();self.preview._poll()
        self.assertEqual(len(self.events),1)
        self.assertEqual(self.snapshot(),{})

    def test_missing_image_and_disabled_capability_keep_theme_without_worker_loop(self):
        self.library.resolve_html_scene_image_asset(self.media['id'],self.url).unlink()
        self.assertEqual(self.snapshot(),{self.url:None})
        pump_until(lambda:bool(self.events))
        self.assertFalse(self.preview._timer.isActive())
        self.assertEqual(self.preview.snapshot(self.library,self.media,manifest(False),{'slides':[{'background':self.url}]}),{})
        self.assertFalse(self.preview._timer.isActive())

if __name__=='__main__':unittest.main()
