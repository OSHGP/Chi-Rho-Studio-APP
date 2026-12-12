"""Card decoration does not invalidate geometry calculations, including old bases."""
import copy
import json
import unittest
from chi_rho_studio.card_sizing import card_sizing_basis, card_sizing_basis_matches

class CardSwapTests(unittest.TestCase):
    def basis(self,style,kind='hymn',theme=None):
        return card_sizing_basis((),kind,style,theme or {'font_family':'Georgia'})

    def style(self,axis):
        return {'card_size':axis,'card_width':82,'card_height':78,'card_position':'center',
                'card_fill_edge':False,'font_size':58,'line_spacing':130,
                'card_source':'component','card_id':'plain_panel',
                'card_stylesheet_url':'/plain.css','card_image_id':'','card_image_style':'fixed'}

    def test_card_and_image_swaps_keep_both_axes_current(self):
        for kind in ('bible','hymn'):
            for axis in ('auto_height','auto_width'):
                with self.subTest(kind=kind,axis=axis):
                    style=self.style(axis);saved=self.basis(style,kind)
                    for change in ({'card_id':'simple_frame','card_stylesheet_url':'/frame.css'},
                                   {'card_source':'image','card_image_id':'another-image'},
                                   {'card_image_style':'random'}):
                        self.assertTrue(card_sizing_basis_matches(saved,self.basis({**style,**change},kind)))

    def test_legacy_identity_fields_and_stylesheets_are_compatible(self):
        for axis in ('auto_height','auto_width'):
            style=self.style(axis);current=self.basis(style)
            legacy=json.loads(current)
            legacy[3].update(card_source='component',card_id='linen',
                             card_image_style='fixed',card_image_id='old-image')
            legacy[5]='/old-card.css'
            self.assertTrue(card_sizing_basis_matches(json.dumps(legacy),current))
            # Older saved-to-saved comparison also normalizes both sides.
            other=copy.deepcopy(legacy);other[3]['card_id']='frame';other[5]='/frame.css'
            self.assertTrue(card_sizing_basis_matches(json.dumps(legacy),json.dumps(other)))

    def test_dimensions_font_spacing_and_font_family_still_invalidate(self):
        for axis,dimension in [('auto_height','card_width'),('auto_width','card_height')]:
            style=self.style(axis);saved=self.basis(style)
            for key,value in ((dimension,95),('font_size',70),('line_spacing',150)):
                self.assertFalse(card_sizing_basis_matches(saved,self.basis({**style,key:value})))
            self.assertFalse(card_sizing_basis_matches(saved,self.basis(style,theme={'font_family':'Arial'})))

    def test_position_only_is_current_but_edge_geometry_is_stale(self):
        style=self.style('auto_height');saved=self.basis(style)
        self.assertTrue(card_sizing_basis_matches(saved,self.basis({**style,'card_position':'top'})))
        self.assertFalse(card_sizing_basis_matches(saved,self.basis({**style,'card_position':'top','card_fill_edge':True})))

    def test_content_version_and_hymn_width_algorithm_still_invalidate(self):
        saved=self.basis(self.style('auto_width'));modified=json.loads(saved)
        modified[1]=['changed installed library']
        self.assertFalse(card_sizing_basis_matches(saved,json.dumps(modified)))
        modified=json.loads(saved);modified[0]='content-width-v1'
        self.assertFalse(card_sizing_basis_matches(saved,json.dumps(modified)))

    def test_restoring_typography_clears_stale_and_invalid_bases_fail_closed(self):
        style=self.style('auto_height');saved=self.basis(style)
        style['font_size']=70
        self.assertFalse(card_sizing_basis_matches(saved,self.basis(style)))
        style['font_size']=58;style['card_id']='frosted_glass'
        self.assertTrue(card_sizing_basis_matches(saved,self.basis(style)))
        self.assertFalse(card_sizing_basis_matches('not json',self.basis(style)))
        self.assertFalse(card_sizing_basis_matches('',self.basis(style)))

if __name__=='__main__':unittest.main()
