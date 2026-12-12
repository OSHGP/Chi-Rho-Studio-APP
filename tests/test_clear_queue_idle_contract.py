"""Clear Queue discards live content and uses the shared configured Idle reset."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
tree = ast.parse(source.read_text(encoding='utf-8'))
names = {'clear_queue', '_clear_queue_contents', '_reset_live_outputs_to_idle'}
nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
ns = {'delete_queue_thumbnails': Mock(), 'QMessageBox': SimpleNamespace(information=Mock()),
      'queue_digest': Mock(return_value='empty-digest')}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)


def host(snapshot, items):
    h = Mock()
    h.queue = list(items)
    h.current_queue_index = 0 if items else -1
    h._is_guest_plan.return_value = False
    h._confirm_clear_queue.return_value = True
    h._clear_queue_contents.side_effect = lambda: ns['_clear_queue_contents'](h)
    h.state.snapshot.return_value = snapshot
    h.default_bible = 'test-bible'
    h.parallel_layout = 'stacked'
    h.idle_title = 'Welcome'
    h.idle_subtitle = 'Test church'
    h.idle_layout = 'center'
    h.idle_image_fit = 'contain'
    h.idle_show_title = True
    h.idle_show_subtitle = True
    h.obs_idle_scene = 'Idle'
    h._effective_idle_logo_url.return_value = '/logo.png'
    h.i18n.tr.side_effect = lambda key, fallback: fallback
    h._reset_live_outputs_to_idle.side_effect = lambda: ns['_reset_live_outputs_to_idle'](h)
    return h


class ClearQueueIdleTests(unittest.TestCase):
    def test_clear_discards_content_and_uses_configured_idle(self):
        for kind in ('bible', 'hymn', 'image', 'html', 'transparent_blank'):
            with self.subTest(kind=kind):
                h = host({'content_type': kind, 'media_kind': kind}, [{'type': kind}])
                ns['clear_queue'](h)
                self.assertEqual(h.queue, [])
                self.assertEqual(h.current_queue_index, -1)
                h.queue_list.clear.assert_called_once()
                h._refresh_front_scene_image_controls_for_queue_selection.assert_called_once_with(use_defaults=True)
                reset = h.state.show.call_args.args[0]
                self.assertEqual(reset['reference'], '')
                self.assertNotIn('media_url', reset)
                h.state.set_idle_config.assert_called_once_with(
                    'Welcome', 'Test church', '/logo.png', '', 'center', 'contain', True, True)
                h.state.set_idle.assert_called_once_with(True)
                h._switch_obs_scene.assert_called_once_with('Idle')
                h._set_blank_button.assert_called_once_with(False)
                h._set_transparent_button.assert_called_once_with(False)
                h._clear_quick_output_toggle.assert_called_once()
                h._save_session.assert_called_once()
                h._reconcile_detached_media.assert_called_once()

    def test_empty_queue_also_returns_to_idle(self):
        h = host({'content_type': 'hymn'}, [])
        ns['clear_queue'](h)
        h.state.set_idle.assert_called_once_with(True)

    def test_canceled_clear_preserves_live_video(self):
        h = host({'content_type': 'announcement', 'media_kind': 'video',
                  'video_url': '/playing.mp4'}, [{'type': 'announcement'}])
        h._confirm_clear_queue.return_value = False
        ns['clear_queue'](h)
        self.assertEqual(len(h.queue), 1)
        h.state.announcement_stop.assert_not_called()
        h._reset_live_outputs_to_idle.assert_not_called()
        h.state.show.assert_not_called()
        h._save_session.assert_not_called()

if __name__ == '__main__':
    unittest.main()
