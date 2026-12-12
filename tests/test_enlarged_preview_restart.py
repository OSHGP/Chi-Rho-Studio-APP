"""Exercise production preview lifecycle methods without starting CEF."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))


class Timer:
    pending = []

    @classmethod
    def singleShot(cls, delay, callback):
        cls.pending.append(callback)

    def stop(self):
        pass


class Signal:
    def connect(self, callback):
        self.callback = callback

    def disconnect(self, callback):
        self.callback = None

    def emit(self, *args):
        pass


class Host:
    def __init__(self):
        self.firstFrameReady = Signal()
        self.visible = False
        self.deleted = False

    def set_audio_volume(self, value): self.volume = value
    def set_audio_muted(self, value): self.muted = value
    def setMinimumSize(self, value): self.minimum = value
    def setMaximumSize(self, value): self.maximum = value
    def hide(self): self.visible = False
    def show(self): self.visible = True
    def deleteLater(self): self.deleted = True


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        Timer.pending = []
        self.created = []
        self.retired = []
        self.closed = []
        panel_ast = next(n for n in TREE.body if isinstance(n, ast.ClassDef)
                         and n.name == 'AppearancePreviewPanel')
        names = {'restart', 'shutdown', 'activate', '_ensure_preview',
                 '_preview_first_frame'}
        selected = [n for n in panel_ast.body if isinstance(n, ast.FunctionDef)
                    and n.name in names]
        cls = ast.ClassDef(name='Panel', bases=[], keywords=[], body=selected,
                           decorator_list=[])
        module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
        env = {'QTimer': Timer}
        exec(compile(module, str(SOURCE), 'exec'), env)
        p = self.panel = env['Panel']()
        p._preview_url = 'http://localhost/output'
        p._state_provider = lambda key: {'draft': True}
        p._preview_token = ''
        p.preview = None
        p._preview_load_scheduled = False
        p._preview_ready = False
        p._preview_audio_enabled = True
        p._preview_audio_volume = 17
        p._preview_minimum_size = (1, 1)
        p._preview_maximum_size = (9999, 9999)
        p._media_audio = True
        p.preview_frame = object()
        p._preview_placeholder = None
        p._preview_layout = SimpleNamespace(addWidget=lambda w: None,
                                            removeWidget=lambda w: None)
        p._preview_timer = p._size_warning_timer = p._typography_timer = p._duration_timer = Timer()
        p.typographyFeedback = Signal()
        p.durationFeedback = Signal()
        p.size_warning_label = Host()
        p.schedule_update = lambda: None
        p._server = SimpleNamespace(
            create_settings_preview_channel=lambda: 'token-' + str(len(self.created)),
            close_settings_preview_channel=self.closed.append)
        def create(token, **kwargs):
            self.assertTrue(kwargs['media_audio'])
            host = Host()
            self.created.append(host)
            return host
        p._cef_manager = SimpleNamespace(create_settings_preview_host=create,
                                         unregister_settings_preview_host=self.retired.append)
        p._ensure_preview()
        p._preview_first_frame()

    def drain(self):
        pending, Timer.pending = Timer.pending, []
        for callback in pending:
            callback()

    def test_restart_replaces_session_and_preserves_settings(self):
        p = self.panel
        old = p.preview
        provider = p._state_provider
        old_token = p._preview_token
        p.restart()
        self.assertEqual(self.retired, [old])
        self.assertTrue(old.deleted)
        self.assertTrue(old.muted)
        self.assertEqual(self.closed, [old_token])
        self.drain()
        self.assertIsNot(p.preview, old)
        self.assertIs(p._state_provider, provider)
        self.assertNotEqual(p._preview_token, old_token)
        self.assertEqual(p.preview.volume, 17)
        self.assertFalse(p.preview.muted)
        self.assertFalse(p.preview.visible)
        p.preview.firstFrameReady.callback()
        self.assertTrue(p.preview.visible)

    def test_close_before_queued_restart_cannot_reopen(self):
        p = self.panel
        p.restart()
        p.shutdown()
        self.drain()
        self.assertEqual(len(self.created), 1)
        self.assertIsNone(p.preview)
        self.assertEqual(p._preview_url, '')

    def test_restart_after_close_is_inert(self):
        self.panel.shutdown()
        self.panel.restart()
        self.drain()
        self.assertEqual(len(self.created), 1)

    def test_repeated_restart_creates_only_one_replacement(self):
        for _ in range(3):
            self.panel.restart()
        self.drain()
        self.assertEqual(len(self.created), 2)
        self.assertEqual(len(self.retired), 1)

    def test_muted_preview_stays_muted(self):
        self.panel._preview_audio_enabled = False
        self.panel.restart()
        self.drain()
        self.assertTrue(self.panel.preview.muted)

    def test_media_restart_uses_panel_restart(self):
        method = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef)
                      and n.name == '_restart_scene_preview')
        module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
        env = {}
        exec(compile(module, str(SOURCE), 'exec'), env)
        calls = []
        owner = SimpleNamespace(media={'kind': 'html'}, _preview_state_provider=object(),
            _clear_scene_repeatable_preview_focus=lambda: None,
            _refresh_scene_preview_controls=lambda: None,
            _shutdown_live_preview=lambda: calls.append('dock shutdown'),
            _build_live_preview=lambda: calls.append('dock build'),
            _detached_preview_dialog=object(),
            live_preview_panel=SimpleNamespace(hide=lambda: calls.append('dock hide')),
            _detached_preview_panel=SimpleNamespace(restart=lambda: calls.append('restart')))
        env['_restart_scene_preview'](owner)
        self.assertEqual(calls, ['dock shutdown', 'dock build', 'dock hide', 'restart'])


if __name__ == '__main__':
    unittest.main()
