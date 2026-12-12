"""Exercise actual divider dispatch and persistence without CEF startup."""
import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

from chi_rho_studio.control_reminders import set_control_reminder
from chi_rho_studio.main_window import MainWindow

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
NAMES = ['_playable_queue_index', '_add_queue_divider', 'take_next', 'previous_item',
         'show_selected_queue_item', '_next_queue_reference', '_show_item',
         '_load_queue_item_into_editor', '_schedule_queue_thumbnail',
         '_enqueue_queue_thumbnail', '_apply_opened_service_plan_output',
         '_sync_shared_queue_actions', '_reorder_queue_row', '_apply_startup_output',
         '_refresh_queue_divider_editor']
ns = {'assign_new_occurrence_id': lambda item: item.update(occurrence_id='divider-id'),
      'QListWidgetItem': lambda text: text,
      'set_control_reminder': set_control_reminder}
exec(compile(ast.Module(body=[next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name) for name in NAMES], type_ignores=[]), 'production', 'exec'), ns)

class Host:
    for name in NAMES:
        locals()[name] = ns[name]
    _clear_bible_queue_repair = MainWindow._clear_bible_queue_repair
    _queue_repair_row = MainWindow._queue_repair_row
    _allow_saved_queue_take = MainWindow._allow_saved_queue_take
    _saved_queue_media_issue = MainWindow._saved_queue_media_issue
    _take_automatic_queue_row = MainWindow._take_automatic_queue_row

    def __init__(self, queue, current=-1):
        self.queue = copy.deepcopy(queue)
        self.current_queue_index = current
        self.queue_list = Mock()
        self.queue_list.currentRow.return_value = 0
        self.state = Mock()
        self.state.is_idle.return_value = False
        self.i18n = SimpleNamespace(tr=lambda key, default, **kw: default.format(**kw))
        self.statusBar = Mock(return_value=Mock())
        self._cancel_quick_recall_for_manual_queue_take = Mock()
        self._refresh_local_html_preload = Mock()
        self._refresh_queue_labels = Mock()
        self._save_session = Mock()
        self._set_idle_button = Mock()
        self._toggle_idle = Mock()
        self._queue_label = lambda item: item['reference']

D = dict(type='divider', reference='Worship')
H = dict(type='hymn', reference='Hymn')
B = dict(type='bible', reference='Passage')

class DividerContract(unittest.TestCase):
    def test_navigation_skips_multiple_leading_and_trailing_dividers(self):
        host = Host([D, D, H, D, B, D])
        host._show_item = Mock()
        host.take_next()
        self.assertEqual(host.current_queue_index, 2)
        self.assertEqual(host._next_queue_reference(), 'Passage')
        host.take_next()
        self.assertEqual(host.current_queue_index, 4)
        host.take_next()
        self.assertEqual(host.current_queue_index, 4)
        host.previous_item()
        self.assertEqual(host.current_queue_index, 2)
        host.previous_item()
        self.assertEqual(host.current_queue_index, 2)
        self.assertEqual(host._show_item.call_count, 3)

    def test_divider_only_queue_does_not_leave_idle(self):
        host = Host([D, D])
        host.state.is_idle.return_value = True
        host.take_next()
        host.state.set_idle.assert_not_called()
        self.assertEqual(host.current_queue_index, -1)
        self.assertEqual(host._next_queue_reference(), '')

    def test_selected_divider_and_direct_dispatch_have_no_output_side_effects(self):
        host = Host([D, H], current=1)
        host._bible_queue_repair_item = B
        host.bible_queue_repair_notice = Mock()
        host.show_selected_queue_item()
        self.assertEqual(host.current_queue_index, 1)
        host._cancel_quick_recall_for_manual_queue_take.assert_not_called()
        host._show_item(D)
        host._load_queue_item_into_editor(D)
        host._schedule_queue_thumbnail(D)
        host._enqueue_queue_thumbnail(D)
        self.assertIsNone(host._bible_queue_repair_item)
        host.bible_queue_repair_notice.hide.assert_called_once_with()
        self.assertEqual(host.state.mock_calls, [])
        host._save_session.assert_not_called()

    def test_insertion_preserves_live_occurrence_and_saves_name(self):
        host = Host([H, B], current=1)
        host.queue_divider_name = Mock()
        host.queue_divider_button = Mock()
        host.queue_divider_name.text.return_value = '  Message  '
        host.queue_list.currentRow.return_value = 1
        host._add_queue_divider()
        self.assertEqual(host.current_queue_index, 2)
        self.assertEqual(host.queue[1], dict(type='divider', reference='Message', occurrence_id='divider-id'))
        host._save_session.assert_called_once()

    def test_blank_name_is_not_inserted(self):
        host = Host([H])
        host.queue_divider_name = Mock()
        host.queue_divider_button = Mock()
        host.queue_divider_name.text.return_value = '  '
        host._add_queue_divider()
        self.assertEqual(host.queue, [H])
        host._save_session.assert_not_called()

    def test_open_service_starts_with_first_playable_row(self):
        host = Host([D, D, H])
        host._show_item = Mock()
        host._apply_opened_service_plan_output()
        self.assertEqual(host.current_queue_index, 2)
        host._show_item.assert_called_once_with(H)
        host = Host([D])
        host._apply_opened_service_plan_output()
        host._toggle_idle.assert_called_once_with(True)

    def test_selected_divider_disables_content_update_actions(self):
        host = Host([D, H])
        host.selection_update_button = Mock()
        host.selection_update_take_button = Mock()
        host.selection_editing_label = Mock()
        host._sync_shared_queue_actions(0)
        host.selection_update_button.setEnabled.assert_called_with(False)
        host.selection_update_take_button.setEnabled.assert_called_with(False)
        host._sync_shared_queue_actions(1)
        host.selection_update_button.setEnabled.assert_called_with(True)

    def test_reorder_divider_preserves_live_occurrence(self):
        host = Host([D, H, B], current=1)
        live = host.queue[1]
        host._reorder_queue_row(0, 3)
        self.assertIs(host.queue[host.current_queue_index], live)
        self.assertEqual(host.queue[-1]['type'], 'divider')
        host._save_session.assert_called_once()

    def test_startup_skips_dividers_and_divider_only_restores_idle(self):
        for queue, expected in [([D, H], 1), ([D], -1)]:
            host = Host(queue)
            host.startup_mode = 'restore_last'
            host._show_item = Mock()
            host._apply_startup_output()
            self.assertEqual(host.current_queue_index, expected)
            if expected >= 0:
                host._show_item.assert_called_once_with(H)
            else:
                host._show_item.assert_not_called()
                host._toggle_idle.assert_called_once_with(True)

    def test_update_button_initialization_before_queue_list_exists(self):
        method = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == '_selection_panel')
        # Execute the real construction block between the last signal hookup
        # and grid placement. No selected row or queue list exists at this point.
        start = next(i for i, n in enumerate(method.body) if isinstance(n, ast.Expr)
                     and 'selection_update_take_button.clicked.connect' in ast.unparse(n)) + 1
        end = next(i for i in range(start, len(method.body))
                   if 'queue_layout.addWidget' in ast.unparse(method.body[i]))
        block = ast.Module(body=method.body[start:end], type_ignores=[])
        for queue in [[], [H], [D, H]]:
            host = SimpleNamespace(queue=queue, selection_update_button=Mock(),
                                   selection_update_take_button=Mock())
            exec(compile(block, 'selection_panel_initialization', 'exec'), {'self': host})
            host.selection_update_button.setEnabled.assert_called_once_with(bool(queue))
            host.selection_update_take_button.setEnabled.assert_called_once_with(bool(queue))

    def test_selecting_divider_loads_name_and_leaving_clears_editor(self):
        host = Host([D, H])
        host.queue_divider_name = Mock()
        host.queue_divider_button = Mock()
        host._refresh_queue_divider_editor(0)
        host.queue_divider_name.setText.assert_called_with('Worship')
        host.queue_divider_button.setText.assert_called_with('Update Divider')
        host.queue_divider_button.setStatusTip.assert_called_with('Update selected divider')
        for row in [1, -1]:
            host._refresh_queue_divider_editor(row)
            host.queue_divider_name.setText.assert_called_with('')
            host.queue_divider_button.setText.assert_called_with('Add Divider')
            host.queue_divider_button.setStatusTip.assert_called_with('Add a section divider to the queue')

    def test_updating_name_preserves_identity_position_and_live_output(self):
        host = Host([dict(D, occurrence_id='original'), H], current=1)
        host.queue_divider_name = Mock()
        host.queue_divider_button = Mock()
        host.queue_divider_name.text.return_value = '  Worship / Opening  '
        item = host.queue[0]
        host._add_queue_divider()
        self.assertEqual(len(host.queue), 2)
        self.assertIs(host.queue[0], item)
        self.assertEqual(item['occurrence_id'], 'original')
        self.assertEqual(item['reference'], 'Worship / Opening')
        self.assertEqual(host.current_queue_index, 1)
        host._save_session.assert_called_once()
        host._refresh_local_html_preload.assert_not_called()
        host.queue_list.insertItem.assert_not_called()

    def test_service_plan_queue_serialization_preserves_dividers(self):
        tree = ast.parse((ROOT / 'chi_rho_studio/service_plans.py').read_text())
        node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_queue_without_runtime_state')
        namespace = {'copy': copy}
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'service_plans', 'exec'), namespace)
        queue = [dict(D, occurrence_id='a'), H, dict(D, reference='Closing', occurrence_id='b')]
        saved = namespace['_queue_without_runtime_state'](queue)
        self.assertEqual(json.loads(json.dumps(saved)), queue)
        self.assertIsNot(saved[0], queue[0])

if __name__ == '__main__': unittest.main()
