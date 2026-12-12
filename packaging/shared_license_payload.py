"""Exact, hash-checked project acknowledgment texts for the portable app."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

INDEX = Path('packaging/release_licenses/SHARED_DOCUMENTS.json')
DESTINATION = Path('project_licenses')
SOURCE_DOCUMENTS = {
    'CEF/LICENSE-CEF.txt': 'cef_custom_html_runtime/LICENSE-CEF.txt',
    'examples/MATERIALS-PERMISSIONS.md': 'examples/MATERIALS-PERMISSIONS.md',
}


def shared_license_data(root: Path) -> list[tuple[Path, Path]]:
    """Return PyInstaller source/destination pairs; fail on changed inputs."""
    source = root / INDEX
    if source.is_symlink() or source.parent.is_symlink():
        raise ValueError('Shared license index is linked')
    payload = json.loads(source.read_text(encoding='utf-8'))
    if payload.get('schema') != 1 or not isinstance(payload.get('documents'), list):
        raise ValueError('Shared license index changed')
    result = [(source, DESTINATION)]
    seen: set[str] = set()
    for entry in payload['documents']:
        if not isinstance(entry, dict) or set(entry) not in ({'path', 'sha256'}, {'path', 'source', 'sha256'}):
            raise ValueError('Invalid shared license entry')
        name, expected = entry['path'], entry['sha256']
        if not isinstance(name, str) or not isinstance(expected, str):
            raise ValueError('Invalid shared license entry')
        relative = Path(name)
        if (relative.is_absolute() or '..' in relative.parts or len(relative.parts) < 1
                or name in seen or len(expected) != 64
                or any(char not in '0123456789abcdef' for char in expected)):
            raise ValueError('Invalid shared license path or hash: ' + name)
        seen.add(name)
        source_name = entry.get('source')
        if source_name is not None and SOURCE_DOCUMENTS.get(name) != source_name:
            raise ValueError('Invalid shared license source')
        original = root / source_name if source_name else source.parent / relative
        original_root = root if source_name else source.parent
        original_relative = Path(source_name) if source_name else relative
        if (any((original_root / Path(*original_relative.parts[:part])).is_symlink()
                for part in range(1, len(original_relative.parts) + 1))
                or not original.is_file()
                or original.stat().st_size > 2 * 1024 * 1024
                or hashlib.sha256(original.read_bytes()).hexdigest() != expected):
            raise ValueError('Shared license missing or changed: ' + name)
        result.append((original, DESTINATION / relative.parent))
    return result


def verify_shared_license_payload(root: Path, internal: Path) -> None:
    """Confirm the frozen shared collection is exactly the reviewed source."""
    entries = shared_license_data(root)
    destination = internal / DESTINATION
    expected = {Path('SHARED_DOCUMENTS.json')}
    for source, folder in entries[1:]:
        target = internal / folder / source.name
        expected.add(target.relative_to(destination))
        if not target.is_file() or target.is_symlink() or target.read_bytes() != source.read_bytes():
            raise ValueError('Shared license payload changed: ' + source.name)
    if (destination.is_symlink() or any(path.is_symlink() or not path.is_file()
                                        for path in destination.rglob('*') if not path.is_dir())
            or not (destination / 'SHARED_DOCUMENTS.json').is_file()
            or (destination / 'SHARED_DOCUMENTS.json').is_symlink()
            or (destination / 'SHARED_DOCUMENTS.json').read_bytes() != entries[0][0].read_bytes()
            or {path.relative_to(destination) for path in destination.rglob('*') if path.is_file()} != expected):
        raise ValueError('Shared license payload inventory changed')
