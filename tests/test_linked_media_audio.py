"""Linked-volume editor/default/state policy checks without starting Qt."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from chi_rho_studio.state import OutputState

def methods(path,class_name,names,namespace):
    tree=ast.parse(path.read_text());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==class_name)
    body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names]
    result=ast.ClassDef(name='Extracted',bases=[],keywords=[],body=body,decorator_list=[])
    exec(compile(ast.fix_missing_locations(ast.Module(body=[result],type_ignores=[])),str(path),'exec'),namespace)
    return namespace['Extracted']

class Control:
    def __init__(self): self.val=0;self.blocked=False;self.emissions=0
    def blockSignals(self,blocked): self.blocked=blocked
    def setValue(self,value): self.val=value;self.emissions+=not self.blocked
    def value(self): return self.val
    def setChecked(self,value): self.val=value;self.emissions+=not self.blocked
    def isChecked(self): return bool(self.val)

class LinkedTests(unittest.TestCase):
    def test_one_editor_value_saved_for_both_destinations(self):
        cls=methods(ROOT/'chi_rho_studio/main_window.py','VideoAudioSettingsEditor',{'_bounded','set_values','values'}, {})
        editor=cls()
        editor._refresh_mute_button=lambda:None
        for name in ('mute_button','loop_check','output_volume_slider','output_volume_spin'):setattr(editor,name,Control())
        editor.set_values(muted=True,loop=True,output_volume=35)
        self.assertEqual(editor.values(),{'muted':True,'loop':True,'output_volume':35})
        self.assertTrue(all(getattr(editor,name).emissions==0 for name in ('mute_button','loop_check','output_volume_slider','output_volume_spin')))
        editor.set_values(output_volume=0);self.assertEqual(editor.values()['output_volume'],0)

    def test_library_defaults_have_one_volume_and_preserve_zero(self):
        path=ROOT/'chi_rho_studio/media_library.py';tree=ast.parse(path.read_text())
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('_bounded_volume','_normalize_video_defaults')]
        namespace={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),namespace)
        normalize=namespace['_normalize_video_defaults']
        for supplied,expected in [(0,0),(35,35),(150,100),(-5,0),('bad',100)]:
            self.assertEqual(normalize({'output_volume':supplied}),{'muted':False,'loop':False,'output_volume':expected})

    def test_live_video_and_html_share_the_same_volume_and_mute(self):
        state=OutputState()
        for kind in ('video','html'):
            item={'type':'announcement','media_kind':kind,'video_output_volume':35,'video_muted':True,'html_audio_allowed':True,
                  'video_url':'/v.mp4','html_url':'/h/index.html'}
            state.show(item);snap=state.snapshot()
            self.assertEqual(snap['video_output_volume'],35);self.assertTrue(snap['video_muted'])
            self.assertNotIn('video_presentation_volume',snap);self.assertNotIn('video_volume_linked',snap)

    def test_native_gain_matches_browser_linear_percentage(self):
        cls=methods(ROOT/'chi_rho_studio/native_video.py','NativeVideoOutput',{'_quick_adjusted_linear_volume'}, {})
        for value in (0,35,55,100):self.assertEqual(cls._quick_adjusted_linear_volume(value,value),value/100)

    def test_terminal_shutdown_blocks_warm_and_pending_navigation(self):
        cls=methods(ROOT/'chi_rho_studio/cef_custom_html.py','CefCustomHtmlSession',{'warm','show_url','shutdown'}, {})
        session=cls();session._shutdown_started=True
        session.available=lambda: (_ for _ in ()).throw(AssertionError('Must not warm after shutdown'))
        self.assertFalse(session.warm());self.assertFalse(session.show_url('/user-assets/item/index.html'))
        session.shutdown()

    def test_retired_split_fields_and_ui_are_absent(self):
        for file in ('main_window.py','state.py','media_library.py','native_video.py','cef_custom_html.py'):
            source=(ROOT/'chi_rho_studio'/file).read_text()
            self.assertNotIn('video_presentation_volume',source)
            self.assertNotIn('video_volume_linked',source)
        editor=(ROOT/'chi_rho_studio/main_window.py').read_text().split('class VideoAudioSettingsEditor',1)[1].split('class _HtmlSceneRadioChoiceEditor',1)[0]
        self.assertNotIn('link_check',editor);self.assertNotIn('presentation_volume_spin',editor)

if __name__=='__main__':unittest.main()
