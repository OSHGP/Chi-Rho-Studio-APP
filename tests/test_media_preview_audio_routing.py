"""Independent preview gain, capture mute, and retirement behavior."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

from test_presentation_audio_routing import Ingress, Worker, Device, Devices, Sink, NS

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT/'chi_rho_studio/cef_custom_html.py').read_text())
cls = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'CefSettingsPreviewHost')
names = {'set_audio_volume', 'set_audio_muted', '_release_audio', '_load_preview_after_mute'}
ns = {}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='Host', bases=[], keywords=[], body=[n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names],
    decorator_list=[])], type_ignores=[])), 'cef_custom_html.py', 'exec'), ns)
Host = ns['Host']

class Output:
    def __init__(self):
        self.ingress = Ingress()
        self.release_capture = Mock()
    @property
    def source(self): return self.ingress.config()[1]
    def select(self, source, identity=None, *, gain=None):
        self.ingress.select(source, identity, gain=gain)
    def set_gain(self, gain): self.ingress.set_gain(gain)

class PreviewRoutingTests(unittest.TestCase):
    def host(self, source='preview-1', output=None):
        h = Host()
        h._audio_output = output if output is not None else Output()
        h._audio_source = source
        h._preview_volume = 50
        h._preview_muted = True
        h._audio_released = False
        h._waiting_for_ready = True
        h._preview_url = 'preview-url'
        h.session = Mock()
        return h

    def test_enable_selects_source_with_remembered_gain_atomically(self):
        h = self.host()
        h.set_audio_volume(10)
        self.assertIsNone(h._audio_output.source)
        h.set_audio_muted(False)
        config = h._audio_output.ingress.config()
        self.assertEqual(config[1:4], ('preview-1', 'preview-1', 0.1))
        h.session.set_audio_muted.assert_called_once_with(True)
        h.session.set_audio_volume.assert_not_called()

    def test_ready_never_unmutes_chromium_when_pcm_is_captured(self):
        h = self.host()
        h.set_audio_muted(False)
        h._load_preview_after_mute('[CEF OSR] READY')
        h.session.send_command.assert_called_once_with('mute 1')
        h.session.show_url.assert_called_once_with('preview-url')

    def test_preview_gain_does_not_change_live_output(self):
        live, preview = Output(), Output()
        live.select('video', 'live', gain=0.7)
        h = self.host(output=preview)
        h.set_audio_volume(10)
        h.set_audio_muted(False)
        h.set_audio_volume(20)
        self.assertEqual(live.ingress.config()[1:4], ('video', 'live', 0.7))
        self.assertEqual(preview.ingress.config()[3], 0.2)

    def test_mute_drops_pending_preview_pcm(self):
        h = self.host()
        h.set_audio_muted(False)
        ingress = h._audio_output.ingress
        ingress.submit('preview-1', bytes(80))
        old_epoch = ingress.config()[0]
        h.set_audio_muted(True)
        config, chunks, jobs = ingress.take()
        self.assertIsNone(config[1])
        self.assertFalse(chunks)
        self.assertFalse(ingress.current(old_epoch))

    def test_old_window_cannot_mute_or_change_new_window(self):
        output = Output()
        old = self.host('old', output)
        new = self.host('new', output)
        old.set_audio_muted(False)
        new.set_audio_volume(10)
        new.set_audio_muted(False)
        old.set_audio_volume(100)
        old._release_audio()
        self.assertEqual(output.ingress.config()[1:4], ('new', 'new', 0.1))

    def test_release_is_idempotent_and_prevents_late_unmute(self):
        h = self.host()
        h.set_audio_muted(False)
        h._release_audio()
        h._release_audio()
        h.set_audio_muted(False)
        self.assertIsNone(h._audio_output.source)
        h._audio_output.release_capture.assert_called_once_with(h.session)

    def test_ordinary_settings_previews_keep_direct_mute_path(self):
        h = self.host()
        h._audio_output = None
        h.set_audio_volume(10)
        h.set_audio_muted(True)
        h.session.set_audio_volume.assert_called_once_with(10)
        h.session.set_audio_muted.assert_called_once_with(True)

    def test_retired_endpoint_removed_and_closed_on_worker(self):
        worker = Worker(Ingress())
        first = SimpleNamespace(token=b'first', close=Mock(), deleteLater=Mock())
        second = SimpleNamespace(token=b'second', close=Mock(), deleteLater=Mock())
        worker.endpoints = [first, second]
        worker.release_capture('first')
        worker.release_capture('first')
        self.assertEqual(worker.endpoints, [second])
        first.close.assert_called_once()
        first.deleteLater.assert_called_once()
        second.close.assert_not_called()

    def test_legacy_ingress_gain_policy_is_preserved(self):
        ingress = Ingress()
        ingress.select('video', 'item')
        ingress.set_gain(0.7)
        ingress.select('video', 'next')
        self.assertEqual(ingress.config()[3], 0.7)
        ingress.select('html', 'html')
        self.assertEqual(ingress.config()[3], 1.)

    def test_preview_and_presentation_workers_use_separate_sinks(self):
        Devices.outputs = [Device(b'front'), Device(b'back')]
        Devices.default = Devices.outputs[1]
        Sink.made, Sink.fail = [], False
        live, preview = Worker(Ingress()), Worker(Ingress())
        for worker in (live, preview): worker.deviceStatusChanged = Mock()
        live.set_device(b'back'.hex())
        preview.set_device(b'front'.hex())
        self.assertTrue(live.start())
        self.assertTrue(preview.start())
        self.assertIsNot(live.sink, preview.sink)
        self.assertEqual(live.sink.device.id(), b'back')
        self.assertEqual(preview.sink.device.id(), b'front')

if __name__ == '__main__': unittest.main()
