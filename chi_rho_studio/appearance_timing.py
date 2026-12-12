"""Opt-in appearance timing; no content, paths or device names are logged."""
from __future__ import annotations

import itertools
import json
import os
import sys
from time import perf_counter

_ids = itertools.count(1)


class AppearanceTiming:
    def __init__(self, operation, mode, *, queued=False):
        self.enabled = os.environ.get("CRS_PROFILE_APPEARANCE") == "1"
        self.queued = queued
        if self.enabled:
            self.record = {"id": next(_ids), "operation": operation, "mode": mode}
            self.started = self.previous = perf_counter()
            self.stages = []

    def __enter__(self):
        return self

    def mark(self, name):
        if self.enabled:
            now = perf_counter()
            self.stages.append({"stage": name, "ms": round((now - self.previous) * 1000, 3)})
            self.previous = now

    @staticmethod
    def _emit(record):
        try:
            print("[CRS appearance timing] " + json.dumps(record), file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass  # A closed diagnostic stream must not break appearance switching.

    def __exit__(self, exc_type, exc, traceback):
        if self.enabled:
            finished = perf_counter()
            self._emit(dict(self.record, event="finished", stages=self.stages,
                            total_ms=round((finished - self.started) * 1000, 3),
                            success=exc_type is None))
            if self.queued and exc_type is None:
                self._queue_report(finished)
        return False

    def _queue_report(self, finished):
        from PySide6.QtCore import QTimer
        # This is event-loop availability, not a paint-completion or quietness fence.
        def report():
            now = perf_counter()
            self._emit(dict(self.record, event="queued_callback",
                            after_return_ms=round((now - finished) * 1000, 3),
                            since_start_ms=round((now - self.started) * 1000, 3)))
        QTimer.singleShot(0, report)
