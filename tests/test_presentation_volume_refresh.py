import unittest
from test_presentation_shared_audio import Output

class VolumeRefreshTests(unittest.TestCase):
    def test_html_refresh_does_not_raise_gain_to_full_volume(self):
        output=Output();output.select('html','same-item');output.set_gain(.3)
        output.submit('html',b'x'*80)
        sink=output.sink;changes=[]
        def volume(value): changes.append(value);sink.gain=value
        sink.setVolume=volume
        for _ in range(100):
            output.select('html','same-item');output.set_gain(.3)
        self.assertEqual(output.gain,.3)
        self.assertEqual(sink.gain,.3)
        self.assertEqual(changes,[])
        self.assertEqual(output.queued_bytes,80)

    def test_new_quick_volume_changes_gain_once(self):
        output=Output();output.select('html','item');output.submit('html',b'x'*80)
        changes=[];output.sink.setVolume=lambda value: changes.append(value)
        output.set_gain(.7);output.set_gain(.7)
        self.assertEqual(changes,[.7])

if __name__=='__main__': unittest.main()
