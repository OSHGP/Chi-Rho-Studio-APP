"""Real Qt Controls, scoped live routing and stale response protection."""
import copy,json,os,time,unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import QObject,Signal,Qt
from PySide6.QtWidgets import QApplication,QWidget,QPushButton
from PySide6.QtGui import QShortcut,QImage
from PySide6.QtTest import QTest
from chi_rho_studio.html_operator_controls import HtmlOperatorController,HtmlOperatorWindow,normalize_operator_menu
from chi_rho_studio.operator_controls import OperatorControlsPanel
from chi_rho_studio.cef_custom_html import CefCustomHtmlSession
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.settings_dialog_size import settings_dialog_dimensions

APP=QApplication.instance() or QApplication([])
ROOT=Path(__file__).resolve().parents[1]
MENU={'version':1,'title':'The Exodus Journey','revision':'menu-1','items':[{'id':'overview','label':'Overview'},{'id':'sinai','label':'Mount & Sinai'},{'id':'empty','label':'Uncaptured','enabled':False}],'current':'overview'}
class Session(QObject):
    operatorStateReady=Signal(dict)
    frameReady=Signal(object)
    firstFrameReady=Signal()
    logMessage=Signal(str)
    def __init__(self):
        super().__init__();self._operator_bridge_version=1;self._generation=1;self._current_url='file:///map/index.html';self.commands=[]
        self._suppress_frames=False;self._reveal_after_load=False;self._first_frame_seen=True
    def send_command(self,command):self.commands.append(command)

class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.session=Session();self.snapshot={'content_revision':3,'html_url':'/assets/map/index.html'}
        self.manager=SimpleNamespace(session=self.session,state=SimpleNamespace(snapshot=lambda:copy.deepcopy(self.snapshot)),_live_source=self.snapshot['html_url'],_live_content_revision=3,_custom_visible=True,_html_source=lambda s:s.get('html_url',''))
        self.c=HtmlOperatorController(self.manager);self.c.timer.stop();self.addCleanup(self.c.shutdown)
        self.c.tick()
    def reply(self,menu=MENU,document=4,ok=True):
        request=self.c._pending['request']
        self.session.operatorStateReady.emit({'request':request,'document':document,'value':{'ok':ok,'state':copy.deepcopy(menu)}})
    def ready(self):self.reply();return self.c.identity,self.c.document
    def test_one_action_to_canonical_session_does_not_change_output_state(self):
        context=self.ready();before=copy.deepcopy(self.snapshot)
        self.assertTrue(self.c.activate('sinai','menu-1',context));self.assertTrue(self.c.busy)
        packet=json.loads(self.session.commands[-1].partition(' ')[2])
        self.assertEqual(packet['source'],'file:///map/index.html');self.assertEqual(packet['document'],4)
        self.assertEqual(packet['action'],'sinai');self.assertEqual(self.snapshot,before)
        menu={**MENU,'current':'sinai'};self.reply(menu)
        self.assertEqual(self.c.menu['current'],'sinai');self.assertFalse(self.c.busy)
        self.assertEqual(len([s for s in self.session.commands if s.startswith('operator-action ')]),1)
    def test_source_url_is_encoded_for_paths_with_spaces_and_unicode(self):
        self.session._current_url='file:///tmp/Map name/гора.html';self.c.tick()
        packet=json.loads(self.session.commands[-1].partition(' ')[2])
        self.assertIn('Map%20name',packet['source']);self.assertIn('%D0',packet['source'])

    def test_unsupported_helper_and_nonlive_content_clear_action_menu(self):
        self.ready()
        for field,value in (('_operator_bridge_version',0),('_current_url','')):
            old=getattr(self.session,field);setattr(self.session,field,value);self.c.tick();self.assertIsNone(self.c.menu);setattr(self.session,field,old)
        self.manager._custom_visible=False;self.c.tick();self.assertIsNone(self.c.menu)
    def test_scene_switch_retake_and_session_restart_invalidate_commands(self):
        for change in ('source','revision','generation'):
            with self.subTest(change=change):
                self.c._next_poll=0;self.c.tick();context=self.ready();self.c.activate('sinai','menu-1',context)
                pending=copy.deepcopy(self.c._pending)
                if change=='source':self.snapshot['html_url']='/other.html'
                elif change=='revision':self.snapshot['content_revision']+=1
                else:self.session._generation+=1
                self.session.operatorStateReady.emit({'request':pending['request'],'document':4,'value':{'ok':True,'state':MENU}})
                self.assertIsNone(self.c.menu);self.assertFalse(self.c.busy)
                self.assertFalse(self.c.activate('sinai','menu-1',context))
                self.snapshot={'content_revision':3,'html_url':'/assets/map/index.html'};self.session._generation=1;self.c._next_poll=0;self.c.tick()
    def test_reload_same_url_invalidates_old_window_callbacks(self):
        old=self.ready();self.c._next_poll=0;self.c.tick();self.reply(document=5)
        self.assertFalse(self.c.activate('sinai','menu-1',old))
        self.assertTrue(self.c.activate('sinai','menu-1',(self.c.identity,self.c.document)))
    def test_bad_ids_revision_disabled_and_double_click_are_rejected(self):
        context=self.ready()
        for action,revision in [('missing','menu-1'),('empty','menu-1'),('sinai','old')]:self.assertFalse(self.c.activate(action,revision,context))
        self.assertTrue(self.c.activate('sinai','menu-1',context));self.assertFalse(self.c.activate('sinai','menu-1',context))
    def test_wrong_request_and_document_do_not_confirm(self):
        context=self.ready();self.c.activate('sinai','menu-1',context)
        self.session.operatorStateReady.emit({'request':0,'document':4,'value':{'ok':True,'state':MENU}})
        self.assertTrue(self.c.busy)
        self.reply(document=5);self.assertIsNone(self.c.menu);self.assertEqual(self.c.status,'failed')
    def test_timeout_and_bad_packet_clear_controls_without_replay(self):
        self.ready();self.c._next_poll=0;self.c.tick();self.c._pending['deadline']=0
        count=len(self.session.commands);self.c.tick();self.assertIsNone(self.c.menu);self.assertEqual(len(self.session.commands),count)
        self.c._next_poll=0;self.c.tick();self.reply(ok=False);self.assertIsNone(self.c.menu)
    def test_literal_ui_buttons_ack_selection_and_no_package_hotkeys(self):
        self.ready();t=TranslationManager(ROOT/'locales','en-US');window=HtmlOperatorWindow(self.c,t);self.addCleanup(window.close)
        window.show();APP.processEvents()
        self.assertEqual(window.heading.text(),'The Exodus Journey')
        self.assertEqual(window.buttons['sinai'].text(),'Mount && Sinai')
        self.assertFalse(window.buttons['empty'].isEnabled());self.assertEqual(window.findChildren(QShortcut),[])
        before=len(self.session.commands)
        for key in (Qt.Key.Key_1,Qt.Key.Key_2,Qt.Key.Key_F1):QTest.keyClick(window,key)
        self.assertEqual(len(self.session.commands),before)
        window.buttons['sinai'].click();self.assertTrue(self.c.busy)
        self.assertFalse(window.buttons['sinai'].isEnabled());self.assertTrue(window.buttons['overview'].isChecked())
        self.reply({**MENU,'current':'sinai'});self.assertTrue(window.buttons['sinai'].isChecked())
        window.close();self.assertIsNotNone(self.c.menu)

    def test_controls_minimum_height_matches_settings_and_width_has_a_floor(self):
        self.ready()
        window=HtmlOperatorWindow(self.c,TranslationManager(ROOT/'locales','en-US'))
        self.addCleanup(window.close)
        expected=settings_dialog_dimensions(window)[1]
        self.assertEqual(window.minimumHeight(),expected)
        self.assertEqual(window.height(),expected)
        self.assertEqual(window.minimumWidth(),210)
        window.resize(180,100)
        self.assertEqual(window.height(),expected)
        self.assertEqual(window.width(),210)
        window.resize(280,expected)
        self.assertEqual(window.width(),280)
    def test_menu_revision_and_labels_refresh_in_place(self):
        self.ready();window=HtmlOperatorWindow(self.c,TranslationManager(ROOT/'locales','ru-RU'));self.addCleanup(window.close)
        window.show();APP.processEvents()
        original=window.buttons['overview'];self.c._next_poll=0;self.c.tick();self.reply()
        self.assertIs(original,window.buttons['overview'])
        self.c._next_poll=0;self.c.tick();self.reply({**MENU,'revision':'menu-2','title':'New Journey'})
        self.assertEqual(window.heading.text(),'New Journey');self.assertIsNot(original,window.buttons['overview'])
    def test_hidden_window_detaches_and_reopens_with_current_scene_state(self):
        self.ready();window=HtmlOperatorWindow(self.c,TranslationManager(ROOT/'locales','en-US'));self.addCleanup(window.close)
        window.show();APP.processEvents();window.close()
        self.assertFalse(window._subscribed)
        self.c._next_poll=0;self.c.tick();self.reply({**MENU,'current':'sinai'})
        self.assertFalse(window.buttons['sinai'].isChecked())
        window.show();APP.processEvents();self.assertTrue(window.buttons['sinai'].isChecked())
        self.assertFalse(any(s.startswith('operator-action ') for s in self.session.commands))

    def test_long_package_labels_fit_window_and_keep_literal_accessible_text(self):
        self.reply({**MENU,'items':[{'id':'overview','label':'<b>'+('Long stop name '*10)+'</b>'}],'current':'overview'})
        window=HtmlOperatorWindow(self.c,TranslationManager(ROOT/'locales','en-US'));self.addCleanup(window.close)
        window.resize(350,400);window.show();APP.processEvents()
        button=window.buttons['overview']
        self.assertLessEqual(button.width(),350)
        self.assertIn('<b>',button.accessibleName())
        self.assertNotIn('<b>',button.toolTip())

    def test_navigation_layout_places_controls_after_next_and_preserves_clicks(self):
        panel=OperatorControlsPanel(TranslationManager(ROOT/'locales','en-US'));self.addCleanup(panel.close)
        self.assertIs(panel._side_navigation.itemAt(2).widget(),panel.package_controls_button)
        self.assertTrue(panel.package_controls_button.isEnabled())
        self.assertTrue(panel.package_controls_icon_button.isEnabled())
        calls=[];panel.next_button.clicked.connect(lambda:calls.append('next'))
        panel.package_controls_button.clicked.connect(lambda:calls.append('controls'))
        panel.package_controls_icon_button.click();panel.next_button.click()
        self.assertEqual(calls,['controls','next'])
        panel.setCollapsed(True);self.assertTrue(panel.package_controls_icon_button.isEnabled())

    def test_controls_opens_empty_and_follows_live_content_without_reopening(self):
        self.manager._custom_visible=False;self.c.tick()
        owner=QWidget();self.addCleanup(owner.close)
        owner.i18n=TranslationManager(ROOT/'locales','en-US')
        owner._html_operator_controller=self.c;owner._html_operator_window=None
        owner._rebuild_html_operator_shortcuts=lambda:None
        panel=OperatorControlsPanel(owner.i18n,owner)
        panel.package_controls_button.clicked.connect(
            lambda checked=False:MainWindow._open_html_operator_controls(owner,checked))
        commands=list(self.session.commands);before=copy.deepcopy(self.snapshot)
        panel.package_controls_button.click();APP.processEvents()
        window=owner._html_operator_window;self.assertIsNotNone(window)
        self.addCleanup(window.close)
        self.assertTrue(window.isVisible());self.assertEqual(window.buttons,{})
        self.assertEqual(window.feedback.text(),'No operator controls for the active content.')
        self.assertEqual(self.session.commands,commands)
        self.manager._custom_visible=True;self.c._next_poll=0;self.c.tick();self.ready()
        self.assertEqual(window.heading.text(),'The Exodus Journey')
        self.assertIn('sinai',window.buttons)
        self.manager._custom_visible=False;self.c.tick()
        self.assertEqual(window.buttons,{})
        self.assertTrue(panel.package_controls_button.isEnabled())
        self.assertTrue(panel.package_controls_icon_button.isEnabled())
        window.close();panel.setCollapsed(True);panel.package_controls_icon_button.click()
        APP.processEvents()
        self.assertIs(owner._html_operator_window,window);self.assertTrue(window.isVisible())
        self.assertEqual(window.feedback.text(),'No operator controls for the active content.')
        self.assertEqual(self.snapshot,before)
        self.assertFalse(any(s.startswith('operator-action ') for s in self.session.commands))
    def test_private_stdout_bridge_parser(self):
        session=CefCustomHtmlSession.__new__(CefCustomHtmlSession);QObject.__init__(session);reports=[]
        session.operatorStateReady.connect(reports.append)
        self.assertTrue(session._handle_private_stdout_line('[CEF OSR] OPERATOR_BRIDGE 1'))
        self.assertEqual(session._operator_bridge_version,1)
        session._handle_private_stdout_line('[CEF OSR] OPERATOR_STATE {"request":1}')
        session._handle_private_stdout_line('[CEF OSR] OPERATOR_STATE invalid')
        session._handle_private_stdout_line('[CEF OSR] OPERATOR_STATE '+('x'*33000))
        self.assertEqual(reports,[{'request':1}])

    def start_html_navigation(self, source='/assets/next/index.html', revision=4):
        self.snapshot.update(html_url=source, content_revision=revision)
        self.manager._live_source=source
        self.manager._live_content_revision=revision
        self.session._current_url='file:///next/index.html'
        self.session._suppress_frames=True
        self.session._reveal_after_load=True
        self.session._first_frame_seen=False

    def test_html_to_html_waits_for_incoming_frame_without_timeout_delay(self):
        self.ready()
        count=len(self.session.commands)
        self.start_html_navigation()
        # The manager deliberately keeps the outgoing raster visible.
        self.assertTrue(self.manager._custom_visible)
        with patch('chi_rho_studio.html_operator_controls.time.monotonic',return_value=1000.0) as clock:
            self.c.tick()
            self.assertEqual(len(self.session.commands),count)
            self.assertIsNone(self.c._pending)
            self.assertIsNone(self.c.menu)
            self.session._suppress_frames=False
            self.session._reveal_after_load=False
            clock.return_value=1000.1
            self.c.tick()
            self.assertEqual(len(self.session.commands),count)
            self.session._first_frame_seen=True
            clock.return_value=1000.2
            self.c.tick()
            self.assertEqual(len(self.session.commands),count+1)
            self.reply({**MENU,'title':'Incoming map'},document=8)
            self.assertEqual(self.c.status,'ready')
            self.assertEqual(self.c.menu['title'],'Incoming map')

    def test_navigation_gates_cancel_pending_reads_and_actions_without_replay(self):
        for action in (False,True):
            with self.subTest(action=action):
                self.c._next_poll=0;self.c.tick()
                if self.c._pending:self.reply()
                if action:
                    self.c.activate('sinai','menu-1',(self.c.identity,self.c.document))
                else:
                    self.c._next_poll=0;self.c.tick()
                pending=copy.deepcopy(self.c._pending)
                commands=len(self.session.commands)
                self.start_html_navigation(revision=self.snapshot['content_revision']+1)
                self.c.tick()
                self.assertIsNone(self.c._pending)
                self.assertFalse(self.c.busy)
                self.session.operatorStateReady.emit({'request':pending['request'],'document':4,'value':{'ok':True,'state':MENU}})
                self.assertIsNone(self.c.menu)
                self.assertEqual(len(self.session.commands),commands)
                self.session._suppress_frames=False;self.session._reveal_after_load=False;self.session._first_frame_seen=True
                self.c.tick();self.reply(document=8)
                self.assertTrue(self.session.commands[-1].startswith('operator-state '))

    def test_each_navigation_readiness_gate_rejects_held_old_buttons(self):
        for field,value in (('_suppress_frames',True),('_reveal_after_load',True),('_first_frame_seen',False)):
            with self.subTest(field=field):
                self.c._next_poll=0;self.c.tick()
                context=self.ready()
                previous=getattr(self.session,field)
                setattr(self.session,field,value)
                count=len(self.session.commands)
                self.assertFalse(self.c.activate('sinai','menu-1',context))
                self.c.tick()
                self.assertIsNone(self.c.menu)
                self.assertEqual(len(self.session.commands),count)
                setattr(self.session,field,previous)
                self.c.tick()

    def test_same_url_reload_waits_for_new_frame_and_document(self):
        context=self.ready()
        self.session._first_frame_seen=False
        self.session._suppress_frames=True
        self.c.tick()
        self.assertIsNone(self.c._pending)
        self.assertFalse(self.c.activate('sinai','menu-1',context))
        self.session._suppress_frames=False;self.session._first_frame_seen=True
        self.c.tick();self.reply(document=5)
        self.assertFalse(self.c.activate('sinai','menu-1',context))
        self.assertTrue(self.c.activate('sinai','menu-1',(self.c.identity,self.c.document)))

    def test_open_window_clears_old_buttons_until_ready_then_updates_in_place(self):
        self.ready()
        window=HtmlOperatorWindow(self.c,TranslationManager(ROOT/'locales','en-US'))
        self.addCleanup(window.close)
        window.show();APP.processEvents()
        old_button=window.buttons['sinai']
        self.start_html_navigation();self.c.tick()
        self.assertEqual(window.buttons,{})
        self.assertTrue(window.isVisible())
        self.session._suppress_frames=False;self.session._reveal_after_load=False;self.session._first_frame_seen=True
        self.c.tick();self.reply({**MENU,'title':'Incoming journey'},document=8)
        self.assertEqual(window.heading.text(),'Incoming journey')
        self.assertIsNot(window.buttons['sinai'],old_button)

    def test_nonhtml_entry_still_requests_immediately_after_ready_frame(self):
        self.ready()
        self.manager._custom_visible=False;self.c.tick()
        count=len(self.session.commands)
        self.start_html_navigation();self.c.tick()
        self.assertEqual(len(self.session.commands),count)
        self.session._suppress_frames=False;self.session._reveal_after_load=False;self.session._first_frame_seen=True
        self.manager._custom_visible=True
        self.c.tick();self.reply(document=8)
        self.assertEqual(len(self.session.commands),count+1)
        self.assertEqual(self.c.status,'ready')

    def test_real_session_navigation_flags_block_poll_until_fresh_osr_frame(self):
        from PySide6.QtCore import QProcess
        self.ready()
        self.session._shutdown_started=False
        self.session.session_name='test-canonical-html'
        self.session.package_only=False
        self.session._closing_generation=0
        self.session._parked=False
        self.session.process=SimpleNamespace(state=lambda:QProcess.ProcessState.Running)
        self.session.resolve_url=lambda value:value
        self.session.available=lambda:True
        source='/assets/next/index.html'
        self.snapshot.update(html_url=source,content_revision=4)
        self.manager._live_source=source;self.manager._live_content_revision=4
        self.assertTrue(CefCustomHtmlSession.show_url(self.session,'file:///next/index.html'))
        count=len(self.session.commands)
        self.c.tick()
        self.assertEqual(len(self.session.commands),count)
        image=QImage(8,8,QImage.Format.Format_ARGB32);image.fill(Qt.GlobalColor.black)
        self.session._reader=SimpleNamespace(read_new=lambda:image,sequence=2)
        CefCustomHtmlSession._poll_frame(self.session)
        self.assertFalse(self.session._first_frame_seen)
        # LOAD_END releases suppression; only the next usable OSR frame sets
        # first_frame_seen. Exercise the actual production frame handler.
        self.session._suppress_frames=False;self.session._reveal_after_load=False
        self.c.tick();self.assertEqual(len(self.session.commands),count)
        CefCustomHtmlSession._poll_frame(self.session)
        self.assertTrue(self.session._first_frame_seen)
        self.c.tick();self.reply(document=8)
        self.assertEqual(self.c.status,'ready')

class MenuValidationTests(unittest.TestCase):
    def test_valid_and_invalid_bounds(self):
        self.assertTrue(normalize_operator_menu(MENU)['items'][0]['enabled'])
        cases=[{**MENU,'version':True},{**MENU,'revision':''},{**MENU,'title':'x'*161},{**MENU,'items':[]},{**MENU,'current':'missing'},
            {**MENU,'items':[{'id':'x','label':'x','enabled':1}]},{**MENU,'items':[{'id':'x','label':'x'}]*2},
            {**MENU,'items':[{'id':'../x','label':'x'}]},{**MENU,'items':[{'id':'x','label':'x','shortcut':'F1'}]}]
        for value in cases:
            with self.subTest(value=repr(value)[:90]),self.assertRaises(ValueError):normalize_operator_menu(value)
        huge={**MENU,'items':[{'id':f'x{i}','label':'Ж'*160} for i in range(128)]}
        with self.assertRaises(ValueError):normalize_operator_menu(huge)
    def test_runtime_russian_catalog(self):
        en=json.loads((ROOT/'locales/en-US.json').read_text());ru=json.loads((ROOT/'locales/ru-RU.json').read_text())
        for key in en['controls']:
            if key.startswith('package_'):self.assertRegex(ru['controls'][key],'[А-Яа-я]')

if __name__=='__main__':unittest.main()
