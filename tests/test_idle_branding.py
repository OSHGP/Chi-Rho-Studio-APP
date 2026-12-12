#!/usr/bin/env python3
"""Focused default, compatibility, draft-control and HTTP asset contracts."""
import argparse
import ast
import base64
import copy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import mimetypes
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import urlopen
from urllib.error import HTTPError

parser=argparse.ArgumentParser()
parser.add_argument('--root',type=Path,default=Path.cwd())
args,rest=parser.parse_known_args()
root=args.root.resolve()
spec=importlib.util.spec_from_file_location('idle_branding_contract_module',root/'chi_rho_studio/idle_branding.py')
branding=importlib.util.module_from_spec(spec)
spec.loader.exec_module(branding)
main_path=root/'chi_rho_studio/main_window.py'
main=ast.parse(main_path.read_text(encoding='utf-8'))

def extracted(class_name,names,base=object,extras=None):
    node=next(n for n in main.body if isinstance(n,ast.ClassDef) and n.name==class_name)
    methods=[n for n in node.body if isinstance(n,ast.FunctionDef) and n.name in names]
    if set(n.name for n in methods)!=set(names): raise AssertionError('Expected methods missing')
    namespace=dict(Path=Path,base64=base64,copy=copy,mimetypes=mimetypes,
                   __file__=str(main_path),CRS_IDLE_LAYOUT=branding.CRS_IDLE_LAYOUT,
                   CRS_IDLE_LOGO_URL=branding.CRS_IDLE_LOGO_URL,Base=base,
                   DEFAULT_THEME_ASSIGNMENTS={'idle':'sanctuary'},
                   idle_layout_for=branding.idle_layout_for,idle_text_default=branding.idle_text_default)
    if extras: namespace.update(extras)
    klass=ast.ClassDef(name='Harness',bases=[ast.Name(id='Base',ctx=ast.Load())],keywords=[],body=methods,decorator_list=[])
    tree=ast.fix_missing_locations(ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),klass],type_ignores=[]))
    exec(compile(tree,'<production method extraction>','exec'),namespace)
    return namespace['Harness']

SETTINGS_NAMES={'_restore_idle_defaults','_idle_effective_draft_logo_value','_idle_preview_logo_url',
                '_refresh_idle_logo_controls','_idle_layout_changed','_idle_use_church_logo_changed'}
Settings=extracted('SettingsDialog',SETTINGS_NAMES)
Window=extracted('MainWindow',{'_effective_idle_logo_url'})

class Control:
    def __init__(self,value=''):
        self.value=value; self.enabled=True; self.blocked=False; self.visible=True
    def currentData(self): return self.value
    def isChecked(self): return bool(self.value)
    def setChecked(self,value): self.value=value
    def setEnabled(self,value): self.enabled=value
    def setVisible(self,value): self.visible=value
    def blockSignals(self,value):
        old=self.blocked; self.blocked=value; return old
    def setText(self,value): self.value=value
    def clear(self): self.value=''
    def text(self): return self.value

class DefaultsAndDraftTests(unittest.TestCase):
    def setUp(self):
        w=self.widget=Settings()
        w.translator=SimpleNamespace(tr=lambda key,fallback,**kw:fallback.format(**kw))
        for name,value in dict(idle_layout_combo=branding.CRS_IDLE_LAYOUT,idle_fit_combo='cover',
                               idle_use_church_logo_check=False,idle_title_entry='My church',idle_subtitle_entry='Sunday',
                               idle_show_title_check=True,idle_show_subtitle_check=True,idle_logo_label='',
                               idle_logo_thumbnail='',idle_logo_custom_buttons='').items():
            setattr(w,name,Control(value))
        w._logo_value='/user-assets/my-logo.png'
        w._church_identity_logo_value='/user-assets/church.png'
        w._idle_use_church_logo=False
        w._theme_assignments={'idle':'royal','bible':'royal'}
        w._appearance_current_page='idle'
        w._select_data=lambda control,value:setattr(control,'value',value)
        w._select_appearance_theme_combo=Mock()
        w._appearance_preview_changed=Mock()
        w._set_settings_logo_thumbnail=Mock()
    def test_new_defaults_and_legacy_missing_layout(self):
        self.assertEqual(branding.idle_layout_for({}),branding.CRS_IDLE_LAYOUT)
        self.assertFalse(branding.idle_text_default({}))
        for saved in ({'idle_logo_url':'/user-assets/a.png'},{'idle_title':'Welcome'},{'idle_show_title':False}):
            self.assertEqual(branding.idle_layout_for(saved),'logo_with_text')
        for layout in ('logo_with_text','centered_logo','fullscreen_logo',branding.CRS_IDLE_LAYOUT):
            self.assertEqual(branding.idle_layout_for({'idle_layout':layout}),layout)
        self.assertEqual(branding.idle_layout_for({'idle_layout':'invalid'}),'logo_with_text')
    def test_preset_locks_fit_and_custom_inputs_without_erasing_custom_data(self):
        w=self.widget
        w._refresh_idle_logo_controls()
        self.assertEqual(w.idle_fit_combo.currentData(),'contain')
        for control in (w.idle_fit_combo,w.idle_use_church_logo_check,w.idle_logo_custom_buttons,
                        w.idle_title_entry,w.idle_subtitle_entry,w.idle_show_title_check,w.idle_show_subtitle_check):
            self.assertFalse(control.enabled)
        self.assertEqual(w._logo_value,'/user-assets/my-logo.png')
        self.assertEqual(w.idle_title_entry.text(),'My church')
        self.assertEqual(w.idle_logo_label.text(),'Chi Rho Studio')
    def test_returning_to_custom_layout_reenables_and_reuses_saved_logo(self):
        w=self.widget
        w._refresh_idle_logo_controls()
        w.idle_layout_combo.value='centered_logo'
        w._refresh_idle_logo_controls()
        self.assertTrue(w.idle_logo_custom_buttons.enabled)
        self.assertTrue(w.idle_fit_combo.enabled)
        self.assertTrue(w.idle_title_entry.enabled)
        self.assertEqual(w._idle_effective_draft_logo_value(),'/user-assets/my-logo.png')
    def test_preset_overrides_church_source_without_erasing_it(self):
        w=self.widget
        w.idle_use_church_logo_check.setChecked(True)
        self.assertEqual(w._idle_preview_logo_url(),branding.CRS_IDLE_LOGO_URL)
        self.assertTrue(w._idle_effective_draft_logo_value().endswith('/assets/chi_rho_studio_icon.png'))
        w.idle_layout_combo.value='logo_with_text'
        self.assertEqual(w._idle_effective_draft_logo_value(),'/user-assets/church.png')
        self.assertEqual(w._idle_preview_logo_url(),'/user-assets/church.png')
    def test_selecting_preset_sets_idle_sanctuary_only(self):
        w=self.widget
        w._idle_layout_changed()
        self.assertEqual(w._theme_assignments,{'idle':'sanctuary','bible':'royal'})
        w._select_appearance_theme_combo.assert_called_once_with('sanctuary')
    def test_restore_defaults_clears_title_and_selects_full_preset(self):
        w=self.widget
        w.idle_layout_combo.value='fullscreen_logo'
        w._restore_idle_defaults()
        self.assertEqual(w.idle_title_entry.text(),'')
        self.assertEqual(w.idle_subtitle_entry.text(),'')
        self.assertFalse(w.idle_show_title_check.isChecked())
        self.assertFalse(w.idle_show_subtitle_check.isChecked())
        self.assertEqual(w.idle_layout_combo.currentData(),branding.CRS_IDLE_LAYOUT)
        self.assertEqual(w.idle_fit_combo.currentData(),'contain')
        self.assertEqual(w._theme_assignments['idle'],'sanctuary')
        self.assertEqual(w._logo_value,'')
    def test_live_logo_source_matches_draft_and_existing_modes(self):
        w=Window()
        w.idle_layout=branding.CRS_IDLE_LAYOUT; w.idle_use_church_logo=True
        w.church_identity={'logo_url':'/user-assets/church.png'}
        w.idle_logo_url='/user-assets/mine.png'
        self.assertEqual(w._effective_idle_logo_url(),branding.CRS_IDLE_LOGO_URL)
        w.idle_layout='centered_logo'
        self.assertEqual(w._effective_idle_logo_url(),'/user-assets/church.png')
        w.idle_use_church_logo=False
        self.assertEqual(w._effective_idle_logo_url(),'/user-assets/mine.png')
    def test_saved_main_window_idle_values_are_not_replaced(self):
        window=next(c for c in main.body if isinstance(c,ast.ClassDef) and c.name=='MainWindow')
        method=next(n for n in window.body if isinstance(n,ast.FunctionDef) and n.name=='_set_settings')
        begin=next(i for i,n in enumerate(method.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Attribute) and t.attr=='idle_title' for t in n.targets))
        end=next(i for i,n in enumerate(method.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Attribute) and t.attr=='idle_show_subtitle' for t in n.targets))
        body=method.body[begin:end+1]
        namespace=dict(idle_layout_for=branding.idle_layout_for,idle_text_default=branding.idle_text_default)
        saved={'idle_title':'Welcome','idle_subtitle':'Saved church','idle_layout':'fullscreen_logo',
               'idle_logo_url':'/user-assets/custom.png','idle_use_church_logo':True,
               'idle_image_fit':'cover','idle_show_title':True,'idle_show_subtitle':False}
        instance=SimpleNamespace()
        namespace.update(self=instance,settings=saved)
        exec(compile(ast.Module(body=body,type_ignores=[]),'<production settings application>','exec'),namespace)
        self.assertEqual(vars(instance),saved)
        fresh=SimpleNamespace()
        namespace.update(self=fresh,settings={})
        exec(compile(ast.Module(body=body,type_ignores=[]),'<fresh settings application>','exec'),namespace)
        self.assertEqual(fresh.idle_layout,branding.CRS_IDLE_LAYOUT)
        self.assertEqual(fresh.idle_title,'')
        self.assertFalse(fresh.idle_show_title)
        self.assertFalse(fresh.idle_show_subtitle)

    def test_default_theme_and_output_state_agree(self):
        scenes=ast.parse((root/'chi_rho_studio/scene_styles.py').read_text())
        assignment=next(n for n in scenes.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='DEFAULT_THEME_ASSIGNMENTS' for t in n.targets))
        self.assertEqual(ast.literal_eval(assignment.value)['idle'],'sanctuary')
        state=ast.parse((root/'chi_rho_studio/state.py').read_text())
        initializer=next(n for c in state.body if isinstance(c,ast.ClassDef) and c.name=='OutputState' for n in c.body if isinstance(n,ast.FunctionDef) and n.name=='__init__')
        dictionary=next(n for n in ast.walk(initializer) if isinstance(n,ast.Dict) and any(isinstance(k,ast.Constant) and k.value=='idle_title' for k in n.keys))
        values={k.value:v for k,v in zip(dictionary.keys,dictionary.values) if isinstance(k,ast.Constant)}
        self.assertEqual(ast.literal_eval(values['idle_title']),'')
        self.assertFalse(ast.literal_eval(values['idle_show_title']))
        self.assertFalse(ast.literal_eval(values['idle_show_subtitle']))
        self.assertEqual(values['idle_layout'].id,'CRS_IDLE_LAYOUT')
        self.assertEqual(values['idle_logo_url'].id,'CRS_IDLE_LOGO_URL')

class AssetRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree=ast.parse((root/'chi_rho_studio/server.py').read_text())
        klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SceneRequestHandler')
        methods=[n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name in {'do_GET','do_HEAD','_serve_file'}]
        namespace=dict(BaseHTTPRequestHandler=BaseHTTPRequestHandler,Path=Path,HTTPStatus=HTTPStatus,
                       mimetypes=mimetypes,re=re,urlparse=urlparse,unquote=unquote,parse_qs=parse_qs)
        node=ast.ClassDef(name='Handler',bases=[ast.Name(id='BaseHTTPRequestHandler',ctx=ast.Load())],keywords=[],body=methods,decorator_list=[])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'<production HTTP methods>','exec'),namespace)
        handler=namespace['Handler']; handler.log_message=lambda *args:None
        cls.directory=TemporaryDirectory()
        repo=Path(cls.directory.name)
        (repo/'assets').mkdir()
        (repo/'assets/chi_rho_studio_icon.png').write_bytes(b'\x89PNG\r\n\x1a\nfixture-icon')
        (repo/'assets/private.txt').write_text('must not be served')
        renderer=repo/'templates/standard_renderer';renderer.mkdir(parents=True)
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),handler)
        cls.server.root=renderer
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.directory.cleanup()
    def test_builtin_logo_served_as_png_with_cache_query(self):
        with urlopen(self.base+branding.CRS_IDLE_LOGO_URL+'?r=42',timeout=3) as response:
            self.assertEqual(response.headers.get_content_type(),'image/png')
            self.assertEqual(response.read(),b'\x89PNG\r\n\x1a\nfixture-icon')
    def test_route_does_not_expose_other_assets_or_traversal(self):
        for path in ('/app-assets/private.txt','/app-assets/%2e%2e/assets/private.txt'):
            with self.assertRaises(HTTPError) as raised: urlopen(self.base+path,timeout=3)
            try:
                self.assertIn(raised.exception.code,(400,403,404))
            finally:
                raised.exception.close()

if __name__=='__main__': unittest.main(argv=[sys.argv[0],*rest])
