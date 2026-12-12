"""Longest preview switches its ranking with the Hymn sizing axis."""
from __future__ import annotations
import ast
import copy
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from PySide6.QtGui import QFont,QFontMetricsF,QTextDocument
from PySide6.QtWidgets import QApplication,QComboBox
from chi_rho_studio.hymn_database import HymnDatabase
ROOT=Path(__file__).resolve().parents[1]
TREE=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
node=next(n for n in ast.walk(TREE) if isinstance(n,ast.FunctionDef) and n.name=='_appearance_hymn_preview_sample')
NS=dict(copy=copy,QFont=QFont,QFontMetricsF=QFontMetricsF,QTextDocument=QTextDocument)
exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'main_window.py','exec'),NS)
class Host:
    _appearance_hymn_preview_sample=NS['_appearance_hymn_preview_sample']
    def __init__(self,db):
        self.hymn_database=db;self._appearance_hymn_preview_loaded=False
        self.style={'card_size':'auto_height','card_width':82,'font_size':50}
        self.scene_style_editors={'hymn':SimpleNamespace(values=lambda:dict(self.style))}
        self._scene_assigned_theme_for_preview=lambda kind:{'font_family':'Serif'}
        self._appearance_preview_language_preferences=lambda:['English']
        self.translator=SimpleNamespace(tr=lambda key,fallback,**kw:fallback.format(**kw))
        combo=QComboBox();combo.addItem('Sample','sample');combo.addItem('Longest','long');combo.setCurrentIndex(1)
        self.appearance_preview=SimpleNamespace(sample_length_combo=combo)
class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=HymnDatabase(Path(self.tmp.name)/'hymns.sqlite')
        self.db.save({'title':'A Tall','language':'English','sections':[{'label':'Verse','text':'Short\n'*25}]})
        self.wide='WWWWWWWWWWWWWWWWWWWW'
        self.db.save({'title':'B Wide','language':'Russian','sections':[{'label':'Chorus','text':self.wide}]})
        self.host=Host(self.db)
    def tearDown(self):self.tmp.cleanup()
    def test_mode_change_uses_widest_line_then_restores_height_sample(self):
        h=self.host
        self.assertEqual(h._appearance_hymn_preview_sample()['reference'],'A Tall')
        h.style['card_size']='auto_width'
        sample=h._appearance_hymn_preview_sample()
        self.assertEqual(sample['reference'],'B Wide')
        self.assertEqual(sample['verses'][0]['text'],self.wide)
        self.assertEqual(h.appearance_preview.sample_length_combo.itemText(1),'Longest hymn line')
        h.style['card_size']='auto_height'
        self.assertEqual(h._appearance_hymn_preview_sample()['reference'],'A Tall')
        self.assertEqual(h.appearance_preview.sample_length_combo.itemText(1),'Longest hymn section')
    def test_regular_sample_keeps_language_preference(self):
        h=self.host;h.style['card_size']='auto_width'
        h.appearance_preview.sample_length_combo.setCurrentIndex(0)
        self.assertEqual(h._appearance_hymn_preview_sample()['reference'],'A Tall')
    def test_guest_wider_line_is_available_as_longest_example(self):
        h=self.host;h.style['card_size']='auto_width'
        guest=HymnDatabase(Path(self.tmp.name)/'guest.sqlite')
        guest.save({'title':'Guest Wide','sections':[{'label':'Verse','text':self.wide*2}]})
        h.guest_hymn_database=guest
        self.assertEqual(h._appearance_hymn_preview_sample()['reference'],'Guest Wide')
    def test_ranks_font_width_instead_of_character_count(self):
        h=self.host;h.style['card_size']='auto_width'
        other=HymnDatabase(Path(self.tmp.name)/'other.sqlite')
        other.save({'title':'More characters','sections':[{'label':'Verse','text':'i'*20}]})
        other.save({'title':'Wider glyphs','sections':[{'label':'Verse','text':'W'*12}]})
        h.hymn_database=other
        self.assertEqual(h._appearance_hymn_preview_sample()['reference'],'Wider glyphs')
if __name__=='__main__':unittest.main()
