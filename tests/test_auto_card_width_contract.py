"""Auto Width shares manual calculation lifetime while saving its own result."""
import unittest
from unittest.mock import patch
import test_scene_image_fitting_contract as harness
from test_card_sizing_controls_contract import CardSizingControls
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.card_sizing import library_card_sizing_sample, card_sizing_basis, card_sizing_basis_matches
from chi_rho_studio.scene_styles import normalize_scene_style
from chi_rho_studio.state import OutputState
harness.library_card_sizing_sample=library_card_sizing_sample
harness.card_sizing_basis=card_sizing_basis
harness.card_sizing_basis_matches = card_sizing_basis_matches

class AutoCardWidth(CardSizingControls):
    def context(self):
        db=HymnDatabase(self.manager.installed_root.parent/'width.sqlite')
        db.save({'title':'Test','language':'English','sections':[{'label':'Verse','text':'Some lyric words '*80}]})
        editor=self.editor(card_size='auto_width',card_height=60,card_width=82)
        theme={'font_family':'DejaVu Sans'}
        def configure():
            state=editor.build_preview_state(theme)
            editor._configure_card_calculation((db,),theme,state)
            return state
        editor._auto_height_context_provider=configure
        return editor,db,theme,configure
    def test_explicit_width_result_reopens_and_changes_keep_saved_width(self):
        editor,db,theme,configure=self.context()
        with patch.object(harness,'library_card_sizing_sample',side_effect=AssertionError('Automatic scan')):
            self.assertFalse(configure()['card_auto_height_calculate'])
        editor.auto_height_label.click();state=configure()
        self.assertTrue(state['card_auto_height_calculate'])
        editor._accept_card_height(state['card_auto_height_request_key'],64,False)
        done=configure()
        self.assertEqual((done['card_width'],done['card_height']),(64,60))
        self.assertEqual(done['settings_preview_size_calculating'],'')
        saved=editor.values();other=self.editor(**saved)
        state=other.build_preview_state(theme);other._configure_card_calculation((db,),theme,state)
        self.assertEqual(state['settings_preview_size_calculating'],'')
        editor.card_height_spin.setValue(70);state=configure()
        self.assertEqual(editor.values()['card_size'],'auto_width')
        self.assertEqual(state['card_width'],64)
        self.assertIn('recalculation',state['settings_preview_size_calculating'])
        editor.set_values({'card_size':'auto_width','card_width':82,'card_height':60})
        self.assertEqual(editor.values()['card_auto_width_basis'],'')
    def test_fill_width_switches_custom_but_fill_height_keeps_auto_width(self):
        editor=self.editor(card_size='auto_width',card_position='top')
        editor.card_fill_edge_check.setChecked(True)
        self.assertEqual(editor.values()['card_size'],'custom')
        self.assertEqual(editor.card_width_spin.value(),100)
        self.assertFalse(editor.card_width_spin.isEnabled())
        editor=self.editor(card_size='auto_width',card_position='left')
        editor.card_fill_edge_check.setChecked(True)
        self.assertEqual(editor.values()['card_size'],'auto_width')
        self.assertEqual(editor.card_height_spin.value(),100)
        self.assertFalse(editor.card_height_spin.isEnabled())
        self.assertTrue(editor.card_width_spin.isHidden())
        self.assertFalse(editor.auto_height_label.isHidden())
    def test_axis_switch_rejects_late_height_result(self):
        editor,db,theme,configure=self.context()
        editor.auto_height_label.click();old=configure()['card_auto_height_request_key']
        self.select(editor.card_size_combo,'auto_height');configure()
        editor._accept_card_height(old,99,True)
        self.assertEqual(editor.card_height_spin.value(),60)
        self.assertEqual(editor.card_width_spin.value(),82)
    def test_width_reference_respects_explicit_hymn_lines(self):
        editor,db,theme,configure=self.context()
        db.save({'title':'Tall','language':'English','sections':[{'label':'Verse','text':'\n'.join(['short']*64)}]})
        reference=library_card_sizing_sample((db,),'hymn',{'card_size':'auto_width','card_height':20,'font_size':50,'line_spacing':132},theme)
        self.assertEqual(reference['text'],'\n'.join(['short']*64))
    def test_live_state_and_normalization_keep_mode_and_no_calculation(self):
        style=normalize_scene_style('bible',{'card_size':'auto_width','card_width':64,'card_height':60,'card_auto_width_overflow':True})
        state=OutputState();state.set_scene_style(style,{}, {})
        snap=state.snapshot()
        self.assertEqual(snap['card_size'],'auto_width')
        self.assertEqual(snap['card_width'],64)
        self.assertFalse(snap['card_auto_height_calculate'])
        self.assertTrue(snap['card_auto_height_overflow'])
        self.assertEqual(normalize_scene_style('announcement',{'card_size':'auto_width'})['card_size'],'custom')

if __name__=='__main__':unittest.main()
