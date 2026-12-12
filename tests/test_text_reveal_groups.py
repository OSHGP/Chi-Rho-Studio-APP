"""Grouped prose, individual list cues, and opt-in return position."""
import copy
from unittest.mock import patch
import pytest
from test_text_tab import app,window,fill
from chi_rho_studio.text_items import parse_text,normalize_text_item,text_display_fields
from chi_rho_studio.state import OutputState
from chi_rho_studio.service_plans import save_service_plan,load_service_plan


def steps(body):
    rows,count=parse_text(body)
    return [(r['kind'],''.join(t['text'] for t in r['tokens']),r['step']) for r in rows if r['kind']!='blank'],count


def test_first_annotated_example():
    rows,count=steps('# Image Standard\n## Standard Formatting\n### Announcement Test\n\nWelcome to our service.\n**Important announcement**\n*Please read carefully.*\n---\n## Numbered List\n1. First instruction\n2. **Second instruction**\n3. *Third instruction*\n\n***Thank you for coming!***\nEnd of standard test.')
    assert count==4
    assert [r[2] for r in rows]==[0]*8+[1,2,3,4,4]


def test_second_annotated_example():
    rows,count=steps('# HTML Card\n## HTML Rendering\n### Mixed Formatting\n\n**Bold**\n***Bold italic***\n---\n## Bullet List\n- Regular bullet\n- **Bold bullet**\n\n## Numbered List\n1. First item\n2. *Second item*\nEnd of HTML test.')
    assert count==6
    assert [r[2] for r in rows]==[0]*7+[1,2,3,4,5,6]


def test_nested_points_blanks_rules_and_trailing_prose():
    rows,count=steps('# Heading\nIntro\n\nMore intro\n- Main\n  - Child\n\n  - Another child\n---\n## Next section\nParagraph\n\nAnother paragraph\n1. Last point\n---\nEnd\nThank you\n---')
    assert count==4
    assert [r[2] for r in rows]==[0,0,0,1,1,1,2,2,2,2,3,4,4,4,4]
    assert steps('First paragraph\n\nSecond paragraph')[1]==0


@pytest.mark.parametrize('mode',['cue','automatic'])
@pytest.mark.parametrize('remember',[False,True])
def test_return_to_item_and_automatic_clock(mode,remember):
    state=OutputState();item=normalize_text_item(dict(text_body='Intro\n- One\n- Two',text_reveal=mode,text_interval=2,text_remember_position=remember,_runtime_text_visible_steps=1))
    with patch('chi_rho_studio.state.time.monotonic',return_value=100):state.show(item)
    with patch('chi_rho_studio.state.time.monotonic',return_value=100):
        assert state.snapshot()['text_visible_steps']==(1 if remember else 0)
    if mode=='automatic':
        with patch('chi_rho_studio.state.time.monotonic',return_value=102.1):
            assert state.snapshot()['text_visible_steps']==(2 if remember else 1)
    state.show(dict(type='bible',verses=[]))
    with patch('chi_rho_studio.state.time.monotonic',return_value=200):state.show(item)
    with patch('chi_rho_studio.state.time.monotonic',return_value=201):
        assert state.snapshot()['text_visible_steps']==(1 if remember else 0)


def test_front_checkbox_persistence_and_default_restart(window):
    w=window;fill(w)
    assert not w.text_remember_position_check.isChecked()
    w._add_prepared_end();item=w.queue[0]
    w._render_queue_item_into_state(item,w.state);w.navigate_output(1)
    assert '_runtime_text_visible_steps' not in item
    w.state.show(dict(type='bible',verses=[]));w._render_queue_item_into_state(item,w.state)
    assert w.state.snapshot()['text_visible_steps']==0
    w.text_remember_position_check.setChecked(True)
    saved=w._selected_text_queue_item();assert saved['text_remember_position'] is True
    w._load_text_queue_item_into_editor(saved)
    assert w.text_remember_position_check.isChecked()
    w._clear_text_contents();assert w.text_remember_position_check.isChecked()


def test_plan_saves_preference_but_not_rehearsal_position(tmp_path):
    item=normalize_text_item(dict(text_body='Intro\n- One\n- Two',text_reveal='cue',text_remember_position=True,_runtime_text_visible_steps=2))
    original=copy.deepcopy(item);p=tmp_path/'rehearsal.chirho'
    save_service_plan(p,name='Rehearsal',queue=[item],app_version='test',media_library=None)
    restored=load_service_plan(p,media_library=None,restore_media=False)['queue'][0]
    assert restored['text_remember_position'] is True
    assert '_runtime_text_visible_steps' not in restored
    state=OutputState();state.show(restored);assert state.snapshot()['text_visible_steps']==0
    assert item==original
