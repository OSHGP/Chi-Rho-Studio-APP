import ast
import copy
import json
import unittest
import os
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
import __future__
from PySide6.QtWidgets import *
from PySide6.QtCore import *
from PySide6.QtGui import *
from chi_rho_studio.scene_styles import *
from chi_rho_studio.theme_data import *
from chi_rho_studio.obs_transitions import *
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.scene_visual_thumbnails import *
ROOT = Path(__file__).resolve().parents[1]
tree=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
selected=[n for n in tree.body if
          isinstance(n,ast.ClassDef) and n.name in {'SceneStyleEditor','PresentationAppearanceEditor'}
          or isinstance(n,ast.FunctionDef) and n.name in {'_visual_image_fit_combo','_configure_long_settings_combo','_card_visual_defaults_for_style','_scene_style_with_background_visual_defaults','_presentation_appearance_with_background_visual_defaults'}]
class Translation:
    def tr(self,key,fallback,**kwargs):return fallback.format(**kwargs)
class ObsTransitionField(QWidget):
    def __init__(self,*args,**kwargs):super().__init__()
    def transition_name(self):return DEFAULT_OBS_TRANSITION
    def duration(self):return DEFAULT_OBS_TRANSITION_DURATION
    def update_transitions(self,*args):pass
def localized_scene_component_text(translator,visual,field):return visual.get(field,'')
def _install_scene_image_thumbnail_tooltip(*args):pass
def _set_scene_image_combo_item_preview(*args):pass
def _set_scene_image_combo_preview(*args):pass
def _scene_visual_hover_preview_path(*args):return ''
def _operator_icon(*args):return QIcon()
# Keep production normalization/default ownership. Only unrelated browser,
# thumbnail, icon and OBS controls are stubbed in this focused Qt harness.
selected.insert(0, next(n for n in tree.body if isinstance(n,ast.Assign)
    and any(isinstance(t,ast.Name) and t.id=='BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS' for t in n.targets)))
exec(compile(ast.Module(body=selected,type_ignores=[]),'Production Appearance editors','exec',flags=__future__.annotations.compiler_flag),globals())
import tempfile
app=QApplication.instance() or QApplication([])


class SceneImageFittingContract(unittest.TestCase):
    def test_production_editors_keep_independent_image_fits_and_restore_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            import json
            bundled=Path(directory)/'bundled'
            for role,identifiers in [('background',('transparent','gradient')),('card',('simple_frame','plain_panel','none'))]:
                for identifier in identifiers:
                    folder=bundled/('backgrounds' if role=='background' else 'cards')/identifier
                    folder.mkdir(parents=True)
                    (folder/'manifest.json').write_text(json.dumps({'id':identifier,'package_type':role,'native_renderer':True}))
            manager=TemplateManager(Path(directory)/'installed',bundled)
            image=QImage(100,50,QImage.Format.Format_RGB32);image.fill(QColor('blue'))
            imagepath=Path(directory)/'test.png';image.save(str(imagepath))
            card=manager.import_scene_image(imagepath,'card_image')
            background=manager.import_scene_image(imagepath,'background_image')
            for kind in ('bible','hymn','announcement'):
                values={'background_source':'image','background_image_id':background['id'],'background_image_fit':'contain',
                        'card_source':'image','card_image_id':card['id'],'card_image_fit':'stretch','video_mode':'framed'}
                editor=SceneStyleEditor(kind,values,manager,Translation(),embedded_preview=False)
                assert editor.values()['background_image_fit']=='contain'
                assert editor.values()['card_image_fit']=='stretch'
                assert editor.card_image_fit_combo.findData('contain') == -1
                assert editor.background_image_fit_combo.findData('contain') >= 0
                assert editor.background_image_fit_combo.isEnabled()
                if kind!='announcement':assert editor.card_image_fit_combo.isEnabled()
                changes=[]
                editor.previewChanged.connect(lambda: changes.append(True))
                editor.background_image_fit_combo.setCurrentIndex(editor.background_image_fit_combo.findData('cover'))
                assert editor.values()['background_image_fit']=='cover'
                assert changes
                editor.set_values({})
                assert editor.values()['background_image_fit']=='cover'
                assert editor.values()['card_image_fit']=='cover'
                assert not editor.background_image_fit_combo.isEnabled()
                editor.deleteLater()
            values={'background_mode':'fixed','background_source':'image','background_image_id':background['id'],'background_image_fit':'stretch',
                    'card_mode':'fixed','card_source':'image','card_image_id':card['id'],'card_image_fit':'stretch'}
            editor=PresentationAppearanceEditor(values,manager,Translation())
            assert editor.values()['background_image_fit']=='stretch'
            assert editor.values()['card_image_fit']=='stretch'
            assert editor.background_image_fit_combo.isEnabled()
            assert editor.card_image_fit_combo.isEnabled()
            editor.card_mode_combo.setCurrentIndex(editor.card_mode_combo.findData('follow'))
            assert not editor.card_image_fit_combo.isEnabled()
            assert editor.values()['card_image_fit']=='stretch'
            assert editor.background_image_fit_combo.isEnabled()
            editor.card_mode_combo.setCurrentIndex(editor.card_mode_combo.findData('fixed'))
            assert editor.card_image_fit_combo.isEnabled()
            editor.set_values({})
            assert editor.values()['background_image_fit']=='cover'
            assert not editor.background_image_fit_combo.isEnabled()

    def test_card_contain_falls_back_to_cover_without_changing_background(self):
        for normalize in (lambda v: normalize_scene_style("bible",v), normalize_presentation_appearance):
            result=normalize({"card_image_fit":"contain","background_image_fit":"contain"})
            self.assertEqual(result["card_image_fit"],"cover")
            self.assertEqual(result["background_image_fit"],"contain")
        from chi_rho_studio.state import OutputState
        state=OutputState()
        state.set_scene_style({"card_image_fit":"contain","background_image_fit":"contain"},{},{})
        state.set_presentation_appearance({"card_image_fit":"contain"},{},{})
        self.assertEqual(state.snapshot()["card_image_fit"],"cover")
        self.assertEqual(state.snapshot()["presentation_card_image_fit"],"cover")

    def test_defaults_and_invalid_values_use_cover(self):
        for content_type in ('bible','hymn','announcement'):
            for bad in (None,'bad',42):
                style=normalize_scene_style(content_type, {'background_image_fit':bad,'card_image_fit':bad})
                self.assertEqual((style['background_image_fit'],style['card_image_fit']),('cover','cover'))
        appearance=normalize_presentation_appearance({'card_image_fit':'bad'})
        self.assertEqual((appearance['background_image_fit'],appearance['card_image_fit']),('cover','cover'))

    def test_serialized_scene_choices_survive_normalization_independently(self):
        for content_type in ('bible','hymn','announcement'):
            values=normalize_scene_style(content_type, {'background_image_fit':' CONTAIN ','card_image_fit':'stretch'})
            restored=normalize_scene_style(content_type,json.loads(json.dumps(values)))
            self.assertEqual((restored['background_image_fit'],restored['card_image_fit']),('contain','stretch'))
        values=normalize_presentation_appearance({'background_image_fit':'stretch','card_image_fit':'stretch'})
        self.assertEqual(normalize_presentation_appearance(json.loads(json.dumps(values))),values)

    def test_output_state_keeps_scene_and_presentation_choices_independent(self):
        from chi_rho_studio.state import OutputState
        state=OutputState()
        for content_type in ('bible','hymn','announcement'):
            style=normalize_scene_style(content_type, {'background_image_fit':'contain','card_image_fit':'stretch'})
            state.set_scene_style(style,{}, {})
            state.set_presentation_appearance({'background_image_fit':'stretch','card_image_fit':'cover'}, {}, {})
            snapshot=state.clone().snapshot()
            self.assertEqual(snapshot['background_image_fit'],'contain')
            self.assertEqual(snapshot['card_image_fit'],'stretch')
            self.assertEqual(snapshot['presentation_background_image_fit'],'stretch')
            self.assertEqual(snapshot['presentation_card_image_fit'],'cover')
        state.set_scene_style({'background_image_fit':'bad','card_image_fit':None}, {}, {})
        self.assertEqual(state.snapshot()['background_image_fit'],'cover')
        self.assertEqual(state.snapshot()['card_image_fit'],'cover')


if __name__=='__main__':
    unittest.main()
