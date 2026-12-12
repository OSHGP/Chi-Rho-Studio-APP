"""Text authoring, shared reveal transport and portable plan behavior."""
import copy
import json
from pathlib import Path
from unittest.mock import patch

from chi_rho_studio.text_items import normalize_text_item, parse_text, text_direction
from chi_rho_studio.state import OutputState
from chi_rho_studio.service_plans import save_service_plan, load_service_plan, queue_digest

BODY = '### The Good Samaritan\n\n1. The question\n   1. *State the Question*\n2. The parable\n\n\n*Some note*'


def item(**values):
    return normalize_text_item(dict(text_body=BODY, text_reveal='cue', queue_occurrence_id='occurrence', **values))


def test_nested_points_share_a_reveal_and_blank_lines_remain():
    rows, steps = parse_text(BODY)
    assert steps == 3
    assert rows[0]['step'] == 0
    assert rows[2]['step'] == rows[3]['step'] == 1
    assert rows[3]['tokens'][0] == dict(text='State the Question', style='em')
    assert [r['kind'] for r in rows[5:7]] == ['blank', 'blank']
    assert rows[-1]['step'] == 3


def test_html_and_markdown_links_remain_literal():
    rows, _ = parse_text('<script>alert(1)</script>\n[link](https://example.com)\n![image](x)')
    assert rows[0]['tokens'][0]['text'] == '<script>alert(1)</script>'
    assert rows[1]['tokens'][0]['text'] == '[link](https://example.com)'
    assert all(r['tokens'][0]['style'] == 'plain' for r in rows)


def test_rtl_uses_content_independently_of_interface():
    assert text_direction('### השומרוני הטוב\n1. Luke 10:25') == 'rtl'
    assert text_direction('### السامري الصالح\n1. Luke 10:25') == 'rtl'
    assert text_direction('### The Good Samaritan\nשלום') == 'ltr'
    state = OutputState()
    state.show(normalize_text_item(dict(text_body='### שלום\n1. Luke 10:25')))
    assert state.snapshot()['direction'] == 'rtl'
    state.show(normalize_text_item(dict(text_body='### שלום', text_direction='ltr')))
    assert state.snapshot()['direction'] == 'ltr'


def test_manual_reveal_boundaries_restart_and_revision():
    state = OutputState()
    state.show(item())
    original = state.snapshot()
    for expected in (1, 2, 3):
        assert state.step_text(1)
        assert state.snapshot()['text_visible_steps'] == expected
    assert not state.step_text(1)
    assert state.snapshot()['content_revision'] == original['content_revision']
    assert state.snapshot()['revision'] > original['revision']
    assert state.step_text(-1)
    assert state.snapshot()['text_visible_steps'] == 2
    assert state.return_to_navigation_home()
    assert state.snapshot()['text_visible_steps'] == 0
    assert not state.step_text(-1)
    assert state.step_verse(1)
    assert state.snapshot()['text_visible_steps'] == 1
    assert state.step_continuous_focus(1)
    assert state.snapshot()['text_visible_steps'] == 2


def test_automatic_clock_late_join_pause_and_completion():
    with patch('chi_rho_studio.state.time.monotonic', return_value=100) as clock:
        state = OutputState()
        data = item(); data.update(text_reveal='automatic', text_interval=2)
        state.show(data)
        clock.return_value = 104.1
        first = state.snapshot()
        assert first['text_visible_steps'] == 2
        assert state.snapshot()['text_visible_steps'] == 2  # another output sees the same cue
        state.set_idle(True)
        clock.return_value = 200
        state.set_idle(False)
        assert state.snapshot()['text_visible_steps'] == 2
        clock.return_value = 202
        assert state.snapshot()['text_visible_steps'] == 3
        clock.return_value = 999
        assert state.snapshot()['text_visible_steps'] == 3
        assert not state.step_text(1)
        state.restart_text()
        assert state.snapshot()['text_visible_steps'] == 0
        assert state.snapshot()['content_revision'] == first['content_revision'] + 2  # Idle / back only


def test_return_progress_and_all_at_once():
    state = OutputState()
    data = item(text_remember_position=True);data['_runtime_text_visible_steps'] = 2
    state.show(data)
    assert state.snapshot()['text_visible_steps'] == 2
    state.show(dict(type='bible', verses=[]))
    assert 'text_rows' not in state.snapshot()
    data['text_reveal'] = 'all'
    state.show(data)
    assert state.snapshot()['text_visible_steps'] == 3
    assert not state.step_text(-1)


def test_text_plan_roundtrip_and_guest_read_leave_host_unchanged(tmp_path):
    queued = item()
    queued.update(scene_card_id='simple_frame', scene_background_id='gradient')
    before = queue_digest([queued])
    queued['_runtime_text_visible_steps'] = 2
    assert queue_digest([queued]) == before
    original = copy.deepcopy(queued)
    path = tmp_path/'text.chirho'
    save_service_plan(path, name='Text service', queue=[queued], app_version='test',
                      media_library=None, owner_workspace_id='guest-church')
    loaded = load_service_plan(path, media_library=None, restore_media=False)
    restored = loaded['queue'][0]
    assert restored['text_body'] == BODY
    assert restored['scene_card_id'] == 'simple_frame'
    assert restored['scene_background_id'] == 'gradient'
    assert '_runtime_text_visible_steps' not in restored
    assert queued == original
    assert queue_digest([restored]) == before


def test_clone_is_independent():
    state = OutputState();state.show(item());state.step_text(1)
    clone = state.clone();clone.step_text(1)
    assert clone.snapshot()['text_visible_steps'] == 2
    assert state.snapshot()['text_visible_steps'] == 1


def test_locale_text_keys_and_placeholders_match():
    root = Path(__file__).resolve().parents[1]
    en = json.loads((root/'locales/en-US.json').read_text())['text']
    ru = json.loads((root/'locales/ru-RU.json').read_text())['text']
    assert en.keys() == ru.keys()
    for key in en:
        import re
        assert set(re.findall(r'\{\w+\}', en[key])) == set(re.findall(r'\{\w+\}', ru[key]))


def test_unmatched_formatting_stays_literal_and_invalid_timing_is_bounded():
    from chi_rho_studio.text_items import inline_tokens
    assert inline_tokens('*') == [dict(text='*', style='plain')]
    assert inline_tokens('**') == [dict(text='**', style='plain')]
    assert normalize_text_item(dict(text_interval=float('nan')))['text_interval'] == 5
    assert normalize_text_item(dict(text_interval=float('inf')))['text_interval'] == 5
    assert normalize_text_item(dict(text_interval=-5))['text_interval'] == 0.5
