"""Read-only Settings Bake checks, isolated from widgets and the live library."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Callable


@dataclass(frozen=True)
class BakeStatusRequest:
    visible_id: str
    root: Path
    logical: dict
    baked: dict | None
    context: dict
    variants: tuple = ()

    @classmethod
    def capture(cls, visible_id, library, logical, **context):
        """Called on the GUI thread; transfer only private data copies."""
        baked_id = str(logical.get("crs_scene_baked_media_id", "")).strip()
        variants = []
        if isinstance(logical.get('crs_named_bakes'), list):
            from .named_bakes import named_entries, named_projection
            from .html_scene_manifest import find_html_scene_theme_control
            from .html_scene_values import resolve_html_scene_control_values
            for entry in named_entries(logical):
                projection = named_projection(logical, entry)
                projection.pop('crs_named_bakes', None)
                variant_context = copy.deepcopy(context)
                control = find_html_scene_theme_control(projection['crs_scene_manifest'])
                if control:
                    try:
                        values = resolve_html_scene_control_values(projection['crs_scene_manifest'], projection.get('crs_scene_values'))
                    except ValueError:
                        values = {}
                    selected = values.get(control['id'])
                    media_theme = context.get('media_theme')
                    profiles = context.get('theme_profiles') or {}
                    variant_context['effective_theme'] = (profiles.get(selected.removeprefix('crs:'), media_theme)
                        if isinstance(selected, str) and selected.startswith('crs:') and selected != 'crs:media'
                        else media_theme)
                variants.append(cls.capture(entry['id'], library, projection, **variant_context))
        return cls(str(visible_id), Path(library.root), copy.deepcopy(logical),
                   copy.deepcopy(library.get(baked_id)) if baked_id else None,
                   copy.deepcopy(context), tuple(variants))


class _SnapshotLibrary:
    """The narrow read-only library interface used by html_scene_bake_status."""
    def __init__(self, request):
        self.root = request.root
        self.logical = request.logical
        self.baked = request.baked

    def editable_source_for(self, media_id):
        if str(self.logical.get("id", "")) == str(media_id):
            return copy.deepcopy(self.logical)
        return None

    def get(self, media_id):
        if self.baked is not None and str(self.baked.get("id", "")) == str(media_id):
            return copy.deepcopy(self.baked)
        return None


def evaluate_bake_status(request: BakeStatusRequest) -> str:
    # Reuse the existing classification, path confinement, and byte hashing.
    from .html_scene_publish import html_scene_bake_status
    if request.variants:
        statuses = [evaluate_bake_status(variant) for variant in request.variants]
        if all(status == 'current' for status in statuses):
            return 'current'
        if all(status == 'unbaked' for status in statuses):
            return 'unbaked'
        return 'stale'
    return html_scene_bake_status(
        _SnapshotLibrary(request), str(request.logical.get("id", "")),
        **request.context,
    )


class SettingsBakeStatusWorker:
    """One running batch, one replaceable pending batch, one result batch.

    The daemon thread owns no QObject or live-library references. Cancellation
    takes effect between items; an in-progress read/hash is allowed to finish.
    close() never waits for disk work and prevents any later result delivery.
    """
    def __init__(self, evaluate: Callable = evaluate_bake_status):
        self._evaluate = evaluate
        self._condition = threading.Condition()
        self._generation = 0
        self._pending = None
        self._result = None
        self._closed = False
        self._thread = None

    def invalidate(self):
        with self._condition:
            self._generation += 1
            self._pending = None
            self._result = None
            return self._generation

    def submit(self, requests):
        with self._condition:
            if self._closed:
                return None
            self._generation += 1
            generation = self._generation
            self._result = None
            self._pending = (generation, tuple(requests))
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="settings-bake-status", daemon=True,
                )
                self._thread.start()
            self._condition.notify()
            return generation

    def take_result(self):
        with self._condition:
            result = self._result
            self._result = None
            return result

    def close(self):
        with self._condition:
            self._closed = True
            self._generation += 1
            self._pending = None
            self._result = None
            self._condition.notify()

    def _run(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or self._pending is not None)
                if self._closed:
                    return
                generation, requests = self._pending
                self._pending = None
            results = []
            for request in requests:
                with self._condition:
                    if self._closed or generation != self._generation:
                        break
                try:
                    status = self._evaluate(request)
                except Exception:
                    # Never label an unreadable/failed check as Current. Avoid
                    # transporting exception text, paths, or live traceback data.
                    status = "error"
                results.append((request.visible_id, status))
            with self._condition:
                if self._closed:
                    return
                if generation == self._generation:
                    self._result = (generation, results)
