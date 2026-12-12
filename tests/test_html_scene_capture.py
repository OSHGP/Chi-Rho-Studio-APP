"""Authoring capture with real Qt editors and the token-scoped HTTP transport."""
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QLabel, QPushButton
from chi_rho_studio.html_scene_capture import capture_controls, normalize_capture_definition, validate_capture_values
from chi_rho_studio.html_scene_manifest import load_html_scene_manifest, HtmlSceneManifestError
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MediaDetailsDialog, _HtmlSceneRepeatableEditor
from chi_rho_studio.package_messages import package_error_text
from chi_rho_studio.server import OutputServer, SceneHTTPServer, SceneRequestHandler
from chi_rho_studio.state import OutputState
from test_media_preview_pointer_input import Manager, Session, frame
from chi_rho_studio import cef_custom_html as cef

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]
CONTROL = {'id':'stops','type':'repeatable','label':'Stops','item_label':'Stop',
    'min_items':0,'max_items':10,'preview_focus':True,
    'preview_capture':{'label':'Capture & View','target_label':'Receive View','fields':['view']},
    'controls':[{'id':'name','type':'text','label':'Name','default':''},
                {'id':'view','type':'text','label':'View','default':''}]}
MANIFEST = {'schema':'chi-rho-studio.scene','version':1,'uses':[],'controls':[CONTROL]}
ROWS = [{'name':'Jerusalem','view':'640,360,1'}, {'name':'Harbor','view':'320,370,2'}]

class CaptureValidationTests(unittest.TestCase):
    def test_manifest_roundtrip_and_legacy_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'crs-scene.json';path.write_text(json.dumps(MANIFEST))
            loaded=load_html_scene_manifest(Path(folder))
            self.assertEqual(capture_controls(loaded)['stops']['preview_capture'],CONTROL['preview_capture'])
            legacy=copy.deepcopy(MANIFEST);legacy['controls'][0].pop('preview_capture')
            path.write_text(json.dumps(legacy));self.assertEqual(capture_controls(load_html_scene_manifest(Path(folder))),{})

    def test_bad_declarations_rejected_and_russian_reason_localized(self):
        en=TranslationManager(ROOT/'locales','en-US');ru=TranslationManager(ROOT/'locales','ru-RU')
        invalid=[{}, {'label':'x','target_label':'y','fields':[]},
                 {'label':'x','target_label':'y','fields':['name','name']},
                 {'label':'x','target_label':'y','fields':['missing']},
                 {'label':'\n','target_label':'y','fields':['view']},
                 {'label':'x','target_label':'y','fields':['view'],'extra':True}]
        for spec in invalid:
            with self.subTest(spec=spec), tempfile.TemporaryDirectory() as folder:
                m=copy.deepcopy(MANIFEST);m['controls'][0]['preview_capture']=spec
                (Path(folder)/'crs-scene.json').write_text(json.dumps(m))
                with self.assertRaises(HtmlSceneManifestError) as error:load_html_scene_manifest(Path(folder))
                reason=package_error_text(ru,error.exception)
                self.assertRegex(reason,'[А-Яа-я]');self.assertNotIn('Technical details',reason)
                self.assertNotIn('must ',reason);self.assertEqual(package_error_text(en,error.exception),str(error.exception))

    def test_structured_or_formatted_fields_rejected(self):
        for child in ({'id':'view','type':'image'}, {'id':'view','type':'text','format':'url'},
                      {'id':'view','type':'text','church_identity':True}):
            with self.subTest(child=child),self.assertRaises(ValueError):
                normalize_capture_definition(CONTROL['preview_capture'],[child])

    def test_reply_requires_exact_bounded_scalar_values(self):
        self.assertEqual(validate_capture_values(CONTROL,{'view':'640,360,2'}),{'view':'640,360,2'})
        for values in ({},{'view':'x','name':'oops'},{'view':{}},{'view':'a'*4001},{'view':'\x00'},[]):
            with self.subTest(values=repr(values)[:60]),self.assertRaises(ValueError):validate_capture_values(CONTROL,values)

    def test_numeric_checkbox_and_choice_validation(self):
        c=copy.deepcopy(CONTROL);c['controls']=[{'id':'n','type':'spinbox','min':0,'max':4},
            {'id':'b','type':'checkbox'},{'id':'s','type':'choice','options':['A','B']}]
        c['preview_capture']['fields']=['n','b','s']
        self.assertEqual(validate_capture_values(c,{'n':2,'b':True,'s':'B'})['n'],2)
        for n,b,s in [(True,True,'A'),(5,True,'A'),(float('nan'),True,'A'),(10**400,True,'A'),(2,1,'A'),(2,False,'C')]:
            with self.assertRaises(ValueError):validate_capture_values(c,dict(n=n,b=b,s=s))

class CaptureTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name)
        self.live=OutputState();self.live_before=copy.deepcopy(self.live._state)
        self.server=OutputServer(root,root/'assets',root/'installed',root/'bundled',self.live)
        self.httpd=SceneHTTPServer(('127.0.0.1',0),SceneRequestHandler,root,root/'assets',root/'installed',root/'bundled',self.live)
        self.server.httpd=self.httpd
        self.thread=threading.Thread(target=self.httpd.serve_forever,kwargs={'poll_interval':0.01},daemon=True);self.thread.start()
        self.addCleanup(self.server.stop)
        self.base='http://127.0.0.1:'+str(self.httpd.server_address[1])
        self.token=self.server.create_settings_preview_channel()
        self.state={'revision':3,'content_type':'announcement','media_kind':'html','html_url':'/map/index.html',
                    'settings_preview_capture':capture_controls(MANIFEST)}
        self.server.set_settings_preview_state(self.token,self.state)

    def post(self, nonce, values=None, **overrides):
        body={'token':self.token,'request':nonce,'revision':3,'control':'stops','values':{'view':'800,400,2'} if values is None else values}
        body.update(overrides)
        try:
            with urlopen(Request(self.base+'/api/settings-preview-capture',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=3) as response:
                return response.status,json.load(response)
        except HTTPError as error:return error.code,None

    def test_roundtrip_does_not_render_or_mutate_live_output(self):
        nonce=self.server.request_settings_preview_capture(self.token,'stops');self.assertTrue(nonce)
        self.assertEqual(self.server.settings_preview_capture_result(self.token,nonce)['status'],'pending')
        state=self.httpd.settings_preview_states[self.token]
        self.assertEqual(state['revision'],3)
        self.assertEqual(self.post(nonce),(200,{'ok':True,'current':True}))
        self.assertEqual(self.server.settings_preview_capture_result(self.token,nonce),{'status':'ok','values':{'view':'800,400,2'}})
        self.assertEqual(self.post(nonce,{'view':'different'})[1]['current'],False)
        self.assertEqual(self.server.settings_preview_capture_result(self.token,nonce)['values']['view'],'800,400,2')
        self.assertEqual(self.live._state,self.live_before)
        self.server.cancel_settings_preview_capture(self.token,nonce)
        self.assertNotIn('settings_preview_capture_request',state)

    def test_revision_token_nonce_and_close_reject_stale_reply(self):
        nonce=self.server.request_settings_preview_capture(self.token,'stops')
        for overrides in ({'token':'wrong'},{'request':'wrong'},{'revision':4},{'control':'wrong'},{'revision':True}):
            with self.subTest(overrides=overrides):self.assertFalse(self.post(nonce,**overrides)[1]['current'])
        self.server.set_settings_preview_state(self.token,{**self.state,'revision':4})
        self.assertFalse(self.post(nonce)[1]['current'])
        self.assertEqual(self.server.settings_preview_capture_result(self.token,nonce)['status'],'stale')
        self.server.close_settings_preview_channel(self.token)
        self.assertEqual(self.server.request_settings_preview_capture(self.token,'stops'),'')

    def test_invalid_reply_does_not_consume_pending_capture(self):
        nonce=self.server.request_settings_preview_capture(self.token,'stops')
        for values in ({'view':{}},{'view':'a'*4001},{'view':'x','name':'other'}):
            self.assertEqual(self.post(nonce,values)[0],400)
        self.assertEqual(self.post(nonce)[1]['current'],True)

    def test_timeout_and_source_change_are_rejected(self):
        for action in ('timeout','source'):
            nonce=self.server.request_settings_preview_capture(self.token,'stops')
            if action=='timeout':self.httpd.settings_preview_capture_requests[self.token]['deadline']=0
            else:self.httpd.settings_preview_states[self.token]['html_url']='/different/index.html'
            self.assertFalse(self.post(nonce)[1]['current'])
            self.assertIn(self.server.settings_preview_capture_result(self.token,nonce)['status'],('failed','stale'))

    def test_large_body_rejected(self):
        nonce=self.server.request_settings_preview_capture(self.token,'stops')
        self.assertEqual(self.post(nonce,{'view':'x'*17000})[0],400)

    def test_undeclared_baked_and_nonhtml_cannot_request(self):
        self.assertEqual(self.server.request_settings_preview_capture(self.token,'other'),'')
        for state in ({**self.state,'settings_preview_capture':{}},{**self.state,'media_kind':'video'}):
            self.server.set_settings_preview_state(self.token,state)
            self.assertEqual(self.server.request_settings_preview_capture(self.token,'stops'),'')

class CaptureEditorTests(unittest.TestCase):
    def setUp(self):
        self.changed=[]
        self.owner=MediaDetailsDialog.__new__(MediaDetailsDialog);QDialog.__init__(self.owner)
        self.owner.closeEvent=lambda ev:ev.accept();self.addCleanup(self.owner.close)
        self.owner.media={'kind':'html','crs_scene_manifest':MANIFEST};self.owner.read_only=False
        self.owner.translator=TranslationManager(ROOT/'locales','en-US')
        self.owner.draft_view_check=QCheckBox();self.owner.draft_view_check.setChecked(True)
        self.owner._scene_capture_status=QLabel()
        self.owner.scene_control_editors={}
        self.editor=_HtmlSceneRepeatableEditor(copy.deepcopy(CONTROL),copy.deepcopy(ROWS),translator=self.owner.translator,
            changed_callback=lambda:self.changed.append(1),capture_requested_callback=self.owner._scene_capture_row_requested)
        self.addCleanup(self.editor.close)
        self.owner.scene_control_editors={'stops':('repeatable',self.editor)}
        self.owner._detached_preview_panel=SimpleNamespace(_preview_ready=True,_preview_token='token')
        self.server=SimpleNamespace(request_settings_preview_capture=lambda t,c:'nonce',
            cancel_settings_preview_capture=lambda *args:None,
            settings_preview_capture_result=lambda *args:{'status':'ok','values':{'view':'800,400,2'}})
        self.owner._preview_server=self.server
        self.owner._refresh_scene_capture_buttons()

    def select(self,index=0):
        self.editor.rows[index]['capture_button'].click()
        return self.editor.rows[index]

    def test_one_click_requests_capture_and_does_not_change_preview(self):
        self.assertEqual(self.editor.rows[0]['capture_button'].text(),'Receive View')
        self.assertFalse(self.editor.rows[0]['capture_button'].isCheckable())
        record=self.select(1)
        self.assertIs(self.editor.capture_record(),record);self.assertIsNone(self.editor.preview_focus_index())
        self.assertEqual(self.changed,[])
        self.assertIs(self.owner._scene_capture_pending['target'][2],record)
        self.assertTrue(all(not row['capture_button'].isEnabled() for row in self.editor.rows))
        self.owner._poll_scene_capture()
        self.assertEqual(self.editor.values()[1]['view'],'800,400,2')
        self.assertTrue(all(row['capture_button'].isEnabled() for row in self.editor.rows))

    def test_only_declared_fields_in_selected_row_updated_once(self):
        record=self.select(1);self.owner._poll_scene_capture()
        self.assertEqual(self.editor.values(),[ROWS[0],{**ROWS[1],'view':'800,400,2'}])
        self.assertEqual(self.changed,[1]);self.assertIn('draft',self.owner._scene_capture_status.text())
        self.assertIs(self.editor.capture_record(),record)

    def test_invalid_multi_field_result_is_atomic(self):
        record=self.select()
        with self.assertRaises(ValueError):self.editor.apply_capture_values(record,{'view':'new','name':'overwrite'})
        self.assertEqual(self.editor.values(),ROWS);self.assertEqual(self.changed,[])

    def test_second_row_click_cannot_redirect_pending_result(self):
        self.select();self.select(1)  # Other buttons are disabled during capture.
        self.owner._poll_scene_capture()
        self.assertEqual(self.editor.values(),[{**ROWS[0],'view':'800,400,2'},ROWS[1]])
        self.assertIsNone(self.owner._scene_capture_pending)

    def test_sequential_one_click_captures_preserve_other_stop(self):
        self.select();self.owner._poll_scene_capture()
        self.server.settings_preview_capture_result=lambda *args:{'status':'ok','values':{'view':'300,200,3'}}
        self.select(1);self.owner._poll_scene_capture()
        self.assertEqual(self.editor.values(),[{**ROWS[0],'view':'800,400,2'},{**ROWS[1],'view':'300,200,3'}])
        self.assertEqual(self.changed,[1,1])

    def test_package_owned_row_label_preserves_literal_ampersand(self):
        self.editor.close()
        control=copy.deepcopy(CONTROL);control['preview_capture']['target_label']='Capture & View'
        self.editor=_HtmlSceneRepeatableEditor(control,copy.deepcopy(ROWS),translator=self.owner.translator,changed_callback=lambda:None)
        self.addCleanup(self.editor.close)
        self.assertEqual(self.editor.rows[0]['capture_button'].text(),'Capture && View')
        self.assertEqual(self.editor.rows[0]['capture_button'].accessibleName(),'Capture & View')

    def test_removal_reorder_and_token_change_reject(self):
        self.select();self.owner._request_scene_capture();self.editor._move_item(self.editor.rows[0]['widget'],1)
        self.owner._poll_scene_capture();self.assertIsNone(self.owner._scene_capture_pending)
        self.assertEqual([r['view'] for r in self.editor.values()],[r['view'] for r in reversed(ROWS)])
        self.owner._request_scene_capture();self.owner._detached_preview_panel._preview_token='changed'
        self.owner._poll_scene_capture();self.assertIsNone(self.owner._scene_capture_pending)
        self.owner._request_scene_capture();self.editor._remove_item(self.editor.capture_record()['widget'])
        self.owner._poll_scene_capture();self.assertIsNone(self.owner._scene_capture_pending)

    def test_manual_edit_cancels_reply(self):
        self.select();self.owner._request_scene_capture()
        self.editor.rows[0]['child_editors']['name'][1].setText('Renamed')
        self.owner._poll_scene_capture();self.assertEqual(self.editor.values()[0],{**ROWS[0],'name':'Renamed'})

    def test_capture_readonly_baked_timeout_and_no_implicit_save(self):
        self.owner.draft_view_check.setChecked(False);self.owner._refresh_scene_capture_buttons()
        self.select();self.assertIsNone(getattr(self.owner,'_scene_capture_pending',None))
        self.owner.draft_view_check.setChecked(True);self.owner._refresh_scene_capture_buttons()
        self.select();self.owner._scene_capture_pending['deadline']=0;self.owner._poll_scene_capture()
        self.assertEqual(self.editor.values(),ROWS)
        self.owner.read_only=True;self.owner._refresh_scene_capture_buttons()
        self.assertTrue(self.editor.rows[0]['capture_button'].isHidden());self.assertEqual(self.owner._scene_capture_controls(),{})

    def test_no_enlarge_and_loading_disable_capture_with_useful_status(self):
        panel=self.owner._detached_preview_panel;self.owner._detached_preview_panel=None
        self.owner._refresh_scene_capture_buttons()
        self.assertTrue(all(not row['capture_button'].isEnabled() for row in self.editor.rows))
        self.assertIn('Open Enlarge',self.owner._scene_capture_status.text())
        self.owner._detached_preview_panel=panel;panel._preview_ready=False
        self.owner._refresh_scene_capture_buttons()
        self.assertIn('load',self.owner._scene_capture_status.text())
        panel._preview_ready=True;self.owner._refresh_scene_capture_buttons()
        self.assertTrue(self.editor.rows[0]['capture_button'].isEnabled())
        self.assertNotIn('Wait',self.owner._scene_capture_status.text())

    def test_capability_only_in_enlarged_draft_state(self):
        self.owner._live_preview_state=lambda:{'revision':1}
        self.assertIn('settings_preview_capture',self.owner._capture_preview_state())
        self.owner.draft_view_check.setChecked(False)
        self.assertNotIn('settings_preview_capture',self.owner._capture_preview_state())

    def test_russian_runtime_messages_have_matching_fields(self):
        en=json.loads((ROOT/'locales/en-US.json').read_text())['media'];ru=json.loads((ROOT/'locales/ru-RU.json').read_text())['media']
        import string
        for key in en:
            if key.startswith('capture_'):
                self.assertRegex(ru[key],'[А-Яа-я]')
                self.assertEqual([f for _,f,_,_ in string.Formatter().parse(en[key]) if f],
                                 [f for _,f,_,_ in string.Formatter().parse(ru[key]) if f])

    def test_enlarge_has_no_capture_button_and_close_disables_row_actions(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(cef,'CefCustomHtmlSession',Session):
            manager=Manager(Path(folder));self.owner._preview_cef_manager=manager
            from test_media_preview_pointer_input import Server
            server=Server();server.cancel_settings_preview_capture=lambda *args:None
            self.owner._preview_server=server;self.owner._preview_state_provider=lambda:None
            self.owner.live_preview_panel=None;self.owner._detached_preview_panel=None
            self.owner._live_preview_state=lambda:dict(content_type='announcement',media_kind='html')
            self.owner._refresh_scene_duration=lambda *args:None
            self.owner._enlarge_scene_preview();APP.processEvents()
            panel=self.owner._detached_preview_panel;dialog=self.owner._detached_preview_dialog
            frame(panel.preview);self.owner._poll_scene_capture()
            self.assertTrue(self.editor.rows[0]['capture_button'].isEnabled())
            self.assertFalse(any(button.text() in ('Receive View','Capture View','Capture && View') for button in dialog.findChildren(QPushButton)))
            self.assertIn('settings_preview_capture',panel._state_provider(''))
            dialog.close();APP.processEvents()
            self.assertIsNone(self.owner._detached_preview_panel)
            self.assertFalse(self.editor.rows[0]["capture_button"].isEnabled())
            self.assertIn("Open Enlarge",self.owner._scene_capture_status.text())

class CaptureDialogLifecycleTests(unittest.TestCase):
    def test_full_details_item_switch_retires_capture_and_detached_source(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cef,'CefCustomHtmlSession',Session):
            from test_media_preview_pointer_input import Server
            server=Server();cancelled=[]
            server.request_settings_preview_capture=lambda *args:'nonce'
            server.cancel_settings_preview_capture=lambda *args:cancelled.append(args)
            server.settings_preview_capture_result=lambda *args:{'status':'pending'}
            manager=Manager(Path(folder))
            owner=MediaDetailsDialog({'id':'map1','kind':'html','title':'Map One','crs_scene_manifest':MANIFEST,'crs_scene_values':{'stops':ROWS}},
                kind_name='CRS HTML',managed_path='items/map1/index.html',absolute_path='',file_status='Ready',
                translator=TranslationManager(ROOT/'locales','en-US'),preview_server=server,preview_cef_manager=manager,
                preview_state_provider=lambda media,controls:dict(content_type='announcement',media_kind='html',html_url='/'+media['id']+'.html'))
            try:
                owner.show();owner._enlarge_scene_preview();APP.processEvents()
                old_panel=owner._detached_preview_panel;frame(old_panel.preview)
                old_editor=owner.scene_control_editors['stops'][1]
                owner._poll_scene_capture();old_editor.rows[0]['capture_button'].click()
                self.assertIsNotNone(owner._scene_capture_pending)
                old_token=old_panel._preview_token
                owner.load_media({'id':'map2','kind':'html','title':'Map Two','crs_scene_manifest':MANIFEST},
                    kind_name='CRS HTML',managed_path='items/map2/index.html',absolute_path='',file_status='Ready',can_previous=False,can_next=False)
                APP.processEvents()
                self.assertTrue(cancelled);self.assertIsNone(owner._scene_capture_pending)
                self.assertNotEqual(old_panel._preview_token,old_token)
                self.assertIsNone(owner._scene_capture_target())
                owner.load_media({'id':'image','kind':'image','title':'Image'},kind_name='Image',managed_path='',absolute_path='',file_status='Ready',can_previous=False,can_next=False)
                APP.processEvents();self.assertIsNone(owner._detached_preview_panel)
            finally:
                owner.close();APP.processEvents()

if __name__=='__main__':unittest.main()
