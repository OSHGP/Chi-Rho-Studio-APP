#!/usr/bin/env python3
"""Actual Qt Idle controls, using production methods without starting CEF."""
import unittest
from unittest.mock import Mock
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication,QDialog,QWidget,QFormLayout,QLineEdit,
                              QCheckBox,QComboBox,QPushButton,QHBoxLayout,QLabel,QVBoxLayout)
import test_idle_branding as contracts

app=QApplication.instance() or QApplication([])
extras={name:globals()[name] for name in ('Qt','QWidget','QFormLayout','QLineEdit','QCheckBox','QComboBox','QPushButton','QHBoxLayout','QLabel','QVBoxLayout')}
Harness=contracts.extracted('SettingsDialog',contracts.SETTINGS_NAMES|{'_idle_tab'},base=QDialog,extras=extras)

class IdleControlsTests(unittest.TestCase):
    def create(self,values):
        w=Harness()
        w.translator=contracts.SimpleNamespace(tr=lambda key,fallback,**kw:fallback.format(**kw))
        w._logo_value=values.get('idle_logo_url','')
        w._church_identity_logo_value='/user-assets/church.png'
        w._idle_use_church_logo=values.get('idle_use_church_logo',False)
        w._theme_assignments={'idle':values.get('theme','sanctuary'),'bible':'royal'}
        w._appearance_current_page='idle'
        w._select_data=lambda combo,value:combo.setCurrentIndex(combo.findData(value))
        w._select_appearance_theme_combo=Mock()
        w._appearance_preview_changed=Mock()
        w._set_settings_logo_thumbnail=Mock()
        w.select_section=Mock()
        w._choose_logo=Mock()
        w._clear_logo=Mock()
        tab=w._idle_tab(values)
        QVBoxLayout(w).addWidget(tab)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        return w
    def test_fresh_controls_have_fourth_branded_option_and_empty_title(self):
        w=self.create({})
        self.assertEqual(w.idle_layout_combo.count(),4)
        self.assertEqual(w.idle_layout_combo.itemText(3),'Chi Rho Studio')
        self.assertEqual(w.idle_layout_combo.currentData(),contracts.branding.CRS_IDLE_LAYOUT)
        self.assertEqual(w.idle_title_entry.text(),'')
        self.assertEqual(w.idle_fit_combo.currentData(),'contain')
        self.assertFalse(w.idle_fit_combo.isEnabled())
        self.assertFalse(w.idle_use_church_logo_check.isEnabled())
        self.assertFalse(w.idle_show_title_check.isChecked())
        self.assertFalse(w.idle_show_subtitle_check.isChecked())
    def test_existing_values_survive_preset_roundtrip(self):
        w=self.create({'idle_layout':'logo_with_text','idle_title':'Welcome','idle_subtitle':'My church',
                       'idle_logo_url':'/user-assets/mine.png','idle_image_fit':'cover',
                       'idle_show_title':True,'idle_show_subtitle':True,'theme':'royal'})
        self.assertTrue(w.idle_fit_combo.isEnabled())
        self.assertEqual(w.idle_title_entry.text(),'Welcome')
        w.idle_layout_combo.setCurrentIndex(w.idle_layout_combo.findData(contracts.branding.CRS_IDLE_LAYOUT))
        self.assertFalse(w.idle_logo_choose_button.isEnabled())
        self.assertFalse(w.idle_logo_clear_button.isEnabled())
        self.assertFalse(w.idle_title_entry.isEnabled())
        self.assertEqual(w.idle_fit_combo.currentData(),'contain')
        self.assertEqual(w._theme_assignments,{'idle':'sanctuary','bible':'royal'})
        self.assertEqual(w._idle_preview_logo_url(),contracts.branding.CRS_IDLE_LOGO_URL)
        w.idle_layout_combo.setCurrentIndex(w.idle_layout_combo.findData('centered_logo'))
        self.assertTrue(w.idle_logo_choose_button.isEnabled())
        self.assertTrue(w.idle_title_entry.isEnabled())
        self.assertEqual(w._logo_value,'/user-assets/mine.png')
        self.assertEqual(w.idle_title_entry.text(),'Welcome')
        self.assertTrue(w.idle_show_title_check.isChecked())
    def test_restore_defaults_resets_actual_controls(self):
        w=self.create({'idle_layout':'fullscreen_logo','idle_title':'Saved title','idle_subtitle':'Saved subtitle',
                       'idle_logo_url':'/user-assets/mine.png','idle_image_fit':'stretch',
                       'idle_show_title':True,'idle_show_subtitle':True,'idle_use_church_logo':True,'theme':'royal'})
        w._restore_idle_defaults()
        self.assertEqual(w.idle_layout_combo.currentData(),contracts.branding.CRS_IDLE_LAYOUT)
        self.assertEqual(w.idle_title_entry.text(),'')
        self.assertEqual(w.idle_subtitle_entry.text(),'')
        self.assertEqual(w.idle_fit_combo.currentData(),'contain')
        self.assertFalse(w.idle_fit_combo.isEnabled())
        self.assertFalse(w.idle_use_church_logo_check.isChecked())
        self.assertEqual(w._theme_assignments['idle'],'sanctuary')
    def test_old_settings_without_layout_keep_custom_logo_mode(self):
        w=self.create({'idle_title':'Saved church','idle_logo_url':'/user-assets/mine.png'})
        self.assertEqual(w.idle_layout_combo.currentData(),'logo_with_text')
        self.assertTrue(w.idle_fit_combo.isEnabled())
        self.assertEqual(w._idle_effective_draft_logo_value(),'/user-assets/mine.png')

if __name__=='__main__': unittest.main(argv=[contracts.sys.argv[0],*contracts.rest])
