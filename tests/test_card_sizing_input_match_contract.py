"""Saved sizing is invalidated by effective inputs, not a history of edits."""
import unittest
from pathlib import Path
from unittest.mock import patch
import test_scene_image_fitting_contract as harness
from test_card_sizing_controls_contract import CardSizingControls
from chi_rho_studio.hymn_database import HymnDatabase
from chi_rho_studio.card_sizing import library_card_sizing_sample, card_sizing_basis, card_sizing_basis_matches
harness.library_card_sizing_sample=library_card_sizing_sample
harness.card_sizing_basis=card_sizing_basis
harness.card_sizing_basis_matches=card_sizing_basis_matches

class CardSizingInputMatch(unittest.TestCase):
    setUp=CardSizingControls.setUp
    editor=CardSizingControls.editor
    select=CardSizingControls.select
    def context(self,mode,fixed=49,result=60):
        db=HymnDatabase(Path(self.temp.name)/f'{mode}.sqlite')
        db.save({'title':'Test','language':'English','sections':[{'label':'Verse','text':'Some words'}]})
        axis='height' if mode=='auto_height' else 'width'
        opposite='width' if axis=='height' else 'height'
        editor=self.editor(card_size=mode,**{f'card_{opposite}':fixed})
        theme={'font_family':'Sans Serif'}
        def configure():
            state=editor.build_preview_state(theme)
            editor._configure_card_calculation((db,),theme,state)
            return state
        editor._auto_height_context_provider=configure
        state=configure();editor._auto_height_requested_key=editor._auto_height_context_key
        editor._accept_card_height(editor._auto_height_context_key,result,False)
        self.assertEqual(configure()['settings_preview_size_calculating'],'')
        return editor,configure
    def test_returning_49_after_52_clears_stale_without_scanning_both_axes(self):
        for mode in ('auto_height','auto_width'):
            with self.subTest(mode=mode):
                editor,configure=self.context(mode)
                spin=editor.card_width_spin if mode=='auto_height' else editor.card_height_spin
                def cancellation_only(databases, kind, style, theme, **kwargs):
                    self.assertEqual(style['card_size'], 'custom')
                    return {}
                with patch.object(harness,'library_card_sizing_sample',side_effect=cancellation_only):
                    spin.setValue(52);self.assertIn('recalculation',configure()['settings_preview_size_calculating'])
                    spin.setValue(49);self.assertEqual(configure()['settings_preview_size_calculating'],'')
                    initial=editor.font_size_spin.value()
                    editor.font_size_spin.setValue(initial+1);self.assertIn('recalculation',configure()['settings_preview_size_calculating'])
                    editor.font_size_spin.setValue(initial);self.assertEqual(configure()['settings_preview_size_calculating'],'')
    def test_all_unfilled_positions_keep_saved_result_current(self):
        for mode in ('auto_height','auto_width'):
            editor,configure=self.context(mode)
            for position in ('top','bottom','left','right','center'):
                self.select(editor.card_position_combo,position)
                self.assertEqual(configure()['settings_preview_size_calculating'],'', (mode,position))
    def test_fill_and_unfill_restore_current_inputs(self):
        for mode,position in (('auto_height','top'),('auto_width','left')):
            editor,configure=self.context(mode)
            self.select(editor.card_position_combo,position)
            editor.card_fill_edge_check.setChecked(True)
            self.assertIn('recalculation',configure()['settings_preview_size_calculating'])
            editor.card_fill_edge_check.setChecked(False)
            self.assertEqual(configure()['settings_preview_size_calculating'],'')
    def test_position_minimum_restores_original_free_height(self):
        editor,configure=self.context('auto_width',fixed=20)
        self.select(editor.card_position_combo,'top')
        self.assertEqual(editor.card_height_spin.value(),35)
        self.assertIn('recalculation',configure()['settings_preview_size_calculating'])
        self.select(editor.card_position_combo,'center')
        self.assertEqual(editor.card_height_spin.value(),20)
        self.assertEqual(configure()['settings_preview_size_calculating'],'')
        editor,configure=self.context('auto_height',result=20)
        self.select(editor.card_position_combo,'top')
        self.assertEqual(editor.card_height_spin.value(),35)
        self.assertEqual(configure()['settings_preview_size_calculating'],'')
        self.select(editor.card_position_combo,'center')
        self.assertEqual(editor.card_height_spin.value(),20)
        self.assertEqual(configure()['settings_preview_size_calculating'],'')
    def test_saved_format_still_compares_fill_axes_and_rejects_bad_basis(self):
        import json
        def basis(position,fill):return json.dumps(['content-layout-v3',[],'hymn',{'card_position':position,'card_fill_edge':fill,'card_width':49},'Sans Serif',None])
        self.assertTrue(card_sizing_basis_matches(basis('top',False),basis('center',False)))
        self.assertTrue(card_sizing_basis_matches(basis('left',True),basis('right',True)))
        self.assertFalse(card_sizing_basis_matches(basis('top',True),basis('left',True)))
        self.assertFalse(card_sizing_basis_matches('',basis('top',False)))
        self.assertFalse(card_sizing_basis_matches('broken',basis('top',False)))

if __name__=='__main__':unittest.main()
