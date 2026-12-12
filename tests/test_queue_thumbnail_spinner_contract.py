"""Exercise the queue camera's temporary busy state with real Qt widgets."""
from __future__ import annotations
import ast
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor,QIcon,QPainter,QPen,QPixmap
from PySide6.QtWidgets import QApplication,QToolButton,QWidget
ROOT=Path(__file__).resolve().parents[1]
TREE=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())

def camera(kind):
    p=QPixmap(20,20);p.fill(QColor('red' if kind=='camera' else 'blue'));return QIcon(p)

def method(name):
    node=next(n for n in ast.walk(TREE) if isinstance(n,ast.FunctionDef) and n.name==name)
    ns=dict(QIcon=QIcon,QPixmap=QPixmap,QColor=QColor,QPainter=QPainter,QPen=QPen,
            Qt=Qt,QTimer=QTimer,sys=sys,_operator_icon=camera,
            occurrence_id=lambda item:item['occurrence_id'],
            occurrence_thumbnail_path=lambda root,item:root/'preview.png')
    if name!='_queue_preview_spinner_icon':ns['_queue_preview_spinner_icon']=method('_queue_preview_spinner_icon')
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'main_window.py','exec'),ns)
    return ns[name]

class Host(QWidget):
    _refresh_queue_hover_preview_button=method('_refresh_queue_hover_preview_button')
    _set_queue_thumbnail_busy=method('_set_queue_thumbnail_busy')
    _update_queue_thumbnail_spinner=method('_update_queue_thumbnail_spinner')
    _set_queue_hover_previews_visible=method('_set_queue_hover_previews_visible')
    _enqueue_queue_thumbnail=method('_enqueue_queue_thumbnail')
    _queue_thumbnail_directory=method('_queue_thumbnail_directory')
    def __init__(self,root):
        super().__init__()
        self.i18n=SimpleNamespace(tr=lambda key,fallback:fallback)
        self.queue_hover_previews_visible=True
        self.queue_previews_enabled=True
        self.queue_hover_preview_button=QToolButton(self)
        self.queue_hover_preview_button.setCheckable(True)
        self.queue_hover_preview_button.toggled.connect(self._set_queue_hover_previews_visible)
        self.saved=0;self.idle=False;self.jobs=[]
        self._save_session=lambda:setattr(self,'saved',self.saved+1)
        self.cef_custom_html=SimpleNamespace(queue_thumbnails_idle=lambda:self.idle,
            enqueue_queue_thumbnail=lambda *args:self.jobs.append(args))
        self.workspace=SimpleNamespace(paths=SimpleNamespace(thumbnails=root))
        self.guest_session_root=None; self._guest_bulk_thumbnail_ids=set()
        self._queue_thumbnail_renderer_state=lambda item:{'revision':1}
        self._saved_queue_media_issue=lambda item:""
        self._refresh_queue_hover_preview_button()

class SpinnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.host=Host(Path(self.tmp.name))
    def tearDown(self):
        self.host._set_queue_thumbnail_busy(False);self.host.close();self.tmp.cleanup()

    def test_animates_and_keeps_toggle_clickable(self):
        h=self.host;h._set_queue_thumbnail_busy(True)
        self.assertTrue(h._queue_thumbnail_spinner_timer.isActive())
        before=h.queue_hover_preview_button.icon().cacheKey()
        h._update_queue_thumbnail_spinner()
        self.assertNotEqual(h.queue_hover_preview_button.icon().cacheKey(),before)
        self.assertIn('Updating queue previews',h.queue_hover_preview_button.toolTip())
        self.assertIn('Hide hover previews',h.queue_hover_preview_button.toolTip())
        h.queue_hover_preview_button.click()
        self.assertFalse(h.queue_hover_previews_visible)
        self.assertEqual(h.saved,1)
        self.assertIn('Show hover previews',h.queue_hover_preview_button.toolTip())

    def test_completion_restores_current_visibility_state(self):
        h=self.host;h._set_queue_thumbnail_busy(True)
        h.queue_hover_preview_button.click();h.idle=True;h._update_queue_thumbnail_spinner()
        self.assertFalse(h._queue_thumbnail_busy)
        self.assertFalse(h._queue_thumbnail_spinner_timer.isActive())
        self.assertEqual(h.queue_hover_preview_button.toolTip(),'Show hover previews')
        self.assertFalse(h.queue_hover_preview_button.isChecked())
        pixel=h.queue_hover_preview_button.icon().pixmap(20,20).toImage().pixelColor(10,10)
        self.assertEqual(pixel,QColor('blue'))

    def test_missing_manager_restores_normal_icon(self):
        h=self.host;h._set_queue_thumbnail_busy(True);h.cef_custom_html=None
        h._update_queue_thumbnail_spinner()
        self.assertFalse(h._queue_thumbnail_busy)
        self.assertEqual(h.queue_hover_preview_button.toolTip(),'Hide hover previews')

    def test_existing_thumbnail_does_not_start_spinner(self):
        h=self.host;(Path(self.tmp.name)/'preview.png').write_bytes(b'existing')
        h._enqueue_queue_thumbnail({'occurrence_id':'one'})
        self.assertFalse(getattr(h,'_queue_thumbnail_busy',False));self.assertEqual(h.jobs,[])

    def test_actual_enqueue_starts_spinner(self):
        h=self.host;h._enqueue_queue_thumbnail({'occurrence_id':'one'})
        self.assertEqual(len(h.jobs),1);self.assertTrue(h._queue_thumbnail_busy)
        h.idle=True;h._update_queue_thumbnail_spinner()
        self.assertFalse(h._queue_thumbnail_busy)

    def test_capture_failure_or_cancel_idle_stops_spinner(self):
        h=self.host;h._set_queue_thumbnail_busy(True)
        h.idle=True # Failed/cancelled captures retire their jobs in the renderer.
        h._update_queue_thumbnail_spinner()
        self.assertFalse(h._queue_thumbnail_spinner_timer.isActive())

if __name__=='__main__':unittest.main()
