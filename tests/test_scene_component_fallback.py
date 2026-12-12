"""Scene-specific missing package recovery with real bundled metadata."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.scene_component_fallback import resolve_scene_components
from chi_rho_studio.scene_styles import DEFAULT_SCENE_STYLES, DEFAULT_PRESENTATION_APPEARANCE
from chi_rho_studio.state import OutputState
from chi_rho_studio.queue_visual_settings import apply_queue_visual_settings

ROOT = Path(__file__).resolve().parents[1]


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manager = TemplateManager(Path(self.temp.name), ROOT / 'chi_rho_studio/component_packages/bundled')

    def test_each_scene_repairs_each_role_independently(self):
        for kind, defaults in {**DEFAULT_SCENE_STYLES, 'presentation': DEFAULT_PRESENTATION_APPEARANCE}.items():
            for missing in [('background',), ('card',), ('background', 'card')]:
                with self.subTest(kind=kind, missing=missing):
                    style = dict(defaults, background_id='stars', card_id='linen_card',
                                 font_size=63, card_width=67, theme='custom', background_mode='fixed')
                    before = copy.deepcopy(style)
                    for role in missing: style[f'{role}_id']='not-installed'
                    bg, card = resolve_scene_components(self.manager, style, kind)
                    for role, component in [('background',bg),('card',card)]:
                        self.assertEqual(component['id'], defaults[f'{role}_id'] if role in missing else before[f'{role}_id'])
                    for key in ['font_size','card_width','theme','background_mode']:
                        self.assertEqual(style[key], before[key])

    def test_explicit_transparent_none_and_valid_image_choices_survive(self):
        for kind in ['bible','hymn','announcement','presentation']:
            style = dict(background_id='transparent',card_id='none',background_source='image',
                         background_image_id='my-image',card_image_fit='cover')
            before = copy.deepcopy(style)
            resolve_scene_components(self.manager, style, kind)
            self.assertEqual(style,before)

    def test_fallback_uses_replacement_controls_and_preserves_queue_source(self):
        item = {'scene_background_id':'missing','scene_visual_settings':{'background':{
            'component_id':'missing','values':{'motion_speed':1,'intensity':0}}}}
        original=copy.deepcopy(item)
        style=apply_queue_visual_settings(self.manager,item,dict(background_id='missing',card_id='none'))
        resolve_scene_components(self.manager,style,'hymn')
        self.assertEqual(style['background_motion_speed'],50)
        self.assertEqual(item,original)
        style={'background_id':'missing','card_id':'none','background_color_mode':'custom','background_custom_color':'#FF00FF'}
        resolve_scene_components(self.manager,style,'bible')
        self.assertEqual(style['background_color_mode'],'theme')

    def test_live_removal_uses_separate_presentation_defaults_without_restarting(self):
        with patch('chi_rho_studio.gradient_timeline.time.monotonic',return_value=100), patch('chi_rho_studio.state.time.time',return_value=100):
            state=OutputState()
            state._state.update(content_type='hymn',background_id='missing',card_id='missing',
                presentation_background_id='missing',presentation_card_id='missing',
                presentation_background_mode='fixed',presentation_card_mode='follow',
                announcement_playback_position=17.5,scroll_top=727,font_size=64)
            before=state.snapshot()
            maps=[]
            for kind in ['hymn','presentation']:
                style={'background_id':'missing','card_id':'missing'}
                components=resolve_scene_components(self.manager,style,kind)
                maps.append({role:{'missing':component} for role,component in zip(['background','card'],components)})
            state.repair_removed_scene_components(*maps)
            after=state.snapshot()
            self.assertEqual(after['card_id'],'rounded_corner')
            self.assertEqual(after['presentation_card_id'],'plain_panel')
            self.assertEqual(after['background_id'],'gradient')
            self.assertEqual(after['background_motion_speed'],50)
            for key in ['content_revision','announcement_playback_position','scroll_top','font_size',
                        'presentation_background_mode','presentation_card_mode']:
                self.assertEqual(after[key],before[key])


if __name__ == '__main__': unittest.main()
