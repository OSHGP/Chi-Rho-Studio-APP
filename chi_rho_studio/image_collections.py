"""Versioned image collections for the Background/Card libraries."""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

SCHEMA = 'chi-rho-studio.image-collection'
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_EXPANDED_BYTES = 500 * 1024 * 1024
MAX_IMAGE_BYTES = 50 * 1024 * 1024
MAX_IMAGES = 500
MAX_PIXELS = 40_000_000
ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{1,63}$')
VERSION_RE = re.compile(r'^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?$')
SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}


def safe_path(value: object) -> str:
    if not isinstance(value, str) or not value or '\\' in value or ':' in value or any(ord(c) < 32 for c in value):
        raise ValueError('Image collection contains an unsafe path.')
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {'', '.', '..'} or part.startswith('.') for part in value.split('/')):
        raise ValueError('Image collection contains an unsafe path.')
    return path.as_posix()


def text(value, label, limit, *, required=False):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ValueError(f'Invalid image collection {label}.')
    value = value.strip()
    if required and not value:
        raise ValueError(f'Image collection {label} is required.')
    return value


def validate_manifest(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.get('schema') != SCHEMA or type(payload.get('format_version')) is not int or payload['format_version'] != 1:
        raise ValueError('Expected image collection schema and format_version 1.')
    identity = text(payload.get('id'), 'ID', 64, required=True)
    if not ID_RE.fullmatch(identity):
        raise ValueError('Invalid image collection ID.')
    version = text(payload.get('version'), 'version', 80, required=True)
    if not VERSION_RE.fullmatch(version):
        raise ValueError('Image collection version must use major.minor.patch.')
    result = {'schema': SCHEMA, 'format_version': 1, 'id': identity,
              'title': text(payload.get('title'), 'title', 160, required=True), 'version': version,
              'built_by': text(payload.get('built_by', ''), 'builder', 160), 'items': []}
    items = payload.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_IMAGES:
        raise ValueError('Image collections must contain 1 through 500 images.')
    ids = set()
    for raw in items:
        if not isinstance(raw, dict):
            raise ValueError('Image collection items must be objects.')
        item_id = text(raw.get('id'), 'image ID', 64, required=True)
        if not ID_RE.fullmatch(item_id) or item_id in ids:
            raise ValueError('Image collection IDs must be valid and unique.')
        ids.add(item_id)
        kind = str(raw.get('type', '')).casefold()
        if kind not in {'background', 'card'}:
            raise ValueError('Image collection type must be Background or Card.')
        filename = safe_path(raw.get('image_file'))
        if PurePosixPath(filename).suffix.lower() not in SUFFIXES:
            raise ValueError('Image collections support PNG, JPG, JPEG, and WebP.')
        keywords = raw.get('keywords', [])
        if not isinstance(keywords, list) or len(keywords) > 100:
            raise ValueError('Image keywords must be an array of up to 100 strings.')
        cleaned_keywords = []
        seen = set()
        for keyword in keywords:
            keyword = text(keyword, 'keyword', 80, required=True)
            if keyword.casefold() not in seen:
                cleaned_keywords.append(keyword); seen.add(keyword.casefold())
        item = {'id': item_id, 'title': text(raw.get('title'), 'image title', 160, required=True),
                'type': kind, 'author': text(raw.get('author', ''), 'author', 160),
                'source': text(raw.get('source', ''), 'source', 300), 'image_file': filename,
                'description': text(raw.get('description', ''), 'description', 1000),
                'keywords': cleaned_keywords}
        for key in ('license', 'attribution'):
            item[key] = text(raw.get(key, ''), key, 2000)
        result['items'].append(item)
    return result


def image_dimensions(data: bytes, suffix: str) -> tuple[int, int]:
    """Decode actual pixels without trusting a filename or supplied dimensions."""
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from PySide6.QtGui import QImageReader
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError('An image may not exceed 50 MiB.')
    buffer = QBuffer()
    buffer.setData(QByteArray(data)); buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    if size.width() <= 0 or size.height() <= 0:
        raise ValueError('Invalid or unreadable image.')
    if size.width() * size.height() > MAX_PIXELS:
        raise ValueError('Image exceeds 40 million pixels.')
    actual_format = bytes(reader.format()).decode('ascii').lower()
    expected = 'jpeg' if suffix.lower() in {'.jpg', '.jpeg'} else suffix.lower().lstrip('.')
    if actual_format != expected:
        raise ValueError('Image content does not match its filename extension.')
    if reader.supportsAnimation() and reader.imageCount() != 1:
        raise ValueError("Background and Card images must be still images.")
    if reader.read().isNull():
        raise ValueError('Invalid or unreadable image.')
    return size.width(), size.height()


def read_collection(archive_path: Path, destination: Path) -> dict:
    """Validate the complete archive before any library state is changed."""
    archive_path, destination = Path(archive_path), Path(destination)
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('Image collection ZIP may not exceed 200 MiB.')
    with zipfile.ZipFile(archive_path) as archive:
        members = archive.infolist()
        if len(members) > MAX_IMAGES * 3 + 10 or sum(m.file_size for m in members) > MAX_EXPANDED_BYTES:
            raise ValueError('Image collection expanded-size or file-count limit exceeded.')
        files = {}; seen = set()
        for member in members:
            name = safe_path(member.filename.rstrip('/'))
            mode = member.external_attr >> 16
            if name.casefold() in seen or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode))):
                raise ValueError('Image collection contains duplicate paths or non-regular files.')
            seen.add(name.casefold())
            if not member.is_dir(): files[name] = member
        manifests = [name for name in files if PurePosixPath(name).name == 'manifest.json']
        if len(manifests) != 1:
            raise ValueError('Image collection must contain exactly one manifest.json.')
        manifest_name = manifests[0]
        if len(PurePosixPath(manifest_name).parts) > 2 or files[manifest_name].file_size > 2 * 1024 * 1024:
            raise ValueError('Invalid image collection manifest location or size.')
        manifest = validate_manifest(json.loads(archive.read(manifest_name).decode('utf-8')))
        prefix = manifest_name.removesuffix('manifest.json')
        expected = {manifest_name} | {prefix + item['image_file'] for item in manifest['items']}
        if set(files) != expected:
            raise ValueError('Image collection contains missing or undeclared files.')
        destination.mkdir(parents=True, exist_ok=True)
        for filename in {item['image_file'] for item in manifest['items']}:
            info = files[prefix + filename]
            if info.file_size > MAX_IMAGE_BYTES:
                raise ValueError('An image may not exceed 50 MiB.')
            data = archive.read(info)
            width, height = image_dimensions(data, PurePosixPath(filename).suffix)
            target = destination / filename; target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            for item in manifest['items']:
                if item['image_file'] == filename:
                    item['width'], item['height'] = width, height
        return manifest
