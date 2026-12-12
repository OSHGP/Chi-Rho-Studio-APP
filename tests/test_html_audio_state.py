import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('audio_state', Path(__file__).resolve().parents[1] / 'chi_rho_studio/html_audio_state.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class MediaStateTests(unittest.TestCase):
    def sample(self):
        return dict(index=0, kind='AUDIO', id='music', time=23.5, duration=80,
                    paused=False, ended=False, volume=.25, muted=False,
                    rate=1, loop=False, ready=4)

    def test_transport_envelope_and_empty_document(self):
        value = self.sample()
        self.assertEqual(module.normalized_media_state([value]), [value])
        self.assertEqual(module.normalized_media_state([]), [])

    def test_unbounded_or_invalid_samples_are_rejected(self):
        for field, value in [('time', float('nan')), ('volume', 2), ('rate', -1),
                             ('paused', 'false'), ('ready', True), ('duration', -1),
                             ('id', 'x' * 129), ('index', 7), ('kind', 'IFRAME')]:
            with self.subTest(field=field):
                sample = self.sample(); sample[field] = value
                self.assertIsNone(module.normalized_media_state([sample]))
        self.assertIsNone(module.normalized_media_state([self.sample()] * 9))

    def test_document_content_is_never_relayed(self):
        sample = self.sample()
        sample['source'] = 'private-file-name.mp3'
        sample['text'] = 'private document'
        self.assertNotIn('source', module.normalized_media_state([sample])[0])
        self.assertNotIn('text', module.normalized_media_state([sample])[0])


if __name__ == '__main__':
    unittest.main()
