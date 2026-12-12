"""Check preview gain ordering independently of the live audio path."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

def methods(path, cls, names):
    tree = ast.parse((ROOT / path).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    body = [n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {'QSize': lambda *args: args}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
        name='Methods', bases=[], keywords=[], body=body, decorator_list=[])], type_ignores=[])), str(path), 'exec'), ns)
    return ns['Methods']

Panel = methods('chi_rho_studio/main_window.py', 'AppearancePreviewPanel',
    {'set_preview_audio_volume', 'set_preview_audio_enabled', '_ensure_preview'})

class VolumeTests(unittest.TestCase):
    def panel(self):
        p = Panel()
        p._preview_audio_volume = 50
        p._preview_audio_enabled = False
        p.preview = Mock()
        return p

    def test_enable_applies_remembered_gain_before_unmute(self):
        p = self.panel()
        p.set_preview_audio_volume(10)
        p.preview.reset_mock()
        p.set_preview_audio_enabled(True)
        self.assertEqual(p.preview.method_calls, [unittest.mock.call.set_audio_volume(10),
                                                  unittest.mock.call.set_audio_muted(False)])

    def test_changing_gain_does_not_enable_sound(self):
        p = self.panel()
        p.set_preview_audio_volume(10)
        p.preview.set_audio_volume.assert_called_once_with(10)
        p.preview.set_audio_muted.assert_not_called()
        self.assertFalse(p._preview_audio_enabled)

    def test_zero_and_bounds(self):
        p = self.panel()
        for value, expected in [(-10, 0), (0, 0), (10, 10), (200, 100)]:
            p.set_preview_audio_volume(value)
            self.assertEqual(p._preview_audio_volume, expected)

    def test_deferred_renderer_receives_gain_while_muted(self):
        p = self.panel()
        p.preview = None
        p.set_preview_audio_volume(10)
        p._preview_url = 'local-preview'
        p._server = SimpleNamespace(create_settings_preview_channel=lambda: 'token')
        host = Mock()
        p._cef_manager = SimpleNamespace(create_settings_preview_host=lambda *a, **k: host)
        p.preview_frame = object()
        p._preview_minimum_size = (1, 1)
        p._preview_maximum_size = (100, 100)
        p._preview_first_frame = Mock()
        p._preview_layout = Mock()
        p.schedule_update = Mock()
        p._ensure_preview()
        self.assertEqual(host.method_calls[:2], [unittest.mock.call.set_audio_volume(10),
                                                unittest.mock.call.set_audio_muted(True)])

try:
    from PySide6.QtCore import QSettings
except ImportError:
    QSettings = None

@unittest.skipIf(QSettings is None, 'PySide6 is unavailable')
class PreferenceTests(unittest.TestCase):
    def test_level_survives_settings_recreation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / 'preview_audio.ini')
            settings = QSettings(path, QSettings.Format.IniFormat)
            settings.setValue('media_preview/volume', 10)
            settings.sync()
            self.assertEqual(settings.status(), QSettings.Status.NoError)
            reopened = QSettings(path, QSettings.Format.IniFormat)
            self.assertEqual(int(reopened.value('media_preview/volume', 50)), 10)

if __name__ == '__main__':
    unittest.main()
