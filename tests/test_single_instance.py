"""Real subprocess IPC tests; run with the application's PySide6 environment."""
from pathlib import Path
import subprocess
import os
import sys
import tempfile
import time
import unittest

try:
    from PySide6.QtCore import QCoreApplication
    from chi_rho_studio.single_instance import SingleInstance
except ImportError:
    QCoreApplication = None

CLIENT = """
import sys
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from chi_rho_studio.single_instance import SingleInstance
app = QCoreApplication([])
owner = SingleInstance(directory=Path(sys.argv[1]), session_id=sys.argv[2])
try:
    if owner.start(Path(sys.argv[3]) if len(sys.argv) > 3 else None):
        print('primary', flush=True)
        if len(sys.argv) == 3:
            app.exec()
    else:
        print('secondary', flush=True)
finally:
    owner.close()
"""


@unittest.skipIf(QCoreApplication is None, "PySide6 not installed")
class SingleInstanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.children = []
        self.addCleanup(self._kill_children)

    def _kill_children(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)

    def _client(self, session="test", path=None):
        args = [sys.executable, "-c", CLIENT, str(self.directory), session]
        if path is not None:
            args.append(str(path))
        child = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, encoding="utf-8")
        self.children.append(child)
        return child

    def _wait(self, children):
        deadline = time.monotonic() + 25
        while any(child.poll() is None for child in children):
            self.app.processEvents()
            if time.monotonic() >= deadline:
                self.fail("IPC child did not exit")
            time.sleep(0.01)
        for child in children:
            out, err = child.communicate(timeout=5)
            self.assertEqual(child.returncode, 0, err)
            self.assertEqual(out.strip(), "secondary", err)

    def test_concurrent_launches_forward_unicode_and_activation(self):
        owner = SingleInstance(directory=self.directory, session_id="test")
        self.addCleanup(owner.close)
        self.assertTrue(owner.start(None))
        first = self.directory / "Sunday 聖書.chirho"
        second = self.directory / "Evening.chirho"
        clients = [self._client(path=first), self._client(path=second), self._client()]
        self._wait(clients)
        self.assertCountEqual(list(owner.pending), [first, second, None])

    def test_simultaneous_first_launch_elects_one_primary(self):
        children = [self._client(), self._client()]
        deadline = time.monotonic() + 25
        while all(child.poll() is None for child in children):
            if time.monotonic() >= deadline:
                self.fail("Both simultaneous launches stayed running")
            time.sleep(0.02)
        exited = [child for child in children if child.poll() is not None]
        running = [child for child in children if child.poll() is None]
        self.assertEqual(len(exited), 1)
        self.assertEqual(len(running), 1)
        out, err = exited[0].communicate(timeout=5)
        self.assertEqual(exited[0].returncode, 0, err)
        self.assertEqual(out.strip(), "secondary", err)
        running[0].kill()
        out, err = running[0].communicate(timeout=5)
        self.assertEqual(out.strip(), "primary", err)

    def test_lock_info_identifies_actual_primary_pid(self):
        from chi_rho_studio.windows_foreground import lock_owner_pid

        owner = SingleInstance(directory=self.directory, session_id="test")
        self.addCleanup(owner.close)
        self.assertTrue(owner.start(None))
        observer = SingleInstance(directory=self.directory, session_id="test")
        self.addCleanup(observer.close)
        self.assertFalse(observer.lock.tryLock(0))
        self.assertEqual(lock_owner_pid(observer.lock), os.getpid())

    def test_separate_session_can_own_its_endpoint(self):
        first = SingleInstance(directory=self.directory, session_id="one")
        second = SingleInstance(directory=self.directory, session_id="two")
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        self.assertTrue(first.start(None))
        self.assertTrue(second.start(None))
        self.assertNotEqual(first.name, second.name)

    def test_clean_shutdown_releases_ownership(self):
        first = SingleInstance(directory=self.directory, session_id="test")
        self.addCleanup(first.close)
        self.assertTrue(first.start(None))
        first.close()
        second = SingleInstance(directory=self.directory, session_id="test")
        self.addCleanup(second.close)
        self.assertTrue(second.start(None))

    def test_crashed_primary_recovery(self):
        # Establish that a primary owns the lock by waiting for the marker.
        child = self._client()
        # Read asynchronously so a broken primary cannot hang the test runner.
        import threading
        lines = []
        reader = threading.Thread(target=lambda: lines.append(child.stdout.readline()),
                                  daemon=True)
        reader.start()
        reader.join(10)
        self.assertEqual(lines, ["primary\n"])
        child.kill()
        child.wait(timeout=5)
        owner = SingleInstance(directory=self.directory, session_id="test")
        self.addCleanup(owner.close)
        self.assertTrue(owner.start(None))


if __name__ == "__main__":
    unittest.main()
