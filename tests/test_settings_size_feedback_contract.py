import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from chi_rho_studio.server import SceneHTTPServer, SceneRequestHandler, OutputServer
from chi_rho_studio.state import OutputState


class SettingsSizeFeedback(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.state = OutputState()
        self.httpd = SceneHTTPServer(('127.0.0.1', 0), SceneRequestHandler, root, root, root, root, self.state)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.output = OutputServer(root, root, root, root, self.state)
        self.output.httpd = self.httpd
        self.addCleanup(self.close)
        self.token = self.output.create_settings_preview_channel()
        self.output.set_settings_preview_state(self.token, {'revision': 5})

    def close(self):
        self.httpd.shutdown()
        self.thread.join(2)
        self.httpd.server_close()

    def post(self, payload, endpoint="settings-preview-card-size"):
        address = f'http://127.0.0.1:{self.httpd.server_address[1]}/api/{endpoint}'
        request = urllib.request.Request(address, data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'})
        try:
            response = urllib.request.urlopen(request, timeout=3)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def test_feedback_isolated_from_live_state_and_ready_revision(self):
        before = self.state.snapshot()
        status, result = self.post({'token': self.token, 'revision': 5, 'overflow': True})
        self.assertEqual(status, 200)
        self.assertTrue(result['current'])
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {'revision': 5, 'overflow': True})
        after = self.state.snapshot()
        before.pop('server_time', None)
        after.pop('server_time', None)
        self.assertEqual(after, before)
        self.assertEqual(self.output.settings_preview_ready_revision(self.token), -1)
        self.assertEqual(self.post({'token': self.token, 'revision': 5}, 'settings-preview-ready')[0], 200)
        self.assertEqual(self.output.settings_preview_ready_revision(self.token), 5)
        self.assertTrue(self.output.settings_preview_card_size_feedback(self.token)['overflow'])
        other = self.output.create_settings_preview_channel()
        self.assertEqual(self.output.settings_preview_card_size_feedback(other), {})

    def test_stale_results_cannot_restore_a_warning_after_page_change(self):
        self.post({'token': self.token, 'revision': 5, 'overflow': True})
        self.output.set_settings_preview_state(self.token, {'revision': 6})
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {})
        status, result = self.post({'token': self.token, 'revision': 5, 'overflow': True})
        self.assertEqual(status, 200)
        self.assertFalse(result['current'])
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {})
        self.post({'token': self.token, 'revision': 6, 'overflow': False})
        self.assertFalse(self.output.settings_preview_card_size_feedback(self.token)['overflow'])
        self.output.close_settings_preview_channel(self.token)
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {})
        self.assertEqual(self.post({'token': self.token, 'revision': 6, 'overflow': True})[0], 400)

    def test_calculated_height_is_validated_and_revision_scoped(self):
        payload = {'token': self.token, 'revision': 5, 'overflow': False, 'height': 56}
        self.assertEqual(self.post(payload)[0], 200)
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token)['height'], 56)
        for invalid in (True, 0, 101, 56.5, '56'):
            self.assertEqual(self.post({**payload, 'height': invalid})[0], 400)
        self.output.set_settings_preview_state(self.token, {'revision': 6})
        self.assertFalse(self.post(payload)[1]['current'])
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {})

    def test_calculated_width_is_validated_and_revision_scoped(self):
        payload = {'token': self.token, 'revision': 5, 'overflow': False, 'width': 64}
        self.assertEqual(self.post(payload)[0], 200)
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token)['width'], 64)
        for invalid in (True, 19, 101, 64.5, '64'):
            self.assertEqual(self.post({**payload, 'width': invalid})[0], 400)
        self.assertEqual(self.post({**payload, 'height': 70})[0], 400)
        self.output.set_settings_preview_state(self.token, {'revision': 6})
        self.assertFalse(self.post(payload)[1]['current'])
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {})

    def test_invalid_feedback_rejected(self):
        for payload in [
            {'token': 'unknown', 'revision': 5, 'overflow': True},
            {'token': self.token, 'revision': 5, 'overflow': 'true'},
            {'token': self.token, 'revision': -1, 'overflow': True},
            {'token': self.token, 'revision': True, 'overflow': True},
        ]:
            self.assertEqual(self.post(payload)[0], 400)
        self.assertEqual(self.output.settings_preview_card_size_feedback(self.token), {})


if __name__ == '__main__':
    unittest.main()
