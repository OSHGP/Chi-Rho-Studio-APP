"""Saved sizing warnings use the same validity rules and never calculate."""
from __future__ import annotations
import ast
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from types import SimpleNamespace
import unittest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QGroupBox,QToolButton,QWidget,QStyle,QStyleOptionGroupBox
from chi_rho_studio.card_sizing import card_sizing_basis,card_sizing_basis_matches
ROOT=Path(__file__).resolve().parents[1]
TREE=ast.parse((ROOT/'chi_rho_studio/main_window.py').read_text())
NS=dict(Qt=Qt,QWidget=QWidget,QGroupBox=QGroupBox,QToolButton=QToolButton,
        QStyle=QStyle,QStyleOptionGroupBox=QStyleOptionGroupBox,
        card_sizing_basis=card_sizing_basis,card_sizing_basis_matches=card_sizing_basis_matches,
        TOP_BOTTOM_MIN_CARD_HEIGHT=35)
class Info(QToolButton):
    def __init__(self,parent):
        super().__init__(parent);self.setFixedSize(18,18)
NS['_InfoToolButton']=Info
node=next(n for n in TREE.body if isinstance(n,ast.ClassDef) and n.name=='_InfoGroupBox')
exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'main_window.py','exec'),NS)
Group=NS['_InfoGroupBox']
def method(name):
    node=next(n for n in ast.walk(TREE) if isinstance(n,ast.FunctionDef) and n.name==name)
    ns=dict(NS);exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'main_window.py','exec'),ns)
    return ns[name]

class Host:
    _front_card_calculation_stale=method('_front_card_calculation_stale')
    _refresh_front_card_sizing_warning=method('_refresh_front_card_sizing_warning')
    _review_front_card_calculation=method('_review_front_card_calculation')
    def __init__(self,axis='height'):
        self.db=None;self.hymn_db=None
        self.theme_profiles={'sanctuary':{'font_family':'Georgia'}};self.theme_assignments={}
        self.scene_styles={k:{'card_size':'auto_'+axis,'card_width':82,'card_height':55,
                            'card_position':'center','font_size':58,'line_spacing':130,
                            f'card_auto_{axis}_result_{axis}':82 if axis=='width' else 55}
                           for k in ('bible','hymn')}
        for kind,style in self.scene_styles.items():
            style[f'card_auto_{axis}_basis']=card_sizing_basis((),kind,style,self.theme_profiles['sanctuary'])
        self.i18n=SimpleNamespace(tr=lambda key,fallback:fallback)
        self.opened=[];self._open_settings_at=lambda index,**kw:self.opened.append((index,kw))
        self.group=Group('Output Visuals');self.group.resize(360,140)
        warning=QToolButton(self.group);warning.setFixedSize(18,18);warning.hide()
        self.group.sizing_warning_button=warning
        warning.clicked.connect(lambda:self._review_front_card_calculation('hymn'))
        self._front_scene_image_controls={'hymn':{'group':self.group}}

class WarningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_current_is_quiet_and_changed_dimension_warns_for_both_axes(self):
        for axis,dimension in [('height','card_width'),('width','card_height')]:
            h=Host(axis)
            self.assertEqual(h._front_card_calculation_stale('hymn'),'')
            h.scene_styles['hymn'][dimension]+=5
            self.assertEqual(h._front_card_calculation_stale('hymn'),axis)
            h._refresh_front_card_sizing_warning('hymn')
            w=h.group.sizing_warning_button
            self.assertFalse(w.isHidden());self.assertIn('Card '+axis,w.toolTip())
            h.scene_styles['hymn'][dimension]-=5
            h._refresh_front_card_sizing_warning('hymn');self.assertTrue(w.isHidden())
            h.group.close()

    def test_restart_saved_stale_inputs_still_warn(self):
        h=Host('width');saved=dict(h.scene_styles['hymn'])
        saved['card_height']=70
        restarted=Host('width');restarted.scene_styles['hymn']=saved
        self.assertEqual(restarted._front_card_calculation_stale('hymn'),'width')
        h.group.close();restarted.group.close()

    def test_recalculation_clears_warning_and_card_swap_does_not_create_one(self):
        h=Host();s=h.scene_styles['hymn'];s['font_size']=70
        self.assertEqual(h._front_card_calculation_stale('hymn'),'height')
        s['card_auto_height_basis']=card_sizing_basis((),'hymn',s,h.theme_profiles['sanctuary'])
        s['card_id']='frosted_glass';s['card_stylesheet_url']='/new.css'
        self.assertEqual(h._front_card_calculation_stale('hymn'),'')
        h.group.close()

    def test_manual_presets_and_media_are_quiet(self):
        h=Host()
        for size in ('custom','large','automatic'):
            h.scene_styles['hymn']['card_size']=size
            self.assertEqual(h._front_card_calculation_stale('hymn'),'')
        self.assertEqual(h._front_card_calculation_stale('announcement'),'')
        h.group.close()

    def test_click_opens_matching_scene_and_tooltip_can_translate(self):
        h=Host();h.i18n=SimpleNamespace(tr=lambda key,fallback:'RU:'+fallback)
        h.scene_styles['hymn']['font_size']=70;h._refresh_front_card_sizing_warning('hymn')
        self.assertTrue(h.group.sizing_warning_button.toolTip().startswith('RU:'))
        h.group.sizing_warning_button.click()
        self.assertEqual(h.opened,[(None,{'section_title':'RU:Hymn Scene'})])
        h.group.close()

    def test_warning_follows_info_without_overlap_ltr_and_rtl(self):
        h=Host();h.group.sizing_warning_button.show()
        for direction in (Qt.LayoutDirection.LeftToRight,Qt.LayoutDirection.RightToLeft):
            h.group.setLayoutDirection(direction);h.group._position_info_button()
            a=h.group.info_button.geometry();b=h.group.sizing_warning_button.geometry()
            self.assertFalse(a.intersects(b))
            if direction==Qt.LayoutDirection.LeftToRight:self.assertGreater(b.left(),a.right())
            else:self.assertLess(b.right(),a.left())
        h.group.close()

if __name__=='__main__':unittest.main()
