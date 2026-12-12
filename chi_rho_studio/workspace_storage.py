from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from .media_library import (
    MEDIA_LIBRARY_FORMAT,
    MEDIA_LIBRARY_VERSION,
    MediaLibrary,
)


_MANAGED_ASSET_PREFIX = (
    "/user-assets/html-scene-assets/"
)


@dataclass(frozen=True)
class StorageAuditBucket:
    count: int = 0
    bytes: int = 0
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class MediaRootCleanupCandidate:
    path: str
    bytes: int


@dataclass(frozen=True)
class HtmlAssetCleanupCandidate:
    path: str
    bytes: int


@dataclass(frozen=True)
class WorkspaceStorageCleanupPlan:
    classification_complete: bool = False
    media_roots: tuple[
        MediaRootCleanupCandidate,
        ...
    ] = ()
    html_assets: tuple[
        HtmlAssetCleanupCandidate,
        ...
    ] = ()
    total_candidate_bytes: int = 0


class WorkspaceStorageCleanupError(RuntimeError):
    """Raised when a historical cleanup request is not safe to apply."""


@dataclass(frozen=True)
class WorkspaceStorageAuditReport:
    index_status: str
    registered_media: StorageAuditBucket
    unregistered_media: StorageAuditBucket
    queue_referenced_media: StorageAuditBucket
    detached_media: StorageAuditBucket
    orphan_media: StorageAuditBucket
    referenced_html_assets: StorageAuditBucket
    unused_html_assets: StorageAuditBucket
    cef_current_process_bytes: int
    cef_other_process_bytes: int
    candidate_unused_bytes: int
    cleanup_plan: WorkspaceStorageCleanupPlan
    warnings: tuple[str, ...] = ()


def _append_warning(
    warnings: list[str],
    message: str,
) -> None:
    if message not in warnings:
        warnings.append(message)


def _portable_parts(
    value: object,
) -> tuple[str, ...] | None:
    raw = (
        str(value or "")
        .replace("\\", "/")
        .strip()
    )
    if not raw:
        return None

    path = PurePosixPath(raw)
    if (
        path.is_absolute()
        or ".." in path.parts
    ):
        return None

    parts = tuple(
        part
        for part in path.parts
        if part not in {"", "."}
    )

    return parts or None


def _path_size(
    path: Path,
    warnings: list[str],
) -> int:
    """Return bytes without following symlinks."""

    try:
        if path.is_symlink():
            return 0

        if path.is_file():
            return int(
                path.stat().st_size
            )

        if not path.is_dir():
            return 0

    except OSError as error:
        _append_warning(
            warnings,
            f"Could not inspect {path}: {error}",
        )
        return 0

    total = 0

    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue

                    if entry.is_file(
                        follow_symlinks=False
                    ):
                        total += int(
                            entry.stat(
                                follow_symlinks=False
                            ).st_size
                        )

                    elif entry.is_dir(
                        follow_symlinks=False
                    ):
                        total += _path_size(
                            Path(entry.path),
                            warnings,
                        )

                except OSError as error:
                    _append_warning(
                        warnings,
                        f"Could not inspect "
                        f"{entry.path}: {error}",
                    )

    except OSError as error:
        _append_warning(
            warnings,
            f"Could not inspect {path}: {error}",
        )

    return total


def _relative_display(
    workspace_root: Path,
    path: Path,
) -> str:
    try:
        return path.relative_to(
            workspace_root
        ).as_posix()
    except ValueError:
        return str(path)


def _bucket(
    workspace_root: Path,
    paths: list[Path],
    warnings: list[str],
) -> StorageAuditBucket:
    unique: list[Path] = []
    seen: set[Path] = set()

    for raw in paths:
        path = Path(raw)

        if path in seen:
            continue

        seen.add(path)
        unique.append(path)

    displays = tuple(
        sorted(
            _relative_display(
                workspace_root,
                path,
            )
            for path in unique
        )
    )

    return StorageAuditBucket(
        count=len(unique),
        bytes=sum(
            _path_size(
                path,
                warnings,
            )
            for path in unique
        ),
        paths=displays,
    )


def _cleanup_candidate_size(
    path: Path,
    warnings: list[str],
) -> int | None:
    local_warnings: list[str] = []

    size = _path_size(
        path,
        local_warnings,
    )

    for warning in local_warnings:
        _append_warning(
            warnings,
            warning,
        )

    if local_warnings:
        return None

    return size


def _build_cleanup_plan(
    workspace_root: Path,
    media_root: Path,
    orphan_paths: list[Path],
    unused_html_asset_paths: list[Path],
    *,
    classification_complete: bool,
    warnings: list[str],
) -> WorkspaceStorageCleanupPlan:
    if not classification_complete:
        return WorkspaceStorageCleanupPlan()

    items_root = (
        media_root
        / "items"
    )
    assets_root = (
        media_root
        / "html-scene-assets"
    )

    media_candidates: list[
        MediaRootCleanupCandidate
    ] = []
    html_asset_candidates: list[
        HtmlAssetCleanupCandidate
    ] = []

    for candidate in orphan_paths:
        candidate = Path(candidate)

        if (
            candidate.parent != items_root
            or candidate.is_symlink()
            or not candidate.is_dir()
        ):
            _append_warning(
                warnings,
                "Historical Media cleanup candidate "
                "has an invalid managed root: "
                f"{candidate}",
            )
            return WorkspaceStorageCleanupPlan()

        size = _cleanup_candidate_size(
            candidate,
            warnings,
        )
        if size is None:
            return WorkspaceStorageCleanupPlan()

        if (
            candidate.is_symlink()
            or not candidate.is_dir()
        ):
            _append_warning(
                warnings,
                "Historical Media cleanup candidate "
                "changed during inspection: "
                f"{candidate}",
            )
            return WorkspaceStorageCleanupPlan()

        media_candidates.append(
            MediaRootCleanupCandidate(
                path=_relative_display(
                    workspace_root,
                    candidate,
                ),
                bytes=size,
            )
        )

    for candidate in unused_html_asset_paths:
        candidate = Path(candidate)

        try:
            relative = candidate.relative_to(
                assets_root
            )
        except ValueError:
            relative = None

        if (
            relative is None
            or len(relative.parts) != 2
            or assets_root.is_symlink()
            or candidate.parent.is_symlink()
            or candidate.is_symlink()
            or not candidate.is_file()
        ):
            _append_warning(
                warnings,
                "Unused CRS HTML asset cleanup candidate "
                "has an invalid managed path: "
                f"{candidate}",
            )
            return WorkspaceStorageCleanupPlan()

        size = _cleanup_candidate_size(
            candidate,
            warnings,
        )
        if size is None:
            return WorkspaceStorageCleanupPlan()

        if (
            candidate.parent.is_symlink()
            or candidate.is_symlink()
            or not candidate.is_file()
        ):
            _append_warning(
                warnings,
                "Unused CRS HTML asset cleanup candidate "
                "changed during inspection: "
                f"{candidate}",
            )
            return WorkspaceStorageCleanupPlan()

        html_asset_candidates.append(
            HtmlAssetCleanupCandidate(
                path=_relative_display(
                    workspace_root,
                    candidate,
                ),
                bytes=size,
            )
        )

    media_roots = tuple(
        sorted(
            media_candidates,
            key=lambda candidate: candidate.path,
        )
    )
    html_assets = tuple(
        sorted(
            html_asset_candidates,
            key=lambda candidate: candidate.path,
        )
    )

    return WorkspaceStorageCleanupPlan(
        classification_complete=True,
        media_roots=media_roots,
        html_assets=html_assets,
        total_candidate_bytes=(
            sum(
                candidate.bytes
                for candidate in media_roots
            )
            + sum(
                candidate.bytes
                for candidate in html_assets
            )
        ),
    )


def _read_media_index(
    index_path: Path,
    warnings: list[str],
) -> tuple[
    str,
    list[dict],
    bool,
]:
    """Read the Media index without creating or repairing it."""

    if not index_path.is_file():
        _append_warning(
            warnings,
            "Media library index is missing; "
            "Media and CRS HTML assets will not "
            "be classified as unused.",
        )
        return "missing", [], False

    try:
        payload = json.loads(
            index_path.read_text(
                encoding="utf-8"
            )
        )
    except (
        OSError,
        ValueError,
        TypeError,
        json.JSONDecodeError,
    ) as error:
        _append_warning(
            warnings,
            "Media library index could not be read; "
            "Media and CRS HTML assets will not be "
            f"classified as unused. {error}",
        )
        return "invalid", [], False

    if not isinstance(payload, dict):
        _append_warning(
            warnings,
            "Media library index has an invalid "
            "structure; unused classification "
            "was disabled.",
        )
        return "invalid", [], False

    try:
        schema_version = int(
            payload.get(
                "schema_version",
                0,
            )
            or 0
        )
    except (TypeError, ValueError):
        schema_version = -1

    items = payload.get("items")

    if (
        payload.get("format")
        != MEDIA_LIBRARY_FORMAT
        or schema_version
        != MEDIA_LIBRARY_VERSION
        or not isinstance(items, list)
    ):
        _append_warning(
            warnings,
            "Media library index has an unsupported "
            "or invalid structure; Media and CRS "
            "HTML assets will not be classified "
            "as unused.",
        )
        return "invalid", [], False

    if not all(
        isinstance(item, dict)
        for item in items
    ):
        _append_warning(
            warnings,
            "Media library index contains an invalid "
            "Media record; unused Media/asset "
            "classification was disabled.",
        )
        return "invalid", [], False

    return "ok", items, True


def _registered_media_owners(
    items: list[dict],
    warnings: list[str],
) -> tuple[set[str], bool]:
    owners: set[str] = set()
    complete = True

    for item in items:
        source = item.get("source")
        kind = str(
            item.get(
                "kind",
                "",
            )
        ).strip().casefold()

        item_id = str(
            item.get(
                "id",
                "",
            )
        ).strip()

        if not isinstance(source, dict):
            complete = False
            _append_warning(
                warnings,
                f"Media record "
                f"{item_id or '<unknown>'} "
                "has no valid source.",
            )
            continue

        managed_value = (
            source.get("root")
            if kind == "html"
            else source.get("path")
        )

        parts = _portable_parts(
            managed_value
        )

        if (
            parts is None
            or len(parts) < 2
            or parts[0] != "items"
        ):
            complete = False
            _append_warning(
                warnings,
                f"Media record "
                f"{item_id or '<unknown>'} "
                "has an unexpected managed path; "
                "unused Media/asset classification "
                "was disabled.",
            )
            continue

        owners.add(
            parts[1]
        )

    return owners, complete



def _queue_source_owner(
    source: object,
) -> str | None:
    if not isinstance(source, dict):
        return None

    source_type = str(
        source.get(
            "type",
            "",
        )
    ).strip()

    if source_type == "local_html":
        managed_value = source.get("root")
    elif source_type == "local_file":
        managed_value = source.get("path")
    else:
        return None

    parts = _portable_parts(
        managed_value
    )

    if (
        parts is None
        or len(parts) < 2
        or parts[0] != "items"
    ):
        return None

    return parts[1]


def _queue_url_owner(
    value: object,
) -> str | None:
    text = str(
        value or ""
    ).strip()

    prefix = "/user-assets/"

    if not text.startswith(prefix):
        return None

    relative = unquote(
        text.removeprefix(prefix)
    )

    parts = _portable_parts(
        relative
    )

    if (
        parts is None
        or len(parts) < 2
        or parts[0] != "items"
    ):
        return None

    return parts[1]


def _read_session_ownership(
    session_path: Path,
    warnings: list[str],
) -> tuple[
    list[dict],
    bool,
    dict,
    bool,
]:
    """Read persisted Host queue and detached Media ownership."""

    if not session_path.is_file():
        return [], True, {}, True

    try:
        payload = json.loads(
            session_path.read_text(
                encoding="utf-8"
            )
        )
    except (
        OSError,
        ValueError,
        TypeError,
        json.JSONDecodeError,
    ) as error:
        _append_warning(
            warnings,
            "Session state could not be read; "
            "orphan Media classification was "
            f"disabled. {error}",
        )
        return [], False, {}, False

    if not isinstance(payload, dict):
        _append_warning(
            warnings,
            "Session state has an invalid structure; "
            "orphan Media classification was disabled.",
        )
        return [], False, {}, False

    queue = payload.get(
        "queue",
        [],
    )
    queue_complete = True

    if not isinstance(queue, list):
        queue = []
        queue_complete = False
        _append_warning(
            warnings,
            "Session queue has an invalid structure; "
            "orphan Media classification was disabled.",
        )

    elif not all(
        isinstance(item, dict)
        for item in queue
    ):
        queue = []
        queue_complete = False
        _append_warning(
            warnings,
            "Session queue contains an invalid item; "
            "orphan Media classification was disabled.",
        )

    detached = payload.get(
        "detached_media",
        {},
    )
    detached_complete = True

    if not isinstance(detached, dict):
        detached = {}
        detached_complete = False
        _append_warning(
            warnings,
            "Session detached Media ownership has an "
            "invalid structure; orphan Media "
            "classification was disabled.",
        )

    return (
        queue,
        queue_complete,
        detached,
        detached_complete,
    )


def _detached_media_owners(
    detached_media: dict,
    warnings: list[str],
) -> tuple[set[str], bool]:
    """Return managed owners protected by the detached Media journal."""

    owners: set[str] = set()
    complete = True

    for raw_logical_id, entry in detached_media.items():
        logical_id = str(
            raw_logical_id
        ).strip()

        if (
            not logical_id
            or logical_id != raw_logical_id
            or not isinstance(entry, dict)
        ):
            complete = False
            _append_warning(
                warnings,
                "Detached Media journal contains an "
                "invalid ownership entry; orphan Media "
                "classification was disabled.",
            )
            continue

        records = entry.get(
            "records",
            {},
        )

        if not isinstance(records, dict) or not records:
            complete = False
            _append_warning(
                warnings,
                f"Detached Media ownership {logical_id} "
                "has no valid records; orphan Media "
                "classification was disabled.",
            )
            continue

        normalized: dict[str, dict] = {}
        entry_complete = True

        for raw_media_id, record in records.items():
            media_id = str(
                raw_media_id
            ).strip()

            if (
                not media_id
                or media_id != raw_media_id
                or not isinstance(record, dict)
            ):
                entry_complete = False
                _append_warning(
                    warnings,
                    f"Detached Media ownership {logical_id} "
                    "contains an invalid record; orphan "
                    "Media classification was disabled.",
                )
                continue

            try:
                normalized_record = (
                    MediaLibrary.normalize_record(
                        record
                    )
                )
            except (TypeError, ValueError):
                entry_complete = False
                _append_warning(
                    warnings,
                    f"Detached Media ownership {logical_id} "
                    "contains an invalid record; orphan "
                    "Media classification was disabled.",
                )
                continue

            if (
                str(
                    normalized_record.get(
                        "id",
                        "",
                    )
                ).strip()
                != media_id
            ):
                entry_complete = False
                _append_warning(
                    warnings,
                    f"Detached Media ownership {logical_id} "
                    "contains a record whose ID does not "
                    "match its ownership key; orphan Media "
                    "classification was disabled.",
                )
                continue

            source = normalized_record.get(
                "source",
                {},
            )
            kind = str(
                normalized_record.get(
                    "kind",
                    "",
                )
            ).strip().casefold()

            managed_value = (
                source.get("root")
                if kind == "html"
                else source.get("path")
            )
            parts = _portable_parts(
                managed_value
            )

            if (
                parts is None
                or len(parts) < 2
                or parts[0] != "items"
                or parts[1] != media_id
                or (
                    kind == "html"
                    and len(parts) != 2
                )
            ):
                entry_complete = False
                _append_warning(
                    warnings,
                    f"Detached Media record {media_id} "
                    "has an unexpected managed path; "
                    "orphan Media classification was "
                    "disabled.",
                )
                continue

            normalized[media_id] = (
                normalized_record
            )

        if not entry_complete:
            complete = False
            continue

        logical_record = normalized.get(
            logical_id
        )

        if logical_record is None:
            complete = False
            _append_warning(
                warnings,
                f"Detached Media ownership {logical_id} "
                "is missing its logical Media record; "
                "orphan Media classification was "
                "disabled.",
            )
            continue

        scene_manifest = logical_record.get(
            "crs_scene_manifest"
        )

        if isinstance(scene_manifest, dict):
            baked_id = str(
                logical_record.get(
                    "crs_scene_baked_media_id",
                    "",
                )
            ).strip()

            if (
                not baked_id
                or set(normalized)
                != {
                    logical_id,
                    baked_id,
                }
            ):
                complete = False
                _append_warning(
                    warnings,
                    f"Detached CRS Media ownership "
                    f"{logical_id} is incomplete; orphan "
                    "Media classification was disabled.",
                )
                continue

            baked_record = normalized.get(
                baked_id
            )

            if (
                not isinstance(baked_record, dict)
                or baked_record.get("kind") != "html"
                or not isinstance(
                    baked_record.get(
                        "crs_scene_bake"
                    ),
                    dict,
                )
            ):
                complete = False
                _append_warning(
                    warnings,
                    f"Detached CRS Media ownership "
                    f"{logical_id} has an invalid Bake; "
                    "orphan Media classification was "
                    "disabled.",
                )
                continue

        elif set(normalized) != {logical_id}:
            complete = False
            _append_warning(
                warnings,
                f"Detached Media ownership {logical_id} "
                "contains unexpected records; orphan "
                "Media classification was disabled.",
            )
            continue

        owners.update(
            normalized
        )

    return owners, complete


def _queue_media_owners(
    queue_items: list[dict],
    warnings: list[str],
) -> tuple[set[str], bool]:
    """Return workspace/media/items owners retained by queue occurrences."""

    owners: set[str] = set()
    complete = True

    for index, item in enumerate(
        queue_items
    ):
        content_type = str(
            item.get(
                "type",
                "",
            )
        ).strip().casefold()

        if content_type not in {
            "media",
            "announcement",
        }:
            continue

        item_owners: set[str] = set()

        snapshot = item.get(
            "source_snapshot"
        )

        snapshot_owner = (
            _queue_source_owner(
                snapshot
            )
        )

        if snapshot_owner:
            item_owners.add(
                snapshot_owner
            )

        for key in (
            "media_url",
            "video_url",
            "image_url",
            "html_url",
        ):
            url_owner = (
                _queue_url_owner(
                    item.get(key)
                )
            )

            if url_owner:
                item_owners.add(
                    url_owner
                )

        if item_owners:
            owners.update(
                item_owners
            )
            continue

        has_media_identity = bool(
            str(
                item.get(
                    "media_id",
                    "",
                )
            ).strip()
            or snapshot
            or any(
                str(
                    item.get(
                        key,
                        "",
                    )
                ).strip()
                for key in (
                    "media_url",
                    "video_url",
                    "image_url",
                    "html_url",
                )
            )
        )

        if has_media_identity:
            complete = False
            _append_warning(
                warnings,
                "Queue item "
                f"{index} has Media identity but no "
                "safe managed source; orphan Media "
                "classification was disabled.",
            )

    return owners, complete



def _runtime_media_owners(
    live_output_snapshot: dict | None,
    pending_output_item: dict | None,
    warnings: list[str],
    *,
    state_complete: bool,
) -> tuple[set[str], bool]:
    """Return managed Media owners retained by Host runtime output state."""

    if not state_complete:
        _append_warning(
            warnings,
            "Host runtime Media dependency state is unavailable; "
            "orphan Media classification was disabled.",
        )
        return set(), False

    owners: set[str] = set()
    complete = True

    if live_output_snapshot is not None:
        if not isinstance(
            live_output_snapshot,
            dict,
        ):
            _append_warning(
                warnings,
                "Host live output state has an invalid structure; "
                "orphan Media classification was disabled.",
            )
            complete = False

        else:
            for key in (
                "media_url",
                "video_url",
                "image_url",
                "html_url",
            ):
                value = str(
                    live_output_snapshot.get(
                        key,
                        "",
                    )
                ).strip()

                if not value:
                    continue

                owner = _queue_url_owner(
                    value
                )

                if owner:
                    owners.add(
                        owner
                    )
                    continue

                if value.startswith(
                    "/user-assets/items/"
                ):
                    _append_warning(
                        warnings,
                        "Host live output contains an invalid "
                        "managed Media URL; orphan Media "
                        "classification was disabled.",
                    )
                    complete = False

    if pending_output_item is not None:
        if not isinstance(
            pending_output_item,
            dict,
        ):
            _append_warning(
                warnings,
                "Pending Host output Media state has an "
                "invalid structure; orphan Media "
                "classification was disabled.",
            )
            complete = False

        else:
            (
                pending_owners,
                pending_complete,
            ) = _queue_media_owners(
                [
                    pending_output_item,
                ],
                warnings,
            )

            owners.update(
                pending_owners
            )
            complete = (
                complete
                and pending_complete
            )

    return owners, complete


def _managed_asset_reference(
    value: str,
) -> str | None:
    text = str(
        value or ""
    ).strip()

    if not text.startswith(
        _MANAGED_ASSET_PREFIX
    ):
        return None

    relative = unquote(
        text.removeprefix(
            "/user-assets/"
        )
    )

    parts = _portable_parts(
        relative
    )

    if (
        parts is None
        or len(parts) != 3
        or parts[0]
        != "html-scene-assets"
    ):
        return None

    return PurePosixPath(
        *parts
    ).as_posix()


def _collect_asset_references(
    value: object,
    references: set[str],
) -> None:
    """Recursively find managed image/audio URLs in scene values."""

    if isinstance(value, str):
        reference = (
            _managed_asset_reference(
                value
            )
        )

        if reference:
            references.add(
                reference
            )

        return

    if isinstance(value, dict):
        for child in value.values():
            _collect_asset_references(
                child,
                references,
            )

        return

    if isinstance(value, list):
        for child in value:
            _collect_asset_references(
                child,
                references,
            )


def _scan_html_assets(
    workspace_root: Path,
    media_root: Path,
    items: list[dict],
    *,
    classification_allowed: bool,
    protected_owner_names: set[str],
    warnings: list[str],
) -> tuple[
    StorageAuditBucket,
    StorageAuditBucket,
    list[Path],
    bool,
]:
    assets_root = (
        media_root
        / "html-scene-assets"
    )

    if assets_root.is_symlink():
        _append_warning(
            warnings,
            "CRS HTML asset storage is symlinked; "
            "it was not classified.",
        )
        return (
            StorageAuditBucket(),
            StorageAuditBucket(),
            [],
            False,
        )

    if not assets_root.exists():
        return (
            StorageAuditBucket(),
            StorageAuditBucket(),
            [],
            True,
        )

    if not assets_root.is_dir():
        _append_warning(
            warnings,
            "CRS HTML asset storage has an unexpected "
            f"shape: {assets_root}",
        )
        return (
            StorageAuditBucket(),
            StorageAuditBucket(),
            [],
            False,
        )

    scan_complete = True

    references: set[str] = set()

    for item in items:
        _collect_asset_references(
            item.get(
                "crs_scene_values"
            ),
            references,
        )

    referenced_paths: list[Path] = []
    unused_paths: list[Path] = []

    try:
        owner_dirs = list(
            assets_root.iterdir()
        )
    except OSError as error:
        _append_warning(
            warnings,
            f"Could not inspect "
            f"{assets_root}: {error}",
        )
        return (
            StorageAuditBucket(),
            StorageAuditBucket(),
            [],
            False,
        )

    for owner_dir in owner_dirs:
        if owner_dir.is_symlink():
            _append_warning(
                warnings,
                "Skipped symlinked CRS HTML "
                f"asset path: {owner_dir}",
            )
            scan_complete = False
            continue

        if not owner_dir.is_dir():
            _append_warning(
                warnings,
                "Unexpected CRS HTML asset entry "
                f"was not classified: {owner_dir}",
            )
            scan_complete = False
            continue

        try:
            children = list(
                owner_dir.iterdir()
            )
        except OSError as error:
            _append_warning(
                warnings,
                f"Could not inspect "
                f"{owner_dir}: {error}",
            )
            scan_complete = False
            continue

        for asset in children:
            if asset.is_symlink():
                _append_warning(
                    warnings,
                    "Skipped symlinked CRS HTML "
                    f"asset: {asset}",
                )
                scan_complete = False
                continue

            if not asset.is_file():
                _append_warning(
                    warnings,
                    "Unexpected CRS HTML asset path "
                    f"was not classified: {asset}",
                )
                scan_complete = False
                continue

            relative = asset.relative_to(
                media_root
            ).as_posix()

            if (
                relative in references
                or owner_dir.name
                in protected_owner_names
            ):
                referenced_paths.append(
                    asset
                )

            elif classification_allowed:
                unused_paths.append(
                    asset
                )

    return (
        _bucket(
            workspace_root,
            referenced_paths,
            warnings,
        ),
        _bucket(
            workspace_root,
            unused_paths,
            warnings,
        ),
        unused_paths,
        scan_complete,
    )


def audit_workspace_storage(
    workspace_root: Path,
    *,
    current_pid: int | None = None,
    queue_items: list[dict] | None = None,
    live_output_snapshot: dict | None = None,
    pending_output_item: dict | None = None,
    runtime_state_complete: bool = True,
) -> WorkspaceStorageAuditReport:
    """Inspect CRS-managed storage without modifying the workspace."""

    workspace_root = Path(
        workspace_root
    ).expanduser().resolve()

    media_root = (
        workspace_root
        / "media"
    )
    items_root = (
        media_root
        / "items"
    )
    index_path = (
        media_root
        / "media_library.json"
    )

    warnings: list[str] = []

    (
        index_status,
        items,
        index_safe,
    ) = _read_media_index(
        index_path,
        warnings,
    )

    (
        persisted_queue,
        persisted_queue_complete,
        detached_media,
        detached_source_complete,
    ) = _read_session_ownership(
        workspace_root
        / "session.json",
        warnings,
    )

    if queue_items is None:
        active_queue = persisted_queue
        queue_source_complete = (
            persisted_queue_complete
        )
    elif (
        isinstance(queue_items, list)
        and all(
            isinstance(item, dict)
            for item in queue_items
        )
    ):
        active_queue = queue_items
        queue_source_complete = True
    else:
        active_queue = []
        queue_source_complete = False
        _append_warning(
            warnings,
            "Live queue data has an invalid structure; "
            "orphan Media classification was disabled.",
        )

    (
        queue_owner_names,
        queue_ownership_complete,
    ) = _queue_media_owners(
        active_queue,
        warnings,
    )

    queue_classification_complete = (
        queue_source_complete
        and queue_ownership_complete
    )

    (
        detached_owner_names,
        detached_ownership_complete,
    ) = _detached_media_owners(
        detached_media,
        warnings,
    )

    detached_classification_complete = (
        detached_source_complete
        and detached_ownership_complete
    )

    (
        runtime_owner_names,
        runtime_ownership_complete,
    ) = _runtime_media_owners(
        live_output_snapshot,
        pending_output_item,
        warnings,
        state_complete=runtime_state_complete,
    )

    runtime_classification_complete = (
        runtime_ownership_complete
    )

    protected_owner_names = (
        queue_owner_names
        | detached_owner_names
        | runtime_owner_names
    )

    owner_names: set[str] = set()
    ownership_complete = index_safe

    if index_safe:
        (
            owner_names,
            ownership_complete,
        ) = _registered_media_owners(
            items,
            warnings,
        )

    registered_paths: list[Path] = []

    if items_root.is_symlink():
        ownership_complete = False
        _append_warning(
            warnings,
            "Media items storage is symlinked; "
            "unused Media classification was disabled.",
        )

    elif items_root.is_dir():
        for owner in sorted(
            owner_names
        ):
            candidate = (
                items_root
                / owner
            )

            if candidate.exists():
                registered_paths.append(
                    candidate
                )

    registered_media = _bucket(
        workspace_root,
        registered_paths,
        warnings,
    )

    unregistered_paths: list[Path] = []

    if (
        index_safe
        and ownership_complete
        and items_root.is_dir()
        and not items_root.is_symlink()
    ):
        try:
            children = list(
                items_root.iterdir()
            )
        except OSError as error:
            _append_warning(
                warnings,
                f"Could not inspect "
                f"{items_root}: {error}",
            )
            children = []

        for child in children:
            if child.name in owner_names:
                continue

            if child.is_symlink():
                _append_warning(
                    warnings,
                    "Skipped symlinked Media "
                    f"storage: {child}",
                )
                continue

            if (
                child.is_dir()
                or child.is_file()
            ):
                unregistered_paths.append(
                    child
                )

    unregistered_media = _bucket(
        workspace_root,
        unregistered_paths,
        warnings,
    )

    queue_referenced_paths = [
        path
        for path in unregistered_paths
        if path.name in queue_owner_names
    ]

    queue_referenced_media = _bucket(
        workspace_root,
        queue_referenced_paths,
        warnings,
    )

    detached_paths = [
        path
        for path in unregistered_paths
        if path.name in detached_owner_names
    ]

    detached_media_bucket = _bucket(
        workspace_root,
        detached_paths,
        warnings,
    )

    orphan_paths: list[Path] = []

    if (
        queue_classification_complete
        and detached_classification_complete
        and runtime_classification_complete
    ):
        orphan_paths = [
            path
            for path in unregistered_paths
            if path.name
            not in protected_owner_names
        ]

    orphan_media = _bucket(
        workspace_root,
        orphan_paths,
        warnings,
    )

    (
        referenced_html_assets,
        unused_html_assets,
        unused_html_asset_paths,
        html_asset_classification_complete,
    ) = _scan_html_assets(
        workspace_root,
        media_root,
        items,
        classification_allowed=(
            index_safe
            and ownership_complete
            and queue_classification_complete
            and detached_classification_complete
            and runtime_classification_complete
        ),
        protected_owner_names=(
            protected_owner_names
        ),
        warnings=warnings,
    )

    cleanup_classification_complete = (
        index_safe
        and ownership_complete
        and queue_classification_complete
        and detached_classification_complete
        and runtime_classification_complete
        and html_asset_classification_complete
    )

    cleanup_plan = _build_cleanup_plan(
        workspace_root,
        media_root,
        orphan_paths,
        unused_html_asset_paths,
        classification_complete=(
            cleanup_classification_complete
        ),
        warnings=warnings,
    )

    runtime_root = (
        workspace_root
        / ".cef_runtime"
    )

    process_id = (
        os.getpid()
        if current_pid is None
        else int(current_pid)
    )

    current_process_root = (
        runtime_root
        / f"process-{process_id}"
    )

    cef_current_process_bytes = 0
    cef_other_process_bytes = 0

    if runtime_root.is_symlink():
        _append_warning(
            warnings,
            "CEF runtime storage is symlinked; "
            "it was not measured.",
        )

    elif runtime_root.is_dir():
        if current_process_root.exists():
            cef_current_process_bytes = (
                _path_size(
                    current_process_root,
                    warnings,
                )
            )

        try:
            runtime_entries = list(
                runtime_root.iterdir()
            )
        except OSError as error:
            _append_warning(
                warnings,
                f"Could not inspect "
                f"{runtime_root}: {error}",
            )
            runtime_entries = []

        for entry in runtime_entries:
            if (
                entry == current_process_root
                or not entry.name.startswith(
                    "process-"
                )
            ):
                continue

            if entry.is_symlink():
                _append_warning(
                    warnings,
                    "Skipped symlinked CEF "
                    f"runtime: {entry}",
                )
                continue

            if entry.is_dir():
                cef_other_process_bytes += (
                    _path_size(
                        entry,
                        warnings,
                    )
                )

    candidate_unused_bytes = 0

    if (
        index_safe
        and ownership_complete
        and queue_classification_complete
        and detached_classification_complete
        and runtime_classification_complete
    ):
        candidate_unused_bytes = (
            orphan_media.bytes
            + unused_html_assets.bytes
        )

    return WorkspaceStorageAuditReport(
        index_status=index_status,
        registered_media=registered_media,
        unregistered_media=unregistered_media,
        queue_referenced_media=(
            queue_referenced_media
        ),
        detached_media=(
            detached_media_bucket
        ),
        orphan_media=orphan_media,
        referenced_html_assets=(
            referenced_html_assets
        ),
        unused_html_assets=(
            unused_html_assets
        ),
        cef_current_process_bytes=(
            cef_current_process_bytes
        ),
        cef_other_process_bytes=(
            cef_other_process_bytes
        ),
        candidate_unused_bytes=(
            candidate_unused_bytes
        ),
        cleanup_plan=cleanup_plan,
        warnings=tuple(
            warnings
        ),
    )

def _validate_cleanup_plan_targets(
    workspace_root: Path,
    cleanup_plan: WorkspaceStorageCleanupPlan,
) -> tuple[
    list[tuple[MediaRootCleanupCandidate, Path]],
    list[tuple[HtmlAssetCleanupCandidate, Path]],
]:
    if not isinstance(
        cleanup_plan,
        WorkspaceStorageCleanupPlan,
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup requires a cleanup plan"
        )

    if cleanup_plan.classification_complete is not True:
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup plan classification is incomplete"
        )

    if (
        not isinstance(cleanup_plan.media_roots, tuple)
        or not isinstance(cleanup_plan.html_assets, tuple)
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup plan has an invalid target collection"
        )

    if (
        isinstance(cleanup_plan.total_candidate_bytes, bool)
        or not isinstance(
            cleanup_plan.total_candidate_bytes,
            int,
        )
        or cleanup_plan.total_candidate_bytes < 0
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup plan has an invalid byte total"
        )

    media_root = (
        workspace_root
        / "media"
    )
    items_root = (
        media_root
        / "items"
    )
    assets_root = (
        media_root
        / "html-scene-assets"
    )

    if (
        media_root.is_symlink()
        or items_root.is_symlink()
        or assets_root.is_symlink()
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup managed storage is symlinked"
        )

    if (
        media_root.exists()
        and not media_root.is_dir()
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup Media storage has an invalid shape"
        )

    if (
        items_root.exists()
        and not items_root.is_dir()
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup Media items storage has an invalid shape"
        )

    if (
        assets_root.exists()
        and not assets_root.is_dir()
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup HTML asset storage has an invalid shape"
        )

    seen_paths: set[str] = set()
    expected_total = 0

    media_targets: list[
        tuple[MediaRootCleanupCandidate, Path]
    ] = []

    for candidate in cleanup_plan.media_roots:
        if not isinstance(
            candidate,
            MediaRootCleanupCandidate,
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup contains an invalid Media target"
            )

        if (
            not isinstance(candidate.path, str)
            or isinstance(candidate.bytes, bool)
            or not isinstance(candidate.bytes, int)
            or candidate.bytes < 0
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup contains malformed Media target data"
            )

        parts = _portable_parts(
            candidate.path
        )

        if (
            parts is None
            or len(parts) != 3
            or parts[0] != "media"
            or parts[1] != "items"
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup Media target is outside managed storage"
            )

        canonical = PurePosixPath(
            *parts
        ).as_posix()

        if canonical != candidate.path:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup Media target is not canonical"
            )

        if canonical in seen_paths:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup contains duplicate targets"
            )
        seen_paths.add(canonical)

        target = workspace_root.joinpath(
            *parts
        )

        if target.parent != items_root:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup Media target is not a direct managed root"
            )

        if target.is_symlink():
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup Media target is symlinked"
            )

        if (
            target.exists()
            and not target.is_dir()
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup Media target is not a directory"
            )

        if target.exists():
            local_warnings: list[str] = []
            actual_bytes = _path_size(
                target,
                local_warnings,
            )

            if (
                local_warnings
                or actual_bytes != candidate.bytes
            ):
                raise WorkspaceStorageCleanupError(
                    "Workspace cleanup Media target changed "
                    "since the plan was created"
                )

        expected_total += candidate.bytes
        media_targets.append(
            (
                candidate,
                target,
            )
        )

    html_targets: list[
        tuple[HtmlAssetCleanupCandidate, Path]
    ] = []

    for candidate in cleanup_plan.html_assets:
        if not isinstance(
            candidate,
            HtmlAssetCleanupCandidate,
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup contains an invalid HTML asset target"
            )

        if (
            not isinstance(candidate.path, str)
            or isinstance(candidate.bytes, bool)
            or not isinstance(candidate.bytes, int)
            or candidate.bytes < 0
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup contains malformed HTML asset target data"
            )

        parts = _portable_parts(
            candidate.path
        )

        if (
            parts is None
            or len(parts) != 4
            or parts[0] != "media"
            or parts[1] != "html-scene-assets"
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset target is outside managed storage"
            )

        canonical = PurePosixPath(
            *parts
        ).as_posix()

        if canonical != candidate.path:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset target is not canonical"
            )

        if canonical in seen_paths:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup contains duplicate targets"
            )
        seen_paths.add(canonical)

        owner_root = (
            assets_root
            / parts[2]
        )
        target = (
            owner_root
            / parts[3]
        )

        if owner_root.is_symlink():
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset owner is symlinked"
            )

        if (
            owner_root.exists()
            and not owner_root.is_dir()
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset owner has an invalid shape"
            )

        if target.is_symlink():
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset target is symlinked"
            )

        if (
            target.exists()
            and not target.is_file()
        ):
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset target is not a file"
            )

        if target.exists():
            try:
                actual_bytes = int(
                    target.stat().st_size
                )
            except OSError as error:
                raise WorkspaceStorageCleanupError(
                    "Workspace cleanup HTML asset target "
                    "could not be inspected"
                ) from error

            if actual_bytes != candidate.bytes:
                raise WorkspaceStorageCleanupError(
                    "Workspace cleanup HTML asset target changed "
                    "since the plan was created"
                )

        expected_total += candidate.bytes
        html_targets.append(
            (
                candidate,
                target,
            )
        )

    if expected_total != cleanup_plan.total_candidate_bytes:
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup plan byte total does not match its targets"
        )

    return (
        media_targets,
        html_targets,
    )


def apply_workspace_cleanup_plan(
    workspace_root: Path,
    cleanup_plan: WorkspaceStorageCleanupPlan,
    *,
    queue_items: list[dict],
    live_output_snapshot: dict,
    pending_output_item: dict | None,
    runtime_state_complete: bool,
    current_pid: int | None = None,
) -> bool:
    """Delete only exact historical targets from a trusted cleanup plan.

    The complete supplied target set is validated before mutation. Existing
    targets must also remain cleanup candidates in a fresh audit using current
    Host runtime ownership state. Missing targets are treated as already
    reclaimed so an interrupted cleanup can be retried safely.
    """

    workspace_root = Path(
        workspace_root
    ).expanduser().resolve()

    if not isinstance(queue_items, list) or not all(
        isinstance(item, dict)
        for item in queue_items
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup requires complete Host queue state"
        )

    if not isinstance(
        live_output_snapshot,
        dict,
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup requires complete Host live output state"
        )

    if pending_output_item is not None and not isinstance(
        pending_output_item,
        dict,
    ):
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup has invalid pending Host output state"
        )

    if runtime_state_complete is not True:
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup requires complete Host runtime state"
        )

    (
        media_targets,
        html_targets,
    ) = _validate_cleanup_plan_targets(
        workspace_root,
        cleanup_plan,
    )

    existing_media = [
        (candidate, target)
        for candidate, target in media_targets
        if target.exists()
    ]
    existing_html = [
        (candidate, target)
        for candidate, target in html_targets
        if target.exists()
    ]

    # Retry-safe no-op: every requested target is already gone.
    if not existing_media and not existing_html:
        return True

    fresh_report = audit_workspace_storage(
        workspace_root,
        current_pid=current_pid,
        queue_items=queue_items,
        live_output_snapshot=(
            live_output_snapshot
        ),
        pending_output_item=(
            pending_output_item
        ),
        runtime_state_complete=True,
    )

    fresh_plan = fresh_report.cleanup_plan

    if fresh_plan.classification_complete is not True:
        raise WorkspaceStorageCleanupError(
            "Workspace cleanup could not confirm current ownership state"
        )

    fresh_media = {
        candidate.path: candidate.bytes
        for candidate in fresh_plan.media_roots
    }
    fresh_html = {
        candidate.path: candidate.bytes
        for candidate in fresh_plan.html_assets
    }

    for candidate, target in existing_media:
        if (
            not target.exists()
            or fresh_media.get(
                candidate.path
            ) != candidate.bytes
        ):
            if not target.exists():
                continue

            raise WorkspaceStorageCleanupError(
                "Workspace cleanup Media target is no longer reclaimable"
            )

    for candidate, target in existing_html:
        if (
            not target.exists()
            or fresh_html.get(
                candidate.path
            ) != candidate.bytes
        ):
            if not target.exists():
                continue

            raise WorkspaceStorageCleanupError(
                "Workspace cleanup HTML asset target is no longer reclaimable"
            )

    # Revalidate the complete set immediately before the first mutation.
    (
        media_targets,
        html_targets,
    ) = _validate_cleanup_plan_targets(
        workspace_root,
        cleanup_plan,
    )

    for _, target in html_targets:
        if not target.exists():
            continue

        try:
            target.unlink()
        except OSError as error:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup could not remove HTML asset "
                f"{target}"
            ) from error

    for _, target in media_targets:
        if not target.exists():
            continue

        try:
            shutil.rmtree(
                target
            )
        except OSError as error:
            raise WorkspaceStorageCleanupError(
                "Workspace cleanup could not remove Media root "
                f"{target}"
            ) from error

    return True
