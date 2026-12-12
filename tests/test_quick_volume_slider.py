"""Exercise production live audio controls without opening Qt/CEF."""
import ast,copy,sys
from pathlib import Path
from types import SimpleNamespace
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from chi_rho_studio.state import OutputState
class Control:
    def __init__(self):self.value=None;self.blocked=False;self.changes=0
    def blockSignals(self,b):self.blocked=b
    def setValue(self,v):self.value=v;self.changes+=not self.blocked
    def setChecked(self,v):self.value=v
    def setText(self,v):self.text=v
    def setIcon(self,v):self.icon=v
    def setToolTip(self,v):pass
    def setAccessibleName(self,v):pass
    def setSingleStep(self,v):self.step=v
    def setPageStep(self,v):self.page=v
    def setEnabled(self,v):self.enabled=v
class Tests(unittest.TestCase):
    def setUp(self):
        tree=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MainWindow')
        names={'_effective_presentation_volume','_set_quick_presentation_volume','_toggle_quick_presentation_mute','_refresh_quick_volume_controls'}
        extracted=ast.ClassDef(name='Window',bases=[],keywords=[],decorator_list=[],body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names])
        ns={'_operator_icon':lambda k:k};exec(compile(ast.fix_missing_locations(ast.Module(body=[extracted],type_ignores=[])),'production','exec'),ns)
        w=self.w=ns['Window']();w.state=OutputState();w.presentation_quick_volume_step=10
        w.i18n=SimpleNamespace(tr=lambda key,fallback,**kw:fallback.format(**kw))
        for name in ('quick_volume_label','quick_volume_slider','quick_volume_percent_label','quick_volume_mute_button'):setattr(w,name,Control())
        w._apply_quick_presentation_audio=w._refresh_quick_volume_controls
        self.take()
    def take(self,kind='video',volume=100,muted=False,allowed=True):
        item=dict(type='announcement',media_kind=kind,video_url='/video.mp4' if kind=='video' else '',html_url='/html/index.html' if kind=='html' else '',html_audio_allowed=allowed,video_output_volume=volume,video_muted=muted)
        self.w.state.show(item);self.w._refresh_quick_volume_controls();return item
    def test_saved_muted_take_shows_muted_and_unmutes_live(self):
        for kind in ('video','html'):
            item=self.take(kind,35,True);saved=copy.deepcopy(item)
            self.assertTrue(self.w.quick_volume_mute_button.value)
            self.assertEqual(self.w.quick_volume_mute_button.icon,'muted')
            self.w._toggle_quick_presentation_mute(False)
            self.assertFalse(self.w.state.snapshot()['video_muted'])
            self.assertEqual(self.w.quick_volume_mute_button.icon,'volume')
            self.assertEqual(item,saved)
    def test_live_level_does_not_edit_saved_item(self):
        item=self.take(volume=45);self.w._set_quick_presentation_volume(70)
        self.assertEqual(item['video_output_volume'],45)
        self.assertEqual(self.w.quick_volume_percent_label.text,'70%')
    def test_next_take_loads_saved_state(self):
        self.w._set_quick_presentation_volume(20);self.w._toggle_quick_presentation_mute(True)
        self.take('html',65,False)
        self.assertEqual(self.w.quick_volume_slider.value,65);self.assertFalse(self.w.quick_volume_mute_button.value)
    def test_return_take_restores_saved_muted_state(self):
        item=self.take('html',35,True);self.w._toggle_quick_presentation_mute(False);self.w._set_quick_presentation_volume(80)
        self.w.state.show(item);self.w._refresh_quick_volume_controls()
        self.assertTrue(self.w.quick_volume_mute_button.value);self.assertEqual(self.w.quick_volume_slider.value,35)
    def test_live_edits_preserve_transport_and_content_revision(self):
        before=self.w.state.snapshot();self.w._set_quick_presentation_volume(60);self.w._toggle_quick_presentation_mute(True)
        after=self.w.state.snapshot()
        for key in ('content_revision','announcement_playback_revision','announcement_playback_state','announcement_playback_position'):self.assertEqual(before[key],after[key])
        self.assertGreater(after['revision'],before['revision'])
        revision=after['revision'];self.w._set_quick_presentation_volume(60)
        self.assertEqual(self.w.state.snapshot()['revision'],revision)
    def test_refresh_does_not_write_or_emit(self):
        before=self.w.state.snapshot()['revision'];self.w._refresh_quick_volume_controls()
        self.assertEqual(self.w.state.snapshot()['revision'],before);self.assertEqual(self.w.quick_volume_slider.changes,0)
    def test_end_stops_and_mute_independent_of_volume(self):
        self.w._set_quick_presentation_volume(130);self.assertEqual(self.w.quick_volume_slider.value,100)
        self.w._set_quick_presentation_volume(90);self.assertEqual(self.w.quick_volume_slider.value,90)
        self.w._toggle_quick_presentation_mute(True);self.w._set_quick_presentation_volume(35)
        self.assertTrue(self.w.state.snapshot()['video_muted']);self.assertEqual(self.w.quick_volume_slider.value,35)
    def test_local_video_and_cef_follow_same_live_policy(self):
        def extract(file,classname,names):
            tree=ast.parse((ROOT/'chi_rho_studio'/file).read_text())
            source=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==classname)
            cls=ast.ClassDef(name='Policy',bases=[],keywords=[],decorator_list=[],body=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name in names])
            ns={};exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),'policy','exec'),ns);return ns['Policy']
        cef=extract('cef_custom_html.py','CefCustomHtmlManager',{'_presentation_audio_policy'})
        native=extract('native_video.py','NativeVideoOutput',{'_apply_presentation_audio','_bounded_percent','_quick_adjusted_linear_volume'})()
        native.state=self.w.state;levels=[];native._pcm_output=SimpleNamespace(set_gain=levels.append)
        self.take('video',35,True);native._apply_presentation_audio()
        self.assertEqual(levels[-1],0);self.assertEqual(cef._presentation_audio_policy(self.w.state.snapshot()),(35,True))
        self.w._toggle_quick_presentation_mute(False);native._apply_presentation_audio()
        self.assertEqual(levels[-1],.35);self.assertEqual(cef._presentation_audio_policy(self.w.state.snapshot()),(35,False))
    def test_controls_disabled_without_audio_permission(self):
        self.take('html',allowed=False);self.assertFalse(self.w.quick_volume_mute_button.enabled)
        self.take('video');self.assertTrue(self.w.quick_volume_slider.enabled)
if __name__=='__main__':unittest.main()
