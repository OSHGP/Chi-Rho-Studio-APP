"""Passive image contrast contract for explicitly opted-in scene images."""
from __future__ import annotations

from pathlib import PurePosixPath
import re
from urllib.parse import unquote

MAX_CONTRAST_IMAGES = 100


def contrast_image_values(manifest: dict, controls: dict) -> tuple[str, ...]:
    found = []

    def visit(definitions, values):
        for control in definitions:
            kind = control.get("type")
            value = values.get(control.get("id"))
            if kind == "group":
                visit(control.get("controls", []), values)
            elif kind == "repeatable" and isinstance(value, list):
                for row in value:
                    if isinstance(row, dict):
                        visit(control.get("controls", []), row)
            elif kind == "image" and control.get("contrast_map") is True and isinstance(value, str) and value:
                if value not in found:
                    found.append(value)
    visit(manifest.get("controls", []), controls)
    # Oversized requests are rejected, never silently truncated/reordered.
    if len(found) > MAX_CONTRAST_IMAGES:
        raise ValueError("Too many image contrast selections.")
    return tuple(found)


def _control_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for child in value:
            yield from _control_strings(child)
    elif isinstance(value, dict):
        for child in value.values():
            yield from _control_strings(child)


def normalize_image_contrast(value, controls) -> dict:
    if not isinstance(value, dict) or len(value) > MAX_CONTRAST_IMAGES:
        raise ValueError("Invalid image contrast collection.")
    selected = set(_control_strings(controls))
    result = {}
    for url, grid in value.items():
        if not isinstance(url, str) or len(url) > 512 or url not in selected:
            raise ValueError("Image contrast must match a selected image.")
        decoded = unquote(url)
        parts = PurePosixPath(decoded).parts
        managed = (url.startswith('/user-assets/html-scene-assets/') and len(parts) == 5)
        baked = (url.startswith('crs-bake-assets/scene-image-') and len(parts) == 2)
        if not (managed or baked) or any(c in decoded for c in ('\\', '?', '#', '\x00')) or '..' in parts:
            raise ValueError("Invalid image contrast asset reference.")
        if grid is None:
            result[url] = None
            continue
        if not isinstance(grid, dict) or set(grid) - {'rgb'} != {
            'version', 'checksum_sha256', 'width', 'height', 'columns', 'rows', 'luma', 'alpha'
        }:
            raise ValueError("Invalid image contrast map.")
        for name, low, high in [('version',1,1), ('width',1,67108864), ('height',1,67108864),
                                ('columns',32,32), ('rows',32,32)]:
            n = grid.get(name)
            if type(n) is not int or not low <= n <= high:
                raise ValueError("Invalid image contrast dimensions/version.")
        if grid['width'] * grid['height'] > 67108864:
            raise ValueError("Image contrast dimensions exceed limit.")
        if not isinstance(grid['checksum_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', grid['checksum_sha256']):
            raise ValueError("Invalid image contrast checksum.")
        for name in ('luma', 'alpha'):
            if not isinstance(grid[name], str) or not re.fullmatch('[0-9a-f]{2048}', grid[name]):
                raise ValueError("Invalid image contrast samples.")
        if 'rgb' in grid and (not isinstance(grid['rgb'], str) or not re.fullmatch('[0-9a-f]{6144}', grid['rgb'])):
            raise ValueError("Invalid image contrast RGB samples.")
        result[url] = dict(grid)
    return result
