"""Declared, bounded scalar capture into one repeatable draft entry."""
from __future__ import annotations

import json
import math

CAPTURE_TIMEOUT = 5.0
MAX_CAPTURE_BYTES = 16384


def normalize_capture_definition(value: object, children: list[dict]) -> dict:
    if not isinstance(value, dict) or set(value) != {'label', 'target_label', 'fields'}:
        raise ValueError('preview_capture needs label, target_label and fields.')
    result = {}
    for key in ('label', 'target_label'):
        text = value[key]
        if (not isinstance(text, str) or not text.strip() or len(text) > 80
                or any(ord(c) < 32 for c in text)):
            raise ValueError('preview_capture labels must contain 1-80 printable characters.')
        result[key] = text.strip()
    fields = value['fields']
    by_id = {c['id']: c for c in children}
    if (not isinstance(fields, list) or not 1 <= len(fields) <= 16
            or any(not isinstance(f, str) for f in fields)
            or len(set(fields)) != len(fields)):
        raise ValueError('preview_capture fields must be 1-16 distinct child IDs.')
    for name in fields:
        child = by_id.get(name, {})
        if (child.get('type') not in {'text', 'multiline', 'checkbox', 'choice', 'slider', 'spinbox'}
                or child.get('church_identity') or child.get('format')):
            raise ValueError('preview_capture fields must name plain scalar child controls.')
    result['fields'] = list(fields)
    return result


def capture_controls(manifest: dict | None) -> dict[str, dict]:
    result = {}

    def visit(controls):
        for control in controls:
            if control.get('type') == 'group':
                visit(control.get('controls', []))
            elif control.get('type') == 'repeatable' and isinstance(control.get('preview_capture'), dict):
                result[control['id']] = control

    if isinstance(manifest, dict):
        visit(manifest.get('controls', []))
    return result


def validate_capture_values(control: dict, values: object) -> dict:
    spec = normalize_capture_definition(control.get('preview_capture'), control.get('controls', []))
    if not isinstance(values, dict) or set(values) != set(spec['fields']):
        raise ValueError('Capture values must match the declared fields exactly.')
    try:
        size = len(json.dumps(values, ensure_ascii=False, allow_nan=False).encode('utf-8'))
    except (TypeError, OverflowError) as error:
        raise ValueError('Invalid capture values.') from error
    if size > MAX_CAPTURE_BYTES:
        raise ValueError('Capture values are too large.')
    children = {c['id']: c for c in control['controls']}
    for name, value in values.items():
        child = children[name]
        kind = child['type']
        if kind in {'text', 'multiline'}:
            if not isinstance(value, str) or len(value) > 4000 or '\x00' in value:
                raise ValueError('Invalid capture text.')
        elif kind == 'checkbox':
            if not isinstance(value, bool):
                raise ValueError('Invalid capture checkbox.')
        elif kind == 'choice':
            if not isinstance(value, str) or value not in child['options']:
                raise ValueError('Invalid capture choice.')
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError('Invalid capture number.')
            try:
                finite = math.isfinite(value)
            except OverflowError:
                finite = False
            if not finite or not child['min'] <= value <= child['max']:
                raise ValueError('Invalid capture number.')
    return dict(values)
