"""Exercise production queue insertion paths without starting Qt or CEF."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))
NAMES = ['_queue_insert_index', '_add_prepared_at', '_add_prepared_before',
         '_add_prepared_beginning', '_add_prepared_next', 'add_hymn_next',
         'add_media_next', 'quick_add_next', '_sync_shared_queue_actions',
         '_replace_selected_queue_item', '_trace_queue_preview_event',
         '_reset_front_view_choice']
namespace = {'assign_new_occurrence_id': lambda item: item.update(occurrence_id='new'),
             'QMessageBox': SimpleNamespace(warning=lambda *args: None)}
nodes = [next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name) for name in NAMES]
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), namespace)


class QueueList:
    def __init__(self, row):
        self.row = row
        self.insertions = []

    def currentRow(self):
        return self.row

    def insertItem(self, row, label):
        self.insertions.append((row, label))

    def setCurrentRow(self, row):
        self.row = row


class Harness:
    for name in NAMES:
        locals()[name] = namespace[name]

    def __init__(self, role='hymn', row=1, active=2):
        self.role = role
        self.queue = [dict(reference=str(i), occurrence_id=str(i)) for i in range(3)]
        self.queue_list = QueueList(row)
        self.current_queue_index = active
        self.visual_indices = []
        self.saved = 0
        self.opening_consumed = 0
        self.i18n = SimpleNamespace(tr=lambda key, default, **kw: default.format(**kw))
        self.reference_search = SimpleNamespace(selectAll=lambda: None)

    def _active_selection_type(self): return self.role
    def _selected_hymn_queue_item(self): return dict(type='hymn', reference='new')
    def _selected_media_queue_item(self): return dict(type='media', reference='new')
    def _passage_from_reference(self): return dict(type='bible', reference='new', opening_passage=True)
    def _apply_front_scene_image_selection(self, item, role, *, insertion_index):
        self.visual_indices.append(insertion_index)
        item['scene_card_id'] = 'captured-card'
    def _snapshot_queue_background_visual_style(self, *args): pass
    def _schedule_queue_thumbnail(self, *args): pass
    def _queue_label(self, item): return item['reference']
    def _enforce_single_opening_passage(self, *args): pass
    def _consume_opening_passage_add_request(self, item): self.opening_consumed += 1
    def _refresh_queue_labels(self, **kw): pass
    def _save_session(self): self.saved += 1
    def statusBar(self): return SimpleNamespace(showMessage=lambda *args: None)


class QueueActionPositionsContract(unittest.TestCase):
    def test_update_availability_follows_queue_and_preserves_selection_failsafe(self):
        messages = []
        namespace['QMessageBox'].information = lambda *args: messages.append(args[-1])
        buttons = [SimpleNamespace(setEnabled=lambda value: None) for _ in range(2)]
        for button in buttons:
            button.setEnabled = lambda value, button=button: setattr(button, 'enabled', value)
        app = Harness(row=-1, active=-1)
        app.selection_update_button, app.selection_update_take_button = buttons
        app.selection_editing_label = SimpleNamespace(
            clear=lambda: None, setVisible=lambda value: None,
            setText=lambda value: None)
        app.queue = []
        app._sync_shared_queue_actions()
        self.assertEqual([button.enabled for button in buttons], [False, False])
        app.queue.append(dict(type='bible', reference='Hebrews 7:26'))
        app._sync_shared_queue_actions()
        self.assertEqual([button.enabled for button in buttons], [True, True])
        original = list(app.queue)
        for take_live in (False, True):
            app._replace_selected_queue_item(dict(type='bible', reference='Hebrews 8:1'),
                                             take_live=take_live)
        self.assertEqual(app.queue, original)
        self.assertEqual(messages, ['Select a queue item to update first.'] * 2)
        app.queue_list.row = 0
        app._sync_shared_queue_actions()
        self.assertTrue(all(button.enabled for button in buttons))
        app.queue.clear()
        app.queue_list.row = -1
        app._sync_shared_queue_actions()
        self.assertFalse(any(button.enabled for button in buttons))

    def test_selected_active_and_empty_anchor_rules(self):
        app = Harness(row=1, active=2)
        self.assertEqual(app._queue_insert_index('before'), 1)
        self.assertEqual(app._queue_insert_index('next'), 2)
        self.assertEqual(app._queue_insert_index('beginning'), 0)
        app.queue_list.row = -1
        self.assertEqual(app._queue_insert_index('before'), 2)
        self.assertEqual(app._queue_insert_index('next'), 3)
        app.current_queue_index = -1
        self.assertEqual(app._queue_insert_index('before'), 0)
        self.assertEqual(app._queue_insert_index('next'), 3)
        app.queue = []
        self.assertEqual(app._queue_insert_index('before'), 0)
        self.assertEqual(app._queue_insert_index('next'), 0)

    def test_before_beginning_next_all_roles_preserve_live_occurrence(self):
        for role in ('bible','hymn','media'):
            for action, index in [('_add_prepared_before',1),('_add_prepared_beginning',0),('_add_prepared_next',2)]:
                with self.subTest(role=role, action=action):
                    app = Harness(role)
                    live = app.queue[app.current_queue_index]
                    getattr(app, action)()
                    self.assertEqual(app.queue[index]['reference'], 'new')
                    self.assertIs(app.queue[app.current_queue_index], live)
                    self.assertEqual(app.queue_list.currentRow(), index)
                    self.assertEqual(app.visual_indices, [index])
                    self.assertEqual(app.queue[index]['occurrence_id'], 'new')
                    self.assertEqual(app.saved, 1)
                    self.assertEqual(app.opening_consumed, int(role == 'bible'))

    def test_empty_queue_inserts_without_creating_live_selection(self):
        for role in ('bible','hymn','media'):
            app = Harness(role, row=-1, active=-1); app.queue = []
            app._add_prepared_before()
            self.assertEqual(len(app.queue), 1)
            self.assertEqual(app.current_queue_index, -1)

    def test_three_row_layout(self):
        expected = {'selection_add_before_button':(1,0), 'selection_add_next_button':(1,1),
                    'selection_add_beginning_button':(2,0), 'selection_add_end_button':(2,1),
                    'selection_update_button':(3,0), 'selection_update_take_button':(3,1)}
        actual = {}
        for node in ast.walk(TREE):
            if not isinstance(node, ast.Call) or len(node.args) != 3: continue
            if not isinstance(node.func, ast.Attribute) or node.func.attr != 'addWidget': continue
            if not isinstance(node.func.value, ast.Name) or node.func.value.id != 'queue_layout': continue
            widget, row, col = node.args
            if isinstance(widget, ast.Attribute) and widget.attr in expected:
                actual[widget.attr] = (ast.literal_eval(row), ast.literal_eval(col))
        self.assertEqual(actual, expected)


if __name__ == '__main__': unittest.main()
