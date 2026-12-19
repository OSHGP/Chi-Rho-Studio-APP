"""Bounded PCM mailbox. This module contains no Qt or UI objects."""
from collections import deque
from threading import Event, Lock

BUDGET = 48000 * 2 * 4 * 150 // 1000


class AudioIngress:
    def __init__(self):
        self.lock = Lock()
        self.epoch = 0
        self.source = self.identity = None
        self.gain = 1.0
        self.closed = False
        self.chunks = deque()
        self.jobs = deque()
        self.bytes = 0
        self.gap = False

    def _clear(self):
        self.epoch += 1
        self.chunks.clear()
        self.bytes = 0
        self.gap = False

    def config(self):
        with self.lock:
            return self.epoch, self.source, self.identity, self.gain, self.closed

    def current(self, epoch):
        with self.lock:
            return not self.closed and self.epoch == epoch

    def select(self, source, identity, *, gain=None):
        with self.lock:
            if not self.closed and (source, identity) != (self.source, self.identity):
                self._clear()
                self.source, self.identity = source, identity
                if gain is None and source != 'video':
                    self.gain = 1.0
            if not self.closed and gain is not None:
                self.gain = max(0.0, min(1.0, float(gain)))

    def set_gain(self, gain):
        with self.lock:
            self.gain = max(0.0, min(1.0, float(gain)))

    def flush(self, source):
        with self.lock:
            if source == self.source:
                self._clear()

    def submit(self, source, payload, gap=False, epoch=None):
        if not payload or len(payload) % 8 or len(payload) > BUDGET:
            raise ValueError('Invalid PCM or decoded buffer exceeds 150 ms budget')
        with self.lock:
            if self.closed or source != self.source or (epoch is not None and epoch != self.epoch):
                return False
            if gap or self.bytes + len(payload) > BUDGET:
                self._clear()
                self.gap = True
            self.chunks.append((self.epoch, payload, self.gap))
            self.gap = False
            self.bytes += len(payload)
            return True

    def take(self):
        with self.lock:
            config = self.epoch, self.source, self.identity, self.gain, self.closed
            chunks, jobs = list(self.chunks), list(self.jobs)
            self.chunks.clear()
            self.jobs.clear()
            self.bytes = 0
            return config, chunks, jobs

    def job(self, callback, done, result):
        with self.lock:
            if self.closed:
                raise RuntimeError('Presentation audio is closed')
            if len(self.jobs) >= 16:
                raise RuntimeError('Too many Presentation audio startup requests')
            self.jobs.append((callback, done, result))

    def close(self):
        with self.lock:
            self._clear()
            self.closed = True


class CaptureRequest:
    """One worker-owned endpoint, with an atomic result/timeout handoff.

    A timed-out request never leaves a listener behind: queued work can be
    skipped, and an in-flight creation is released on its owning thread.
    """
    def __init__(self, source):
        self.source = source
        self._lock = Lock()
        self._done = Event()
        self._cancelled = False
        self._result = None
        self._error = None

    def run(self, worker):
        with self._lock:
            if self._cancelled:
                return
        try:
            result = worker.capture(self.source)
        except Exception as error:
            with self._lock:
                if not self._cancelled:
                    self._error = error
                    self._done.set()
            return
        with self._lock:
            if not self._cancelled:
                self._result = result
                self._done.set()
                return
        # Creation raced with a timeout. The UI never received the token.
        worker.release_capture(result[1])

    def wait(self, timeout):
        self._done.wait(timeout)
        with self._lock:
            # Resolve a deadline/completion race under the same lock as run().
            if not self._done.is_set():
                self._cancelled = True
                raise TimeoutError("Presentation audio listener startup timed out")
            if self._error is not None:
                raise self._error
            return self._result
