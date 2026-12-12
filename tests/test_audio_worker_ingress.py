"""Exercise concurrency, stale-copy rejection and bounded overload recovery."""
import sys
from pathlib import Path
import threading
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'chi_rho_studio'))
from audio_ingress import AudioIngress, BUDGET

class IngressTests(unittest.TestCase):
    def setUp(self):
        self.q = AudioIngress()
        self.q.select('video', 'a')

    def test_stale_copy_after_seek_or_take_is_rejected(self):
        for change in (lambda: self.q.flush('video'), lambda: self.q.select('video','b')):
            epoch = self.q.config()[0]
            change()
            self.assertFalse(self.q.submit('video', b'x'*80, epoch=epoch))
            self.assertEqual(self.q.take()[1], [])

    def test_wrong_source_cannot_flush_owner(self):
        epoch = self.q.config()[0]
        self.q.flush('html')
        self.assertEqual(self.q.config()[0], epoch)
        self.assertFalse(self.q.submit('html', b'x'*80))

    def test_overload_discards_old_audio_instead_of_growing(self):
        for i in range(100):
            self.q.submit('video', bytes([i])*8000)
            self.assertLessEqual(self.q.bytes, BUDGET)
        config,chunks,_ = self.q.take()
        self.assertTrue(all(x[0] == config[0] for x in chunks))
        self.assertEqual(chunks[-1][1], bytes([99])*8000)

    def test_gain_does_not_flush_or_resurrect_closed_audio(self):
        self.q.submit('video', b'x'*80)
        self.q.set_gain(0)
        self.assertEqual(len(self.q.take()[1]), 1)
        self.q.close()
        self.assertFalse(self.q.submit('video', b'x'*80))
        self.assertFalse(self.q.current(self.q.config()[0]))

    def test_decoder_can_submit_while_ui_waits(self):
        done = threading.Event()
        def decode():
            for _ in range(20): self.q.submit('video', b'x'*800)
            done.set()
        thread = threading.Thread(target=decode)
        thread.start()
        self.assertTrue(done.wait(1))
        thread.join()
        self.assertEqual(sum(len(p) for _,p,_ in self.q.take()[1]),16000)

    def test_drain_race_invalidates_detached_chunks(self):
        self.q.submit('video', b'x'*80)
        config,chunks,_=self.q.take()
        self.q.select('html','new')
        self.assertFalse(self.q.current(config[0]))
        self.assertFalse(self.q.current(chunks[0][0]))

    def test_invalid_frame_sizes_never_enter_mailbox(self):
        for size in (0,3,BUDGET+8):
            with self.assertRaises(ValueError): self.q.submit('video', b'x'*size)

if __name__ == '__main__': unittest.main()
