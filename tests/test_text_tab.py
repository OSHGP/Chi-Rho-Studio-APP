"""Real Qt Text editor and shared queue actions, without starting CEF."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow, QListWidget, QTabWidget, QWidget
from chi_rho_studio.main_window import MainWindow, SceneStyleEditor
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.template_manager import TemplateManager
from chi_rho_studio.scene_styles import normalize_scene_styles, DEFAULT_THEME_ASSIGNMENTS
from chi_rho_studio.theme_data import DEFAULT_THEMES
from chi_rho_studio.state import OutputState
from chi_rho_studio.service_plans import queue_digest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    # Build real widgets and use real MainWindow handlers, excluding unrelated
    # output processes, asynchronous thumbnail execution and session disk writes.
    w = MainWindow.__new__(MainWindow)
    QMainWindow.__init__(w)
    w.i18n = TranslationManager(ROOT/'locales', 'en-US')
    w.workspace = SimpleNamespace(paths=SimpleNamespace(thumbnails=tmp_path/'thumbs'))
    w.state = OutputState()
    w.template_manager = TemplateManager(tmp_path/'components', ROOT/'chi_rho_studio/component_packages/bundled')
    w.scene_styles = normalize_scene_styles(None)
    w.theme_assignments = dict(DEFAULT_THEME_ASSIGNMENTS)
    w.theme_profiles = dict(DEFAULT_THEMES)
    w.scroll_mode = 'continuous'; w.context_opacity = 35; w.parallel_layout = 'stacked'
    w.queue = []; w.current_queue_index = -1
    w.queue_list = QListWidget(w)
    w.selection_tabs = QTabWidget(w)
    for name in ('Bible', 'Hymns', 'Media'):
        w.selection_tabs.addTab(QWidget(), name)
    w.selection_tabs.addTab(w._text_tab(), 'Text')
    w.selection_tabs.setCurrentIndex(3)
    w._refresh_front_scene_image_controls('text')
    w._schedule_queue_thumbnail = lambda item: None
    w._cancel_queue_thumbnail_job = lambda item: None
    w._refresh_queue_labels = lambda *a, **kw: None
    w._save_session = lambda: None
    w._refresh_active_verse_label = lambda: None
    yield w
    w.deleteLater()


def fill(w, text='### Header\n1. First\n   - Child\n\n2. Second', mode='cue'):
    w.text_title_entry.setText('Sermon point')
    w.text_body_edit.setPlainText(text)
    w.text_reveal_combo.setCurrentIndex(w.text_reveal_combo.findData(mode))


def test_editor_add_update_preserves_live_output_and_occurrence(window):
    w = window;fill(w)
    w._add_prepared_next()
    assert w.queue[0]['type'] == 'text'
    assert w._queue_label(w.queue[0]) == '[Text] Sermon point'
    identity = w.queue[0]['queue_occurrence_id']
    w._render_queue_item_into_state(w.queue[0], w.state)
    w.state.step_text(1)
    before = w.state.snapshot()
    w.text_body_edit.setPlainText('### Edited\n1. New content')
    w._update_prepared_selection()
    assert w.queue[0]['queue_occurrence_id'] == identity
    assert w.queue[0]['text_body'].startswith('### Edited')
    assert w.state.snapshot()['text_rows'] == before['text_rows']
    w.text_body_edit.clear()
    w._load_text_queue_item_into_editor(w.queue[0])
    assert w.text_body_edit.toPlainText() == w.queue[0]['text_body']


def test_repeated_add_and_insert_keep_independent_occurrences(window):
    w=window;fill(w)
    w._add_prepared_end();w.current_queue_index=0
    w._add_prepared_at(0)
    assert w.current_queue_index==1
    assert w.queue[0]['queue_occurrence_id']!=w.queue[1]['queue_occurrence_id']
    assert w.queue[0]['text_body']==w.queue[1]['text_body']
    w.text_body_edit.setPlainText('Different')
    assert all(item['text_body']!='Different' for item in w.queue)


def test_rtl_editor_restore_and_visual_choices(window):
    w=window;fill(w,'### שלום\n1. שאלה\n   1. Luke 10:25')
    controls=w._front_scene_image_controls['text']
    card_index=controls['card'].findData('card:rounded_corner')
    if card_index>=0:controls['card'].setCurrentIndex(card_index)
    w._add_prepared_end()
    item=w.queue[0]
    w._load_text_queue_item_into_editor(item)
    assert not hasattr(w, 'text_direction_combo')
    assert w._text_direction_override == 'auto'
    assert w._front_scene_image_selections['text']['card']==controls['card'].currentData()
    w._render_queue_item_into_state(item,w.state)
    assert w.state.snapshot()['direction']=='rtl'
    assert w.state.snapshot()['content_type']=='text'


def test_navigation_return_and_thumbnail_do_not_dirty_plan(window):
    w=window;fill(w);w.text_remember_position_check.setChecked(True);w._add_prepared_end()
    item=w.queue[0];w._render_queue_item_into_state(item,w.state)
    before=queue_digest(w.queue)
    w.navigate_output(1)
    assert item['_runtime_text_visible_steps']==1
    assert queue_digest(w.queue)==before
    w.state.show(dict(type='bible',verses=[]))
    w._render_queue_item_into_state(item,w.state)
    assert w.state.snapshot()['text_visible_steps']==1
    thumbnail=w._queue_thumbnail_renderer_state(item)
    assert thumbnail['text_visible_steps']==thumbnail['text_step_count']
    assert w.state.snapshot()['text_visible_steps']==1
    w.navigate_to_top()
    assert w.state.snapshot()['text_visible_steps']==0


def test_text_appearance_editor_has_independent_defaults(window):
    w=window
    editor=SceneStyleEditor('text',w.scene_styles['text'],w.template_manager,w.i18n,
                            embedded_preview=False,preview_theme=DEFAULT_THEMES['sanctuary'])
    values=editor.values()
    assert values['card_position']=='center'
    assert values['content_anchor']=='center'
    assert editor.card_size_combo.findData('auto_height')==-1
    editor.font_size_spin.setValue(44)
    assert editor.values()['font_size']==44
    editor.deleteLater()


def test_editing_text_does_not_inherit_outgoing_reveal_progress(window):
    w=window;fill(w);w._add_prepared_end()
    w._render_queue_item_into_state(w.queue[0],w.state)
    w.state.step_text(1)
    w.text_body_edit.setPlainText('### Replacement\n1. Different')
    w._update_prepared_selection()
    w._remember_text_progress()
    assert '_runtime_text_visible_steps' not in w.queue[0]
    w._render_queue_item_into_state(w.queue[0],w.state)
    assert w.state.snapshot()['text_visible_steps']==0


def test_separate_formatting_and_reveal_info_without_editor_hover_duplicate(window):
    from chi_rho_studio.main_window import _InfoToolButton
    w = window
    editor_tab = w.selection_tabs.widget(3)
    buttons = editor_tab.findChildren(_InfoToolButton)
    assert any(button.toolTip() for button in buttons)
    assert not w.text_body_edit.toolTip()
    assert any(button.accessibleDescription() == w.i18n.tr("text.help", "") for button in buttons)
    assert any(button.accessibleDescription() == w.i18n.tr("text.reveal_help", "") for button in buttons)


def test_title_and_body_alignment_roundtrip_without_changing_live_output(window):
    w = window
    fill(w)
    assert not w.text_title_alignment_combo.isEnabled()
    w.text_show_title_check.setChecked(True)
    assert w.text_title_alignment_combo.isEnabled()
    w.text_title_alignment_combo.setCurrentIndex(w.text_title_alignment_combo.findData('right'))
    w.text_alignment_combo.setCurrentIndex(w.text_alignment_combo.findData('left'))
    w._add_prepared_end()
    w._render_queue_item_into_state(w.queue[0], w.state)
    shown = w.state.snapshot()
    assert shown['text_show_title'] is True
    assert shown['text_title_alignment'] == 'right'
    assert shown['text_alignment'] == 'left'
    w.text_show_title_check.setChecked(False)
    w._load_text_queue_item_into_editor(w.queue[0])
    assert w.text_show_title_check.isChecked()
    assert w.text_title_alignment_combo.currentData() == 'right'


def test_visual_editor_formatting_is_saved_as_portable_text(window):
    from PySide6.QtGui import QTextCursor
    w = window
    fill(w, 'First second')
    cursor = w.text_body_edit.textCursor()
    cursor.setPosition(6)
    cursor.setPosition(12, QTextCursor.MoveMode.KeepAnchor)
    w.text_body_edit.setTextCursor(cursor)
    w.text_body_edit.format_selection('bold')
    assert w.text_body_edit.displayedText() == 'First second'
    w._add_prepared_end()
    assert w.queue[0]['text_body'] == 'First **second**'
    w._load_text_queue_item_into_editor(w.queue[0])
    assert w.text_body_edit.displayedText() == 'First second'



def test_clear_contents_preserves_queue_live_output_and_formatting(window):
    import copy
    w = window
    fill(w)
    w.text_show_title_check.setChecked(True)
    w.text_alignment_combo.setCurrentIndex(w.text_alignment_combo.findData('right'))
    w._add_prepared_end()
    w._render_queue_item_into_state(w.queue[0], w.state)
    queued = copy.deepcopy(w.queue)
    live = w.state.snapshot()
    visuals = copy.deepcopy(w._front_scene_image_selections)
    assert w.text_clear_button.isEnabled()
    w.text_clear_button.click()
    assert w.text_title_entry.text() == ''
    assert w.text_body_edit.toPlainText() == ''
    assert not w.text_clear_button.isEnabled()
    assert w.text_show_title_check.isChecked()
    assert w.text_alignment_combo.currentData() == 'right'
    assert w.text_reveal_combo.currentData() == 'cue'
    assert w._front_scene_image_selections == visuals
    assert w.queue == queued
    assert w.state.snapshot()['text_rows'] == live['text_rows']


def test_legacy_direction_survives_update_but_clear_resets_new_content(window):
    w = window
    fill(w, 'Text')
    w._add_prepared_end()
    w.queue[0]['text_direction'] = 'rtl'
    w._load_text_queue_item_into_editor(w.queue[0])
    assert w._selected_text_queue_item()['text_direction'] == 'rtl'
    w._update_prepared_selection()
    assert w.queue[0]['text_direction'] == 'rtl'
    w._clear_text_contents()
    w.text_body_edit.setPlainText('New item')
    assert w._selected_text_queue_item()['text_direction'] == 'auto'
    assert w.queue[0]['text_direction'] == 'rtl'


def test_format_markers_without_content_cannot_be_queued(window):
    from PySide6.QtTest import QTest
    w = window
    QTest.keyClicks(w.text_body_edit, '# * ')
    with pytest.raises(ValueError):
        w._selected_text_queue_item()
    QTest.keyClicks(w.text_body_edit, 'Point')
    assert w._selected_text_queue_item()['text_body'] == '* Point'


def test_text_anchor_round_trip_and_clear_keeps_options(window):
    w = window
    assert w.text_alignment_combo.currentData() == "center"
    assert w.text_anchor_combo.currentData() == "default"
    w.text_body_edit.setPlainText("Closing")
    w.text_anchor_combo.setCurrentIndex(w.text_anchor_combo.findData("bottom"))
    item = w._selected_text_queue_item()
    assert item["text_content_anchor"] == "bottom"
    w._clear_text_contents()
    assert w.text_anchor_combo.currentData() == "bottom"
    assert w.text_clear_button.statusTip() == w.i18n.tr("text.clear_contents_help", "")
    assert not w.text_clear_button.toolTip()
