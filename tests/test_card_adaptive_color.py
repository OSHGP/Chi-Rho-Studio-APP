"""Real Settings/front widgets, queue ownership and runtime state without CEF."""
import copy
import json
import pytest
from PySide6.QtGui import QColor, QImage
from test_text_tab import app, window
from chi_rho_studio.main_window import SceneStyleEditor
from chi_rho_studio.scene_styles import normalize_scene_style
from chi_rho_studio.service_plans import _queue_without_runtime_state, queue_digest


def image_card(w, tmp_path):
    p=tmp_path/'warm.png'; im=QImage(64,32,QImage.Format.Format_RGB32);im.fill(QColor('#996622'));assert im.save(str(p))
    return w.template_manager.import_scene_image(p,'card_image')['id']


@pytest.mark.parametrize('kind',['bible','hymn','text'])
def test_settings_default_enablement_and_restore(window,tmp_path,kind):
    w=window; ident=image_card(w,tmp_path)
    values=dict(card_source='image',card_image_id=ident,card_adaptive_color=True)
    e=SceneStyleEditor(kind,values,w.template_manager,w.i18n,embedded_preview=False)
    assert e.card_adaptive_color_check.isEnabled()
    assert e.card_adaptive_color_check.isChecked()
    assert e.values()['card_adaptive_color'] is True
    e.card_combo.setCurrentIndex(e.card_combo.findData('card:plain_panel'))
    assert not e.card_adaptive_color_check.isEnabled()
    assert e.card_adaptive_color_check.isChecked() # disabled preference retained
    e.set_values(values)
    assert e.card_adaptive_color_check.isEnabled()
    assert e.values()['card_adaptive_color'] is True
    e.set_values(dict(card_adaptive_color=False))
    assert e.values()['card_adaptive_color'] is False
    e.deleteLater()


@pytest.mark.parametrize('kind',['bible','hymn','text'])
def test_front_inherits_and_saves_independent_queue_choice(window,tmp_path,kind):
    w=window; ident=image_card(w,tmp_path)
    w.scene_styles[kind].update(card_source='image',card_image_id=ident,card_adaptive_color=True)
    if kind!='text': w._front_scene_image_group(kind)
    w._refresh_front_scene_image_controls(kind,use_defaults=True)
    c=w._front_scene_image_controls[kind];check=c['card_adaptive_color']
    assert check.isEnabled() and check.isChecked()
    item=w._apply_front_scene_image_selection({'type':kind},kind)
    assert item['scene_card_adaptive_color'] is True
    check.setChecked(False)
    other=w._apply_front_scene_image_selection({'type':kind},kind)
    assert other['scene_card_adaptive_color'] is False
    assert w.scene_styles[kind]['card_adaptive_color'] is True
    style=w._scene_style_with_queue_visual_overrides(kind,w.scene_styles[kind],other)
    assert style['card_adaptive_color'] is False
    # Selecting the first occurrence restores its own preference.
    w._refresh_front_scene_image_controls(kind,queue_item=item)
    assert check.isChecked()
    # Old occurrences without the field inherit the Scene default.
    w._refresh_front_scene_image_controls(kind,queue_item={'type':kind})
    assert check.isChecked()
    # A component disables adaptation but retains the user's preference.
    c['card'].setCurrentIndex(c['card'].findData('card:plain_panel'))
    assert not check.isEnabled() and check.isChecked()
    # Clearing working choices starts with the current Settings default.
    w._refresh_front_scene_image_controls(kind,use_defaults=True)
    assert check.isChecked() and check.isEnabled()


def test_front_inheritance_refreshes_when_settings_change(window):
    w=window;c=w._front_scene_image_controls['text'];check=c['card_adaptive_color']
    assert not check.isChecked()
    w.scene_styles['text']['card_adaptive_color']=True
    w._refresh_front_scene_image_controls('text')
    assert check.isChecked()
    check.setChecked(False)
    w._refresh_front_scene_image_controls('text')
    assert not check.isChecked() # explicit operator choice wins


def test_portable_queue_and_state(window):
    w=window
    for enabled in [False,True]:
        item={'type':'text','text':'# Heading\n- Point','scene_card_adaptive_color':enabled}
        portable=json.loads(json.dumps(_queue_without_runtime_state([item],preserve_guest_media=True)))
        assert portable[0]['scene_card_adaptive_color'] is enabled
        assert queue_digest(portable)!=queue_digest([dict(item,scene_card_adaptive_color=not enabled)])
        style=w._scene_style_with_queue_visual_overrides('text',w.scene_styles['text'],portable[0])
        w.state.set_scene_style(style,{}, {})
        assert w.state.snapshot()['card_adaptive_color'] is enabled


def test_legacy_and_bad_booleans():
    for kind in ['bible','hymn','text']:
        for invalid in [None,'false','true',1]:
            assert normalize_scene_style(kind,dict(card_adaptive_color=invalid))['card_adaptive_color'] is False
        assert normalize_scene_style(kind,dict(card_adaptive_color=True))['card_adaptive_color'] is True


def test_random_card_pool_preserves_toggle(window,tmp_path):
    w=window;image_card(w,tmp_path)
    p=tmp_path/'other.png';im=QImage(32,32,QImage.Format.Format_RGB32);im.fill(QColor('blue'));im.save(str(p))
    w.template_manager.import_scene_image(p,'card_image')
    w._refresh_front_scene_image_controls('text',use_defaults=True)
    c=w._front_scene_image_controls['text']
    c['card_random'].setChecked(True)
    assert c['card_adaptive_color'].isEnabled()
    c['card_adaptive_color'].setChecked(True)
    for _ in range(3):
        item=w._apply_front_scene_image_selection({'type':'text'},'text')
        assert item['scene_card_adaptive_color'] is True
        if 'scene_card_image_id' in item:
            style=w._scene_style_with_queue_visual_overrides('text',w.scene_styles['text'],item)
            assert style['card_source']=='image' and style['card_adaptive_color'] is True


def test_service_plan_roundtrip_both_preferences(tmp_path):
    from chi_rho_studio.service_plans import save_service_plan,load_service_plan
    from unittest.mock import patch
    queue=[dict(type='text',text_body='# Welcome',scene_card_adaptive_color=enabled) for enabled in [True,False]]
    path=tmp_path/'adaptive.chirho'
    save_service_plan(path,name='Adaptive',queue=queue,app_version='test',media_library=None)
    with patch('chi_rho_studio.service_plans._atomic_replace',side_effect=AssertionError('read-only load wrote data')):
        loaded=load_service_plan(path,media_library=None,restore_media=False)
    assert [i['scene_card_adaptive_color'] for i in loaded['queue']]==[True,False]


def test_actual_locale_lookup(window):
    from chi_rho_studio.i18n import TranslationManager
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    for lang in ['en-US','ru-RU']:
        tr=TranslationManager(root/'locales',lang)
        assert tr.tr('selection.adaptive_color') != 'selection.adaptive_color'
        assert tr.tr('selection.adaptive_color_tip') != 'selection.adaptive_color_tip'
        assert tr.tr('text.clear_contents_help') != 'text.clear_contents_help'
