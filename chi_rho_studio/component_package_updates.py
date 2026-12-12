"""Explicit review/update of independent installed Background/Card copies."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import uuid

from .package_origin import normalize_package_origin
from .package_storage import staged_package_directory
from .template_manager import TemplateManager


def tree_checksum(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError('The installed copy is not a regular package directory.')
    digest = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('Package directory symlinks are not supported.')
        if path.is_file():
            name = path.relative_to(root).as_posix().encode('utf-8')
            digest.update(len(name).to_bytes(4, 'big')); digest.update(name)
            data = path.read_bytes()
            digest.update(len(data).to_bytes(8, 'big')); digest.update(data)
    return digest.hexdigest()


def setting_label(key):
    return {'animate':'Animate','motion_mode':'Motion mode','motion_direction':'Direction',
            'motion_angle':'Angle','motion_speed':'Speed','motion_travel':'Travel',
            'reduced_motion':'Gentle Motion','static_mode':'Static display',
            'animation':'Animation','theme_colors':'Theme colors'}.get(key,key.replace('_',' ').capitalize())


def display_value(value):
    if value is None:return 'Not supported'
    if isinstance(value,bool):return 'On' if value else 'Off'
    return str(value).replace('_',' ')


@dataclass
class ComponentCandidate:
    item_id: str
    title: str
    version: str
    association_required: bool
    warnings: list[str]
    before: dict
    after: dict
    checksum: str
    error: str = ''


class ComponentPackageUpdate:
    def __init__(self, manager, archive):
        if manager.guest_root is not None:
            raise ValueError('Close the Guest service before updating Host packages.')
        self.manager = manager
        self._temporary = tempfile.TemporaryDirectory(prefix='crs-component-update-')
        try:
            temp = Path(self._temporary.name)
            # A private validated installation reuses the exact ordinary ZIP
            # extraction/resource rules, including rejection of native renderers.
            review = TemplateManager(temp / 'installed', manager.bundled_root)
            incoming = review.install(Path(archive), component_id_override='review-' + uuid.uuid4().hex)
            self.origin = deepcopy(incoming['package_origin'])
            self.source_id = self.origin['source_id']
            self.version = self.origin['version']
            self.package_type = incoming['package_type']
            self.component = incoming
            self.root = review._type_root(self.package_type) / incoming['id']
            self.manifest = json.loads((self.root / 'manifest.json').read_text(encoding='utf-8'))
            self.checksum = tree_checksum(self.root)
            self.requires_script = bool(incoming.get('worker_script'))
            self.graphics_demand = manager.graphics_demand(incoming)
            self._reviewed = {}
        except BaseException:
            self.close()
            raise

    def close(self):
        self._temporary.cleanup()

    def _installed(self, item_id):
        # Read Host paths directly. Guest overlays never provide update targets.
        root = self.manager._type_root(self.package_type) / item_id
        item = self.manager._read_manifest(root / 'manifest.json', self.package_type, built_in=False)
        return self.manager._apply_library_metadata(item)

    def _metadata_bytes(self):
        path = self.manager.library_metadata_path
        data = path.read_bytes() if path.exists() else None
        if data is not None:
            try:
                payload = json.loads(data)
                if not isinstance(payload, dict) or not isinstance(payload.get('items'), dict):
                    raise ValueError('Invalid metadata shape')
            except (ValueError, TypeError) as error:
                raise ValueError('Existing scene library metadata is unreadable; it was left unchanged.') from error
        return data

    def candidates(self):
        if self.manager.guest_root is not None:
            raise ValueError('Close the Guest service before updating Host packages.')
        self._metadata_snapshot = self._metadata_bytes()
        result = []
        root = self.manager._type_root(self.package_type)
        reserved = self.manager._bundled_ids(self.package_type)
        for target in sorted(root.iterdir()):
            if target.name.startswith('.') or target.name in reserved or not target.is_dir():
                continue
            candidate = ComponentCandidate(target.name, target.name, '', False, [], {}, {}, '')
            try:
                candidate.checksum = tree_checksum(target)
                item = self._installed(target.name)
                if item['id'] != target.name:
                    raise ValueError('The manifest identity does not match its installed folder.')
                origin = normalize_package_origin(item.get('package_origin'), kind=self.package_type)
                if origin and origin['source_id'] != self.source_id:
                    continue
                candidate.before = deepcopy(item)
                candidate.title = item['name']
                candidate.version = item['version']
                candidate.association_required = origin is None
                normalizer = (self.manager._normalize_background_visual_defaults
                              if self.package_type == 'background' else self.manager._normalize_card_visual_defaults)
                values = deepcopy(item.get('visual_defaults', {}))
                migrated = normalizer(self.component, values)
                for key in sorted(set(values) | set(migrated)):
                    if values.get(key) != migrated.get(key):
                        candidate.warnings.append(f'{setting_label(key)}: {display_value(values.get(key))} -> {display_value(migrated.get(key))}')
                for key, enabled in item.get('capabilities', {}).items():
                    if enabled is True and self.component.get('capabilities', {}).get(key) is False:
                        candidate.warnings.append(f'{setting_label(key)}: the incoming package no longer supports this capability.')
                # A full resolved settings snapshot preserves effective values,
                # including values previously inherited from the old manifest.
                candidate.after = {'visual_defaults': migrated}
            except (OSError, ValueError, KeyError) as error:
                candidate.error = str(error)
            result.append(candidate)
        self._reviewed = {c.item_id: deepcopy(c) for c in result}
        return result

    def apply(self, selected, *, allow_resets=False, allow_association=False,
              allow_script=False, progress=lambda text: None):
        if self.manager.guest_root is not None:
            raise ValueError('Close the Guest service before updating Host packages.')
        selected = list(selected)
        if not selected or len({c.item_id for c in selected}) != len(selected):
            raise ValueError('Select at least one distinct installed copy.')
        if self.requires_script and not allow_script:
            raise ValueError('Allow the reviewed package JavaScript before updating selected copies.')
        if self._metadata_bytes() != getattr(self, '_metadata_snapshot', None):
            raise ValueError('Library settings changed after review. Reopen Update Packages.')
        if tree_checksum(self.root) != self.checksum:
            raise ValueError('Incoming package changed after review. Reopen Update Packages.')
        for candidate in selected:
            if self._reviewed.get(candidate.item_id) != candidate or candidate.error:
                raise ValueError('This copy is not the valid reviewed snapshot.')
            if candidate.warnings and not allow_resets:
                raise ValueError('Review and accept the listed setting changes.')
            if candidate.association_required and not allow_association:
                raise ValueError('Confirm that the selected legacy copies belong to this package.')
            target = self.manager._type_root(self.package_type) / candidate.item_id
            if tree_checksum(target) != candidate.checksum or self._installed(candidate.item_id) != candidate.before:
                raise ValueError('An installed copy changed after review. Reopen Update Packages.')
        results = {'updated': [], 'updated_ids': [], 'failed': []}
        for candidate in selected:
            progress(candidate.title)
            try:
                self._apply_one(candidate)
            except Exception as error:
                results['failed'].append((candidate.title, str(error)))
            else:
                results['updated'].append(candidate.title)
                results['updated_ids'].append(candidate.item_id)
        return results

    def _apply_one(self, candidate):
        if self.manager.guest_root is not None:
            raise ValueError('Close the Guest service before updating Host packages.')
        target = self.manager._type_root(self.package_type) / candidate.item_id
        if (tree_checksum(target) != candidate.checksum
                or self._installed(candidate.item_id) != candidate.before
                or tree_checksum(self.root) != self.checksum):
            raise ValueError('The reviewed package or installed copy changed before replacement.')
        payload = self.manager._read_library_metadata()
        key = self.manager._library_metadata_key(self.package_type, candidate.item_id)
        old = payload.setdefault('items', {}).get(key, {})
        local = deepcopy(old) if isinstance(old, dict) else {}
        local.update(deepcopy(candidate.after))
        # Keep the current visible title even if it was previously the package default.
        local['name'] = candidate.title
        payload['items'][key] = local
        with staged_package_directory(target, replace=True,
                on_commit=lambda: self.manager._commit_library_metadata(payload)) as staging:
            shutil.copytree(self.root, staging, dirs_exist_ok=True)
            if tree_checksum(staging) != self.checksum:
                raise ValueError('Staged package does not match the reviewed incoming package.')
            manifest = deepcopy(self.manifest)
            manifest['id'] = candidate.item_id
            manifest['_crs_package_origin'] = deepcopy(self.origin)
            (staging / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            self.manager._read_manifest(staging / 'manifest.json', self.package_type, built_in=False)
