"""Bible sizing yields to Qt, cancels obsolete work and retains exact ranking."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import tempfile
from contextlib import closing
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication
from chi_rho_studio.database import BibleDatabase
import chi_rho_studio.card_sizing as sizing

app = QApplication.instance() or QApplication([])

class Owner(QObject):
    def __init__(self):
        super().__init__()
        self.notifications = 0
    def ready(self):
        self.notifications += 1

class BibleSizingResponsiveness(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = BibleDatabase(Path(self.temp.name) / 'bibles.sqlite')
        with closing(self.database.connect()) as db, db:
            db.execute("INSERT INTO translations (id, abbreviation, name) VALUES (1, 'TEST', 'Test')")
            db.executemany("INSERT INTO verses (translation_id, book_code, book_name, book_order, chapter, verse, verse_label, text, source_position) VALUES (1, 'MAT', 'Matthew', 40, 1, ?, ?, ?, ?)",
                           [(n, str(n), ('word ' * (10 + n % 100)).strip(), n) for n in range(1, 2501)])
        self.keeper = self.database.connect()
        self.keeper.execute("SELECT count(*) FROM verses").fetchone()
        self.addCleanup(self.keeper.close)
        self.owner = Owner()
        self.style = {'card_size': 'auto_height', 'card_width': 82, 'font_size': 50, 'line_spacing': 132}
        self.theme = {'font_family': 'Sans Serif'}
        sizing._SAMPLE_CACHE.clear()
        if sizing._BIBLE_SIZER is not None:
            for job in sizing._BIBLE_SIZER.jobs.values(): job['scan'].close()
            sizing._BIBLE_SIZER.jobs.clear()
            sizing._BIBLE_SIZER.timer.stop()
        self.addCleanup(self.stop)
    def stop(self):
        if sizing._BIBLE_SIZER is not None:
            sizing._BIBLE_SIZER.cancel(self.owner, 'ready')
    def request(self):
        return sizing.library_card_sizing_sample((self.database,), 'bible', self.style, self.theme,
                                                 owner=self.owner, ready_method='ready')
    def drain(self):
        deadline = time.monotonic() + 15
        while sizing._BIBLE_SIZER.jobs and time.monotonic() < deadline:
            app.processEvents()
        self.assertFalse(sizing._BIBLE_SIZER.jobs)
    def test_request_returns_before_scan_and_qt_heartbeat_runs_during_exact_scan(self):
        with patch.object(self.database, 'connect', side_effect=AssertionError('blocking database scan')):
            self.assertTrue(self.request()['pending'])
        beats = []
        timer = QTimer()
        timer.setInterval(0)
        timer.timeout.connect(lambda: beats.append(self.owner.notifications))
        timer.start()
        self.drain()
        timer.stop()
        self.assertGreater(len(beats), 2)
        self.assertIn(0, beats)
        self.assertEqual(self.owner.notifications, 1)
        actual = self.request()
        sizing._SAMPLE_CACHE.clear()
        expected = sizing.library_card_sizing_sample((self.database,), 'bible', self.style, self.theme)
        self.assertEqual(actual, expected)
        self.assertNotIn('pending', actual)
    def test_superseded_width_and_leaving_auto_height_cancel_work(self):
        self.request()
        self.style['card_width'] = 30
        self.request()
        self.assertEqual(len(sizing._BIBLE_SIZER.jobs), 1)
        self.style['card_size'] = 'custom'
        self.assertEqual(self.request(), {})
        self.assertFalse(sizing._BIBLE_SIZER.jobs)
        self.assertFalse(sizing._BIBLE_SIZER.timer.isActive())
        self.assertEqual(self.owner.notifications, 0)
    def test_playback_and_settings_signature_requests_do_not_cancel_each_other(self):
        for slot, width in [('playback', 30), ('settings_signature', 82)]:
            sizing.library_card_sizing_sample((self.database,), 'bible', {**self.style, 'card_width': width}, self.theme,
                                             owner=self.owner, ready_method='ready', request_slot=slot)
        self.assertEqual(len(sizing._BIBLE_SIZER.jobs), 2)
        self.drain()
        self.assertEqual(self.owner.notifications, 2)

    def test_width_calculation_yields_and_mode_switch_cancels_old_job(self):
        self.request()
        self.style.update(card_size='auto_width', card_height=60)
        with patch.object(self.database, 'connect', side_effect=AssertionError('blocking width scan')):
            self.assertTrue(self.request()['pending'])
        self.assertEqual(len(sizing._BIBLE_SIZER.jobs), 1)
        self.style['card_height'] = 75
        self.request()
        self.assertEqual(len(sizing._BIBLE_SIZER.jobs), 1)
        beats = []
        timer = QTimer(); timer.setInterval(0)
        timer.timeout.connect(lambda: beats.append(self.owner.notifications)); timer.start()
        self.drain(); timer.stop()
        self.assertGreater(len(beats), 2)
        self.assertEqual(self.owner.notifications, 1)
        self.assertNotIn('pending', self.request())

    def test_library_change_starts_new_scan_and_cached_results_return_immediately(self):
        self.request(); self.drain()
        with patch.object(self.database, 'connect', side_effect=AssertionError('unexpected rescan')):
            self.assertNotIn('pending', self.request())
        with closing(self.database.connect()) as db, db:
            db.execute("UPDATE verses SET text = ? WHERE verse = 1", ('very long ' * 500,))
        self.assertTrue(self.request()['pending'])
        self.drain()
        self.assertEqual(self.request()['text'], ('very long ' * 500).strip())

if __name__ == '__main__':
    unittest.main()
