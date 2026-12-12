"""Review and explicitly update independent local CRS HTML source instances."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import shutil
import tempfile

from .html_security import build_html_security_review, inspect_html_security_tree
from .html_scene_values import resolve_html_scene_control_values
from .media_library import (
    MediaLibraryError, _extract_html_package_archive, _validate_html_package_resources,
    _html_scene_manifest, _html_scene_scalar_controls, _html_scene_value_is_valid,
    _tree_sha256, _utc_now,
)
from .package_origin import make_package_origin, normalize_package_origin
from .package_storage import staged_package_directory


@dataclass
class UpdateCandidate:
    item_id: str
    title: str
    version: str
    association_required: bool
    warnings: list[str]
    before: dict
    after: dict
    checksum: str
    error: str = ''


def _migrate_controls(library, item, incoming):
    """Preserve compatible scalar/row values; explain each reset before consent."""
    old_manifest = item['crs_scene_manifest']
    old_values = resolve_html_scene_control_values(old_manifest, item.get('crs_scene_values', {}))
    notes = []
    absent = object()

    def migrate(old_controls, new_controls, values, prefix=''):
        old_by_id = {c['id']: c for c in _html_scene_scalar_controls(old_controls)}
        new_by_id = {c['id']: c for c in _html_scene_scalar_controls(new_controls)}
        kept = {}
        for key, value in values.items():
            name = prefix + str(key)
            old = old_by_id.get(key)
            new = new_by_id.get(key)
            if old is None or new is None or old['type'] != new['type']:
                notes.append(name + ': removed or changed control; previous value will not carry over.')
                continue
            candidate = deepcopy(value)
            if new['type'] == 'repeatable' and isinstance(value, list):
                candidate = [migrate(old['controls'], new['controls'], row, name + f'[{i + 1}].')
                             for i, row in enumerate(value)]
            if not _html_scene_value_is_valid(new, candidate):
                candidate = absent
            elif not library._html_scene_control_assets_are_valid(item['id'], new, candidate):
                candidate = absent
            if candidate is absent:
                notes.append(name + ': value or selected asset is incompatible; the new default will be used.')
            else:
                kept[key] = candidate
        return kept

    kept = migrate(old_manifest.get('controls', []), incoming.get('controls', []), old_values)
    resolved = resolve_html_scene_control_values(incoming, kept)
    for key, value in kept.items():
        if resolved.get(key) != value:
            notes.append(str(key) + ': new control limits/defaults change the preserved value.')
    return resolved, notes


class HtmlPackageUpdate:
    """Own an immutable extracted incoming ZIP for one review/apply session.

    The caller owns and closes this object. Explicitly checked legacy records
    are associated as part of a successful update; no title/filename guessing.
    """
    def __init__(self, library, archive):
        self.library = library
        self._temporary = tempfile.TemporaryDirectory(prefix='crs-html-update-')
        try:
            extracted = Path(self._temporary.name) / 'package'
            self.entry = _extract_html_package_archive(Path(archive), extracted)
            _validate_html_package_resources(extracted, self.entry)
            self.root = self.entry.parent
            self.manifest = _html_scene_manifest(self.root)
            if not self.manifest or not self.manifest.get('package_id'):
                raise MediaLibraryError('This ZIP has no stable package_id in crs-scene.json. Import it as another copy, or obtain a package revision that declares its source ID.')
            self.source_id = self.manifest['package_id']
            self.version = self.manifest.get('package_version', '')
            self.checksum = _tree_sha256(self.root)
            self.entry_point = self.entry.relative_to(self.root).as_posix()
            self.origin = make_package_origin('html', self.source_id, self.version, self.source_id)
            self.security_review = build_html_security_review(
                self.checksum, inspect_html_security_tree(self.root, self.entry_point))
        except BaseException:
            self.close()
            raise

    def close(self):
        self._temporary.cleanup()

    def candidates(self):
        candidates = []
        for item in self.library.list_items():
            if item.get('kind') != 'html' or not isinstance(item.get('crs_scene_manifest'), dict):
                continue
            origin = normalize_package_origin(item.get('package_origin'), kind='html')
            declared = item['crs_scene_manifest'].get('package_id')
            if (origin and origin['source_id'] != self.source_id) or (declared and declared != self.source_id):
                continue
            before = self.library.get(item['id'])
            candidate = UpdateCandidate(item['id'], item['title'], item.get('html_package_version', ''),
                                        origin is None, [], before, {}, '')
            try:
                # Require instance-owned local source folders, not arbitrary
                # portable/foreign source paths or standalone baked records.
                managed = self.library.normalize_managed_record(before)
                source = self.library.source_path(managed)
                target = self.library.items_root / item['id']
                if source.parent != target or target.is_symlink():
                    raise MediaLibraryError('This source is not an owned local package folder.')
                candidate.checksum = _tree_sha256(target)
                values, candidate.warnings = _migrate_controls(self.library, before, self.manifest)
                after = deepcopy(before)
                after['source'] = dict(type='local_html', root=target.relative_to(self.library.root).as_posix(),
                                       entry_point=self.entry_point)
                after['crs_scene_manifest'] = deepcopy(self.manifest)
                after['crs_scene_values'] = values
                if isinstance(before.get('crs_named_bakes'), list):
                    for entry in after['crs_named_bakes']:
                        variant = deepcopy(before)
                        variant['crs_scene_values'] = deepcopy(entry.get('values', {}))
                        entry['values'], warnings = _migrate_controls(self.library, variant, self.manifest)
                        candidate.warnings.extend(entry['name'] + ': ' + warning for warning in warnings)
                        if entry['id'] == before.get('crs_named_selected_id'):
                            after['crs_scene_values'] = deepcopy(entry['values'])
                after['html_package_version'] = self.version
                after['package_origin'] = deepcopy(self.origin)
                after['package_checksum_sha256'] = self.checksum
                after['html_security_review'] = self.library._restore_html_security_approvals(deepcopy(self.security_review))
                after['modified_at'] = _utc_now()
                candidate.after = self.library.normalize_managed_record(after)
            except (MediaLibraryError, ValueError, OSError) as error:
                candidate.error = str(error)
            candidates.append(candidate)
        self._reviewed = {c.item_id: deepcopy(c) for c in candidates}
        return candidates

    def apply(self, selected, *, allow_resets=False, allow_association=False, progress=lambda text: None):
        selected = list(selected)
        if not selected:
            raise MediaLibraryError('Select at least one installed copy.')
        if len({c.item_id for c in selected}) != len(selected):
            raise MediaLibraryError('An installed copy was selected more than once.')
        for candidate in selected:
            if getattr(self, '_reviewed', {}).get(candidate.item_id) != candidate:
                raise MediaLibraryError('This selection is not the reviewed installed-copy snapshot.')
            if candidate.error:
                raise MediaLibraryError(candidate.error)
            if candidate.warnings and not allow_resets:
                raise MediaLibraryError('Review and explicitly accept the listed setting resets before updating.')
            if candidate.association_required and not allow_association:
                raise MediaLibraryError('Explicitly confirm that selected unassociated copies belong to this source package.')
        if _tree_sha256(self.root) != self.checksum:
            raise MediaLibraryError('Incoming package changed after review. Reopen Update Packages.')
        # Fail the whole selection before mutation if any reviewed source or
        # index record changed while the checklist was open.
        for candidate in selected:
            target = self.library.items_root / candidate.item_id
            if self.library.get(candidate.item_id) != candidate.before or _tree_sha256(target) != candidate.checksum:
                raise MediaLibraryError('An installed copy changed after review. Reopen Update Packages.')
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
        target = self.library.items_root / candidate.item_id
        # Existing linked baked records/directories and per-instance selected
        # assets are outside this source directory and are never replaced.
        def commit_index():
            self.library._items[candidate.item_id] = deepcopy(candidate.after)
            try:
                self.library.save()  # Existing atomic index temp-file + rename.
            except BaseException:
                self.library._items[candidate.item_id] = deepcopy(candidate.before)
                raise
        with staged_package_directory(target, replace=True, on_commit=commit_index) as staging:
            shutil.copytree(self.root, staging, dirs_exist_ok=True)
            if _tree_sha256(staging) != self.checksum:
                raise MediaLibraryError('Staged package does not match the reviewed ZIP.')
