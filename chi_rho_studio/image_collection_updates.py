"""Reviewed, opt-in updates of existing Background/Card collection images."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from .component_package_updates import ComponentCandidate, tree_checksum
from .image_collections import read_collection, SCHEMA, safe_path


def is_image_collection(archive):
    # Detection only. The complete existing collection validator runs in review.
    with zipfile.ZipFile(archive) as source:
        manifests = [m for m in source.infolist()
                     if Path(m.filename).name == 'manifest.json']
        if len(manifests) != 1 or manifests[0].file_size > 2 * 1024 * 1024:
            raise ValueError('Expected one bounded manifest.json.')
        return json.loads(source.read(manifests[0]).decode('utf-8')).get('schema') == SCHEMA


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.crs-update-', delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class ImageCollectionUpdate:
    requires_script = False
    graphics_demand = 'low'

    def __init__(self, manager, archive):
        self.manager = manager
        self._host_only()
        self._temporary = tempfile.TemporaryDirectory(prefix='crs-image-update-')
        try:
            self.root = Path(self._temporary.name) / 'images'
            self.manifest = read_collection(Path(archive), self.root)
            self.source_id = self.manifest['id']
            self.version = self.manifest['version']
            self.checksum = tree_checksum(self.root)
            self._reviewed = {}
            self.updated_items = {}
        except BaseException:
            self.close()
            raise

    def _host_only(self):
        if self.manager.guest_root is not None:
            raise ValueError('Close the Guest service before updating Host images.')

    def close(self):
        self._temporary.cleanup()

    def _index(self):
        path = self.manager.image_library_path
        if path.is_symlink():
            raise ValueError('Image library index symlinks are not supported.')
        data = path.read_bytes() if path.exists() else None
        payload = json.loads(data) if data is not None else {'items': []}
        if not isinstance(payload, dict) or not isinstance(payload.get('items'), list):
            raise ValueError('Existing image library is unreadable; it was left unchanged.')
        keys = [(x.get('package_type'), x.get('id')) for x in payload['items'] if isinstance(x, dict)]
        if len(keys) != len(payload['items']) or len(set(keys)) != len(keys):
            raise ValueError('Image library has invalid or duplicate identities.')
        return data, payload

    def _metadata(self):
        path = self.manager.library_metadata_path
        if path.is_symlink():
            raise ValueError('Library metadata symlinks are not supported.')
        data = path.read_bytes() if path.exists() else None
        if data is not None:
            value = json.loads(data)
            if not isinstance(value, dict) or not isinstance(value.get('items'), dict):
                raise ValueError('Existing library settings are unreadable; they were left unchanged.')
        return data

    def _asset(self, relative):
        relative = safe_path(relative)
        root = self.manager.installed_root
        path = root / relative
        if root.is_symlink() or any(p.is_symlink() for p in [path, *path.parents] if p != root.parent):
            raise ValueError('Image asset symlinks are not supported.')
        if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError('Installed image asset is missing or outside the library.')
        return path

    def candidates(self):
        self._host_only()
        self._index_snapshot, payload = self._index()
        self._metadata_snapshot = self._metadata()
        incoming = {(x['type'] + '_image', x['id']): x for x in self.manifest['items']}
        result = []
        for raw in payload['items']:
            key = (raw.get('package_type'), raw.get('id'))
            if key not in incoming or raw.get('collection_id') not in (None, '', self.source_id):
                continue
            candidate = ComponentCandidate(raw['id'], str(raw.get('name', raw['id'])),
                str(raw.get('collection_version', '')), not bool(raw.get('collection_id')),
                [], deepcopy(raw), deepcopy(incoming[key]), '')
            try:
                asset = self._asset(raw['image_file'])
                if sum(x.get('image_file') == raw['image_file'] for x in payload['items']) != 1:
                    raise ValueError('This asset is shared by multiple library records.')
                candidate.checksum = hashlib.sha256(asset.read_bytes()).hexdigest()
                item = self.manager._apply_library_metadata(self.manager._normalize_image_item(raw))
                candidate.title = item['name']
            except (ValueError, OSError, TypeError, KeyError) as error:
                candidate.error = str(error)
            result.append(candidate)
        self._reviewed = {c.item_id: deepcopy(c) for c in result}
        return result

    def _unchanged(self):
        self._host_only()
        if self._index()[0] != self._index_snapshot or self._metadata() != self._metadata_snapshot:
            raise ValueError('Image library or settings changed after review. Reopen Update Packages.')
        if tree_checksum(self.root) != self.checksum:
            raise ValueError('Incoming images changed after review. Reopen Update Packages.')

    def apply(self, selected, *, allow_association=False, allow_resets=False,
              allow_script=False, progress=lambda text: None):
        selected = list(selected)
        self._unchanged()
        if not selected or len({c.item_id for c in selected}) != len(selected):
            raise ValueError('Select at least one distinct installed image.')
        for candidate in selected:
            if self._reviewed.get(candidate.item_id) != candidate or candidate.error:
                raise ValueError('This image is not the valid reviewed snapshot.')
            if candidate.association_required and not allow_association:
                raise ValueError('Confirm that the selected images belong to this collection.')
            if hashlib.sha256(self._asset(candidate.before['image_file']).read_bytes()).hexdigest() != candidate.checksum:
                raise ValueError('An installed image changed after review. Reopen Update Packages.')
        result = {'updated': [], 'updated_ids': [], 'failed': []}
        for candidate in selected:
            progress(candidate.title)
            try:
                self._apply_one(candidate)
            except Exception as error:
                result['failed'].append((candidate.title, str(error)))
            else:
                result['updated'].append(candidate.title)
                result['updated_ids'].append(candidate.item_id)
        return result

    def _apply_one(self, candidate):
        self._unchanged()
        old_index, payload = self._index()
        previous = candidate.before
        asset = self._asset(previous['image_file'])
        old_bytes = asset.read_bytes()
        if hashlib.sha256(old_bytes).hexdigest() != candidate.checksum:
            raise ValueError('Installed image changed before replacement.')
        incoming = candidate.after
        # A content-addressed new asset prevents stale URL caches and leaves the
        # previous bytes intact until the index commit succeeds.
        data = (self.root / incoming['image_file']).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        relative = f"image_assets/{previous['package_type']}/{previous['id']}-{digest}{Path(incoming['image_file']).suffix.lower()}"
        target = self.manager.installed_root / relative
        if target.is_symlink() or any(p.is_symlink() for p in target.parents):
            raise ValueError('Image destination symlinks are not supported.')
        if not target.resolve().is_relative_to(self.manager.installed_root.resolve()):
            raise ValueError('Image destination escapes the library.')
        existed = target.exists()
        if existed and target.read_bytes() != data:
            raise ValueError('Image destination already contains different bytes.')
        updated = deepcopy(previous)
        updated.update(image_file=relative, published_title=incoming['title'],
            collection_id=self.source_id, collection_title=self.manifest['title'],
            collection_version=self.version, built_by=self.manifest['built_by'],
            width=incoming['width'], height=incoming['height'],
            license=incoming['license'], attribution=incoming['attribution'],
            content_source=incoming['source'])
        # Preserve all existing local metadata, identity, order and Enabled state.
        index = payload['items'].index(previous)
        payload['items'][index] = updated
        try:
            if not existed:
                atomic_bytes(target, data)
            self._unchanged()
        except Exception:
            if not existed:
                target.unlink(missing_ok=True)
            raise
        try:
            self.manager._write_image_library(payload)
        except Exception:
            # Also covers a writer which raises after replacing the index.
            # Retain the asset if rollback fails so the index never loses bytes.
            try:
                if old_index is None:
                    self.manager.image_library_path.unlink(missing_ok=True)
                else:
                    atomic_bytes(self.manager.image_library_path, old_index)
            except Exception as rollback_error:
                raise RuntimeError('Image index rollback failed; retained image assets for recovery.') from rollback_error
            if not existed:
                target.unlink(missing_ok=True)
            raise
        self._index_snapshot = self.manager.image_library_path.read_bytes()
        self.updated_items[candidate.item_id] = self.manager._apply_library_metadata(
            self.manager._normalize_image_item(updated))
        # Old content is deliberately retained: existing open views may still
        # reference its URL. No automatic cleanup of earlier revisions is performed here.
