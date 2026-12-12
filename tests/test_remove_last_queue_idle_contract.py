"""Remove the last occurrence returns output to Idle; partial removal does not."""
import ast
from pathlib import Path
import unittest
from unittest.mock import Mock
from test_clear_queue_idle_contract import host as clear_queue_host

source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
tree = ast.parse(source.read_text(encoding='utf-8'))
node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
            and n.name == 'remove_queue_item')
ns = {'delete_occurrence_thumbnail': Mock()}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), ns)


def host(snapshot, items):
    window = clear_queue_host(snapshot, items)
    window._media_queue_editor_row = -1
    window._media_queue_editor_media_id = ''
    return window


class RemoveLastIdleTests(unittest.TestCase):
    def test_last_item_returns_to_configured_idle(self):
        for kind in ('bible', 'hymn', 'media', 'transparent_blank'):
            with self.subTest(kind=kind):
                h = host({'content_type': kind}, [{'type': kind}])
                h.queue_list.currentRow.return_value = 0
                ns['remove_queue_item'](h)
                self.assertEqual(h.queue, [])
                self.assertEqual(h.current_queue_index, -1)
                h.state.set_idle.assert_called_once_with(True)
                h._switch_obs_scene.assert_called_once_with('Idle')
                h._save_session.assert_called_once()
                h._reconcile_detached_media.assert_called_once()

    def test_remaining_queue_preserves_output(self):
        for row in (0, 1):
            h = host({'content_type': 'hymn'}, [{'type': 'hymn'}, {'type': 'bible'}])
            h.queue_list.currentRow.return_value = row
            ns['remove_queue_item'](h)
            self.assertEqual(len(h.queue), 1)
            h._reset_live_outputs_to_idle.assert_not_called()
            h.state.show.assert_not_called()
            h._save_session.assert_called_once()
            h._reconcile_detached_media.assert_called_once()

    def test_last_live_video_is_retired_before_removal_and_save(self):
        h = host({'content_type': 'announcement', 'media_kind': 'video',
                  'video_url': '/playing.mp4'}, [{'type': 'media'}])
        h.queue_list.currentRow.return_value = 0
        h.state.set_idle.side_effect = lambda _: h.state.announcement_stop.assert_called_once_with()

        class LiveQueue(list):
            def pop(self, index):
                h.state.announcement_stop.assert_called_once_with()
                h.state.set_idle.assert_called_once_with(True)
                return super().pop(index)

        h.queue = LiveQueue(h.queue)

        def save_empty_session():
            self.assertEqual(h.queue, [])
            self.assertEqual(h.current_queue_index, -1)
            h.queue_list.takeItem.assert_called_once_with(0)
            h._switch_obs_scene.assert_called_once_with('Idle')

        h._save_session.side_effect = save_empty_session
        ns['remove_queue_item'](h)
        self.assertEqual(h.queue, [])
        h._reset_live_outputs_to_idle.assert_called_once_with()
        h._save_session.assert_called_once_with()

    def test_invalid_selection_does_not_reset_output(self):
        h = host({'content_type': 'hymn'}, [{'type': 'hymn'}])
        h.queue_list.currentRow.return_value = -1
        ns['remove_queue_item'](h)
        self.assertEqual(len(h.queue), 1)
        h._reset_live_outputs_to_idle.assert_not_called()

if __name__ == '__main__':
    unittest.main()
