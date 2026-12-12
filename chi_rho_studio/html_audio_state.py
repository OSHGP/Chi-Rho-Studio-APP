"""Bounded numeric telemetry for mirroring canonical HTML media in OBS."""
from __future__ import annotations

import math


def normalized_media_state(value):
    if not isinstance(value, list) or len(value) > 8:
        return None
    result = []
    for index, entry in enumerate(value):
        if not isinstance(entry, dict) or type(entry.get('index')) is not int or entry['index'] != index:
            return None
        if entry.get('kind') not in {'AUDIO', 'VIDEO'}:
            return None
        ident = entry.get('id')
        if not isinstance(ident, str) or len(ident) > 128:
            return None
        for key in ('paused', 'ended', 'muted', 'loop'):
            if not isinstance(entry.get(key), bool):
                return None
        for key, low, high in (('time', 0, 604800), ('volume', 0, 1),
                               ('rate', 0.0625, 16), ('ready', 0, 4)):
            n = entry.get(key)
            if isinstance(n, bool) or not isinstance(n, (float, int)) or not math.isfinite(n) or not low <= n <= high:
                return None
        duration = entry.get('duration')
        if 'duration' not in entry:
            return None
        if duration is not None and (isinstance(duration, bool)
                or not isinstance(duration, (float, int))
                or not math.isfinite(duration) or not 0 <= duration <= 604800):
            return None
        # Drop every other field, including any document text or resource URL.
        result.append({key: entry[key] for key in
            ('index', 'kind', 'id', 'time', 'duration', 'paused', 'ended',
             'volume', 'muted', 'rate', 'loop', 'ready')})
    return result
