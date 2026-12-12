"""Run the real Settings entry method with dialog/UI boundary stand-ins."""
import ast
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
from chi_rho_studio.package_messages import package_error_text

ROOT=Path(__file__).resolve().parents[1]
tree=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_update_scene_packages')


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        self.outcome='updated'
        owner=self
        class Dialog:
            def __init__(self,*args):
                owner.calls.append('dialog')
                self.updated_ids=['copy.one'] if owner.outcome=='updated' else []
                self.session=types.SimpleNamespace(package_type='background')
                if owner.outcome=='image':
                    self.updated_ids=['image.one']
                    self.session=types.SimpleNamespace(updated_items={'image.one':dict(id='image.one',package_type='card_image',name='Card')})
                self.result_report=({'updated':['Morning'],'failed':[]} if self.updated_ids else None)
                self.review_error=''
            def exec(self):owner.calls.append('exec')
            def dispose(self):owner.calls.append('dispose')
            def deleteLater(self):owner.calls.append('delete')
        module=types.ModuleType('chi_rho_studio.component_package_update_dialog')
        module.ComponentPackageUpdateDialog=Dialog
        self.patch=patch.dict(sys.modules,{module.__name__:module});self.patch.start();self.addCleanup(self.patch.stop)
        self.picker=types.SimpleNamespace(getOpenFileName=lambda *a: ('',''))
        self.ns={'Path':Path,'QFileDialog':self.picker,'package_error_text':package_error_text,
                 '__name__':'chi_rho_studio.main_window','__package__':'chi_rho_studio'}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method],type_ignores=[])),str(ROOT/'chi_rho_studio/main_window.py'),'exec'),self.ns)
        self.settings=types.SimpleNamespace(guest_mode=False,
            template_manager=types.SimpleNamespace(guest_root=None,_get=lambda kind,ident:dict(id=ident,package_type=kind,name='Morning')),
            translator=types.SimpleNamespace(tr=lambda key,default,**kw:default.format(**kw)),
            workspace=types.SimpleNamespace(paths=types.SimpleNamespace(imports=Path('/tmp/imports'))),
            _dialog_initial_path=lambda *a:'/tmp/imports',_remember_dialog_selection=lambda *a:self.calls.append('remember'),
            _checked_settings_scene_package_keys=lambda:{('background','copy.two')},
            scene_package_status=types.SimpleNamespace(set_result=lambda *a,**kw:self.calls.append(('report',kw))),
            parent_window=types.SimpleNamespace(_schedule_scene_visual_thumbnail=lambda c,**kw:self.calls.append(('thumbnail',c['id'],kw))),
            refresh_scene_components=lambda:self.calls.append('refresh'),
            _refresh_settings_scene_packages=lambda **kw:self.calls.append(('checked',kw)),
            _scene_library_changed=False)

    def run_entry(self,*args,**kwargs):return self.ns['_update_scene_packages'](self.settings,*args,**kwargs)

    def test_guest_and_guest_overlay_refuse_before_picker_or_dialog(self):
        for guest,root in [(True,None),(False,Path('/tmp/guest'))]:
            self.settings.guest_mode=guest;self.settings.template_manager.guest_root=root
            self.assertEqual(self.run_entry(),[]);self.assertEqual(self.calls,[])

    def test_cancelled_picker_does_not_open_review_or_mutate_library(self):
        self.assertEqual(self.run_entry(),[]);self.assertEqual(self.calls,[])
        self.assertFalse(self.settings._scene_library_changed)

    def test_refresh_keeps_checked_ids_forces_only_updated_thumbnail_and_reports_update(self):
        result=self.run_entry('/tmp/rain.zip')
        self.assertEqual([c['id'] for c in result],['copy.one'])
        self.assertTrue(self.settings._scene_library_changed)
        self.assertIn(('thumbnail','copy.one',{'force':True}),self.calls)
        self.assertIn(('checked',{'checked_keys':{('background','copy.two')}}),self.calls)
        report=next(c[1] for c in self.calls if isinstance(c,tuple) and c[0]=='report')
        self.assertEqual(report['completed_label'],'Updated')
        self.assertEqual(self.calls[-2:],['dispose','delete'])

    def test_image_update_resolves_image_record_instead_of_component(self):
        self.outcome='image'
        result=self.run_entry('/tmp/images.zip')
        self.assertEqual(result[0]['package_type'],'card_image')
        self.assertTrue(self.settings._scene_library_changed)

    def test_cancelled_review_preserves_previous_report_and_library(self):
        self.outcome='cancel'
        self.assertEqual(self.run_entry('/tmp/rain.zip'),[])
        self.assertFalse(self.settings._scene_library_changed)
        self.assertFalse(any(isinstance(c,tuple) and c[0]=='report' for c in self.calls))
        self.assertEqual(self.calls[-2:],['dispose','delete'])


if __name__=='__main__':unittest.main()
