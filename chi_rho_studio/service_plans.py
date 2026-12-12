from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .bible_messages import BibleMessage, bible_message_text
from .book_data import NEW_TESTAMENT_BOOK_CODES, OLD_TESTAMENT_BOOK_CODES
from .database import BibleDatabase, PACKAGED_BIBLE_UNAVAILABLE, packaged_bible_content_fingerprint
from .hymn_database import hymn_identity_fingerprint
from .media_library import MediaLibraryError, html_media_audio_capable
from .html_view_state import preset_default, view_definition
from .queue_media_readiness import (
    UNRESOLVED_MEDIA_IDENTITY,
    matching_preserved_media_record,
    media_record_matches,
    portable_media_identity,
)
from .queue_thumbnails import (
    MAX_QUEUE_THUMBNAIL_BYTES,
    occurrence_id,
    read_occurrence_thumbnail_bytes,
    thumbnail_archive_name,
    thumbnail_bytes_are_valid,
)

SERVICE_PLAN_FORMAT = "chi-rho-service-plan"
SERVICE_PLAN_VERSION = 1
SERVICE_PLAN_EXTENSION = ".chirho"
CSV_FIELDS = (
    "type",
    "reference",
    "title",
    "translation",
    "notes",
    "payload_json",
)


class ServicePlanError(RuntimeError):
    def __init__(self, *messages):
        self.messages = messages
        super().__init__("\n".join(str(message) for message in messages))

    def localized(self, translator) -> str:
        return "\n".join(str(bible_message_text(translator, message)) for message in self.messages)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_slug(value: object, fallback: str = "asset") -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value)).strip(".-_").lower()
    return slug or fallback


def _atomic_replace(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    source.replace(target)


def _json_bytes(payload: object) -> bytes:
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def _canonical_json_bytes(payload: object) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_sha256(root: Path) -> str:
    root = Path(root).resolve()
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def _queue_without_runtime_state(
    queue: object,
    *,
    preserve_guest_media: bool = False,
    preserve_bible_sources: bool = False,
    preserve_hymn_sources: bool = False,
    preserve_guest_bible_bindings: bool = False,
    preserve_guest_bible_edits: bool = False,
) -> list:
    """Return a plan-equivalent queue without live operator-only state."""
    value = copy.deepcopy(queue if isinstance(queue, list) else [])
    for item in value:
        if not isinstance(item, dict):
            continue
        item.pop("_runtime_opening_passage_last_active_verse_index", None)
        item.pop("_runtime_opening_passage_last_active_verse", None)
        item.pop("_runtime_opening_passage_last_parallel_verse", None)
        item.pop("_runtime_text_visible_steps", None)
        item.pop("html_view_key", None)
        item.pop("html_view_schema", None)
        item.pop("_runtime_html_view", None)
        if not preserve_guest_media:
            item.pop("_guest_media", None)
        if not preserve_bible_sources:
            item.pop("_bible_source", None)
            item.pop("_parallel_bible_source", None)
        if not preserve_guest_bible_bindings:
            item.pop(GUEST_PRIMARY_BIBLE_BINDING, None)
            item.pop(GUEST_PARALLEL_BIBLE_BINDING, None)
        if not preserve_guest_bible_edits:
            item.pop(GUEST_BIBLE_EDITION_EDITS, None)
        if not preserve_hymn_sources:
            item.pop("_hymn_source", None)
    return value


def queue_digest(queue: object) -> str:
    # Live Opening Passage resume position is session state, not a Service Plan
    # edit. Navigating during a service must not make the reusable plan dirty.
    return hashlib.sha256(
        _canonical_json_bytes(_queue_without_runtime_state(queue, preserve_guest_bible_edits=True))
    ).hexdigest()


def normalized_plan_path(path: Path) -> Path:
    path = Path(path).expanduser()
    if path.suffix.casefold() != SERVICE_PLAN_EXTENSION:
        path = path.with_suffix(SERVICE_PLAN_EXTENSION)
    return path.resolve()


def suggested_plan_filename(name: str) -> str:
    base = re.sub(r"[\\/:*?\"<>|]+", "-", str(name)).strip(" .-")
    return f"{base or 'Service Plan'}{SERVICE_PLAN_EXTENSION}"


def _zip_member_is_safe(name: str) -> bool:
    normalized = str(name).replace("\\", "/")
    path = PurePosixPath(normalized)
    return bool(normalized) and not path.is_absolute() and ".." not in path.parts


def _validate_archive_members(archive: zipfile.ZipFile) -> None:
    seen: set[str] = set()
    for info in archive.infolist():
        if not _zip_member_is_safe(info.filename):
            raise ServicePlanError(
                f"The Service Plan contains an unsafe path: {info.filename}"
            )
        normalized = info.filename.replace("\\", "/").rstrip("/").casefold()
        if normalized in seen:
            raise ServicePlanError(
                f"The Service Plan contains a duplicate path: {info.filename}"
            )
        seen.add(normalized)
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise ServicePlanError(
                f"The Service Plan contains an unsupported symbolic link: {info.filename}"
            )


def _read_json_member(archive: zipfile.ZipFile, name: str) -> object:
    try:
        raw = archive.read(name)
    except KeyError as error:
        raise ServicePlanError(f"The Service Plan is missing {name}.") from error
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        raise ServicePlanError(f"The Service Plan contains invalid {name}.") from error


def _manifest_from_archive(archive: zipfile.ZipFile) -> dict:
    manifest = _read_json_member(archive, "manifest.json")
    if not isinstance(manifest, dict):
        raise ServicePlanError("The Service Plan manifest must be an object.")
    if manifest.get("format") != SERVICE_PLAN_FORMAT:
        raise ServicePlanError("The selected file is not a Chi Rho Studio Service Plan.")
    try:
        schema_version = int(manifest.get("schema_version", 0))
    except (TypeError, ValueError) as error:
        raise ServicePlanError(
            "The Service Plan manifest has an invalid format version."
        ) from error
    if schema_version != SERVICE_PLAN_VERSION:
        raise ServicePlanError(
            "This Service Plan uses an unsupported format version."
        )
    return manifest


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def read_service_plan_info(path: Path) -> dict:
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ServicePlanError(f"The Service Plan could not be found:\n\n{path}")
    if not zipfile.is_zipfile(path):
        raise ServicePlanError("The selected .chirho file is not a valid ZIP package.")
    try:
        with zipfile.ZipFile(path, "r") as archive:
            _validate_archive_members(archive)
            manifest = _manifest_from_archive(archive)
    except (OSError, zipfile.BadZipFile) as error:
        raise ServicePlanError(f"The Service Plan could not be read: {error}") from error
    return {
        "path": path,
        "name": str(manifest.get("name", "")).strip() or path.stem,
        "queue_count": int(manifest.get("queue_count", 0)),
        "created_at": str(manifest.get("created_at", "")),
        "modified_at": str(manifest.get("modified_at", "")),
        "required_translations": _string_list(manifest.get("required_translations")),
        "owner_workspace_id": str(manifest.get("owner_workspace_id", "")).strip(),
    }


def _collect_required_translations(queue: list[dict]) -> list[str]:
    values: set[str] = set()
    for item in queue:
        if not isinstance(item, dict) or str(item.get("type", "")).casefold() != "bible":
            continue
        translation = str(item.get("translation", "")).strip()
        if translation:
            values.add(translation)
        parallel = str(item.get("parallel_source", "")).strip()
        if parallel and parallel != "ORIGINAL":
            values.add(parallel)
    return sorted(values, key=str.casefold)


def _emit_save_progress(progress, phase: str, **values) -> None:
    if progress is None:
        return
    payload = {
        "phase": str(phase),
        "label": str(values.get("label", "")),
        "bytes_done": int(values.get("bytes_done", 0) or 0),
        "bytes_total": int(values.get("bytes_total", 0) or 0),
        "asset_index": int(values.get("asset_index", 0) or 0),
        "asset_total": int(values.get("asset_total", 0) or 0),
    }
    progress(payload)


def _emit_load_progress(progress, phase: str, **values) -> None:
    if progress is None:
        return
    payload = {
        "phase": str(phase),
        "label": str(values.get("label", "")),
        "bytes_done": int(values.get("bytes_done", 0) or 0),
        "bytes_total": int(values.get("bytes_total", 0) or 0),
        "asset_index": int(values.get("asset_index", 0) or 0),
        "asset_total": int(values.get("asset_total", 0) or 0),
    }
    progress(payload)


def _archive_stream(
    archive: zipfile.ZipFile,
    source: Path,
    archive_name: str,
    *,
    compress_type: int,
    digest,
    bytes_written,
) -> None:
    info = zipfile.ZipInfo.from_file(source, arcname=archive_name)
    info.compress_type = compress_type
    with source.open("rb") as input_file, archive.open(
        info, "w", force_zip64=True
    ) as output_file:
        for chunk in iter(lambda: input_file.read(4 * 1024 * 1024), b""):
            output_file.write(chunk)
            digest.update(chunk)
            bytes_written(len(chunk))


def _archive_html_tree_streamed(
    archive: zipfile.ZipFile,
    files: list[tuple[Path, str]],
    archive_root: str,
    *,
    bytes_written,
) -> tuple[list[str], str]:
    digest = hashlib.sha256()
    written: list[str] = []
    for source, relative in files:
        relative_bytes = relative.encode("utf-8")
        digest.update(len(relative_bytes).to_bytes(8, "big"))
        digest.update(relative_bytes)
        archive_name = f"{archive_root}/{relative}"
        _archive_stream(
            archive,
            source,
            archive_name,
            compress_type=zipfile.ZIP_DEFLATED,
            digest=digest,
            bytes_written=bytes_written,
        )
        written.append(archive_name)
    return written, digest.hexdigest()


VISUAL_COMPONENT_TYPES = {"background", "card"}
VISUAL_IMAGE_TYPES = {"background_image", "card_image"}
VISUAL_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_PRESENTATION_VISUAL_BYTES = 512 * 1024 * 1024


def _safe_visual_id(value: object) -> str:
    text = str(value or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", text):
        raise ServicePlanError(
            f"Invalid presentation visual identifier: {text or '(empty)'}"
        )
    return text


def _prepare_visual_resources(value: object) -> dict:
    """Validate the local visual-resource snapshot used by Service Plan save."""

    result = {
        "components": [],
        "images": [],
        "component_metadata": [],
        "image_items": [],
    }

    if value is None:
        return result
    if not isinstance(value, dict):
        raise ServicePlanError(
            "Service Plan visual resources must be an object."
        )

    seen: set[tuple[str, str]] = set()

    raw_components = value.get("components", [])
    if not isinstance(raw_components, list):
        raise ServicePlanError(
            "Service Plan visual component list is invalid."
        )

    for raw in raw_components:
        if not isinstance(raw, dict):
            continue

        package_type = str(
            raw.get("package_type", "")
        ).strip().casefold()
        if package_type not in VISUAL_COMPONENT_TYPES:
            continue

        component_id = _safe_visual_id(raw.get("id"))
        key = (package_type, component_id)
        if key in seen:
            continue

        root = Path(str(raw.get("root", ""))).expanduser()
        try:
            root = root.resolve()
        except (OSError, RuntimeError):
            continue

        manifest = root / "manifest.json"
        if not root.is_dir() or not manifest.is_file():
            continue

        files: list[tuple[Path, str]] = []
        for source in sorted(root.rglob("*")):
            if not source.is_file() or source.is_symlink():
                continue
            try:
                relative = source.relative_to(root).as_posix()
            except ValueError:
                continue
            files.append((source, relative))

        if not files:
            continue

        metadata = raw.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}

        cleaned_metadata = {}
        for field in (
            "name",
            "author",
            "description",
            "keywords",
            "enabled",
            "visual_defaults",
        ):
            if field in metadata:
                cleaned_metadata[field] = copy.deepcopy(
                    metadata[field]
                )

        result["components"].append(
            {
                "package_type": package_type,
                "id": component_id,
                "files": files,
            }
        )
        result["component_metadata"].append(
            {
                "package_type": package_type,
                "id": component_id,
                "metadata": cleaned_metadata,
            }
        )
        seen.add(key)

    raw_images = value.get("images", [])
    if not isinstance(raw_images, list):
        raise ServicePlanError(
            "Service Plan visual image list is invalid."
        )

    for raw in raw_images:
        if not isinstance(raw, dict):
            continue

        package_type = str(
            raw.get("package_type", "")
        ).strip().casefold()
        if package_type not in VISUAL_IMAGE_TYPES:
            continue

        image_id = _safe_visual_id(raw.get("id"))
        key = (package_type, image_id)
        if key in seen:
            continue

        source_path = Path(
            str(raw.get("source_path", ""))
        ).expanduser()
        try:
            source_path = source_path.resolve()
        except (OSError, RuntimeError):
            continue

        suffix = source_path.suffix.casefold()
        if (
            not source_path.is_file()
            or source_path.is_symlink()
            or suffix not in VISUAL_IMAGE_SUFFIXES
        ):
            continue

        filename = f"{image_id}{suffix}"
        image_file = (
            f"image_assets/{package_type}/{filename}"
        )

        record = raw.get("record", {})
        if not isinstance(record, dict):
            record = {}

        try:
            order = max(
                1,
                min(9999, int(record.get("order", 1000))),
            )
        except (TypeError, ValueError):
            order = 1000

        keywords = record.get("keywords", [])
        if not isinstance(keywords, list):
            keywords = []

        image_item = {
            "id": image_id,
            "package_type": package_type,
            "name": (
                str(record.get("name", image_id)).strip()
                or image_id
            ),
            "author": str(record.get("author", "")).strip(),
            "description": str(
                record.get("description", "")
            ).strip(),
            "keywords": [
                str(value).strip()
                for value in keywords
                if str(value).strip()
            ],
            "order": order,
            "enabled": bool(record.get("enabled", True)),
            "image_file": image_file,
            **{key: record[key] for key in (
                "content_source", "license", "attribution", "collection_id", "collection_title",
                "collection_version", "built_by", "width", "height", "published_title"
            ) if key in record},
        }

        result["images"].append(
            {
                "package_type": package_type,
                "id": image_id,
                "source_path": source_path,
                "image_file": image_file,
            }
        )
        result["image_items"].append(image_item)
        seen.add(key)

    return result


def _extract_archive_tree(
    archive: zipfile.ZipFile,
    archive_root: str,
    target_root: Path,
) -> bool:
    prefix = str(archive_root).strip().rstrip("/") + "/"
    if not prefix or not _zip_member_is_safe(prefix):
        raise ServicePlanError(
            "The Service Plan presentation asset root is invalid."
        )

    target_root = Path(target_root).expanduser().resolve()
    target_root.mkdir(parents=True, exist_ok=True)

    found = False
    total = 0

    for info in archive.infolist():
        if info.is_dir() or not info.filename.startswith(prefix):
            continue

        relative_text = info.filename[len(prefix):]
        relative = PurePosixPath(relative_text)

        if (
            not relative.parts
            or relative.is_absolute()
            or ".." in relative.parts
        ):
            raise ServicePlanError(
                f"Unsafe presentation asset path: {info.filename}"
            )

        total += max(0, int(info.file_size))
        if total > MAX_PRESENTATION_VISUAL_BYTES:
            raise ServicePlanError(
                "The Service Plan presentation assets are too large."
            )

        destination = target_root.joinpath(*relative.parts)

        try:
            destination.resolve().relative_to(target_root)
        except ValueError as error:
            raise ServicePlanError(
                f"Unsafe presentation asset path: {info.filename}"
            ) from error

        _extract_file_member(
            archive,
            info.filename,
            destination,
        )
        found = True

    return found


def _asset_id_for(media_id: str, used: set[str]) -> str:
    base = _safe_slug(media_id, "media")
    candidate = base
    counter = 2
    while candidate in used:
        candidate = f"{base}-{counter}"
        counter += 1
    used.add(candidate)
    return candidate


PACKAGED_PARALLEL_BIBLE_UNAVAILABLE = "packaged_parallel_bible_unavailable"
ORIGINAL_BIBLE_SOURCE = "original_bible_source"
GUEST_BIBLE_EDITION_EDITS = "_runtime_guest_bible_edition_edits"
GUEST_PRIMARY_BIBLE_BINDING = "_runtime_guest_primary_bible_binding"
GUEST_PARALLEL_BIBLE_BINDING = "_runtime_guest_parallel_bible_binding"


MAX_PACKAGED_BIBLE_BYTES = 96 * 1024 * 1024


def _packaged_translation_id(database, abbreviation: str) -> int:
    wanted = str(abbreviation or "").strip().casefold()
    if not wanted:
        raise KeyError(abbreviation)
    for row in database.translations():
        if str(row["abbreviation"]).strip().casefold() == wanted:
            return int(row["id"])
    raise KeyError(abbreviation)


def _verses_fit_bible_asset_v1(rows) -> bool:
    # v1 readers require unique numeric anchors and replay in numeric order.
    anchors = {(row[0], row[3], row[4]) for row in rows}
    order = [(row[2], row[3], row[4]) for row in rows]
    return len(anchors) == len(rows) and order == sorted(order)


def _bible_asset_message(key: str, template: str, **values) -> BibleMessage:
    return BibleMessage(f"service_plan_bibles.{key}", template, **values)


def _packaged_bible_payload(database, translation_id: int) -> dict:
    return _packaged_bible_payload_from_snapshot(*database.packaged_bible_snapshot(translation_id))


def _packaged_bible_payload_from_snapshot(metadata, rows) -> dict:
    if not rows:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_empty_export", "The Bible has no stored verse records.",
        ))
    return {
        "format": "chi-rho-service-plan-bible",
        "schema_version": 1 if _verses_fit_bible_asset_v1(rows) else 2,
        "metadata": metadata,
        # Both versions carry the full raw record. V2 makes list order the
        # authoritative sequence, including repeated numeric anchors.
        "verses": [list(row) for row in rows],
    }


def _packaged_bible_fingerprint(payload: dict) -> str:
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def _prepare_packaged_bible_assets(
    queue: list[dict],
    presentation: dict,
    bible_database,
    guest_bible_database=None,
    guest_bible_assets: dict | None = None,
) -> tuple[list[dict], list[str], list[str]]:
    if bible_database is None and guest_bible_database is None and guest_bible_assets is None:
        return [], [], []

    assets_by_fingerprint: dict[str, dict] = {}
    resolved = {}
    missing: list[str] = []
    missing_carried: list[str] = []
    required_assets: set[str] = set()

    def database_for_source(source: str):
        return guest_bible_database if source == "guest" else bible_database

    def resolve(abbreviation: str, source: str, binding=None, *, optional=False) -> str:
        absent = missing_carried if optional else missing
        key = (source, abbreviation.casefold(), binding)
        if key in resolved:
            return resolved[key]
        resolved[key] = ""
        database = database_for_source(source)
        label = _bible_asset_message(
            "guest_label", "{abbreviation} [Guest]", abbreviation=abbreviation,
        ) if source == "guest" else abbreviation
        changed_edition = _bible_asset_message(
            "save_bound_edition_unavailable",
            "The bound edition is no longer available or no longer matches.",
        )
        try:
            if isinstance(binding, str):
                expected = (guest_bible_assets or {}).get(binding)
                if not expected or not database or source != "guest" or abbreviation != expected["target"]:
                    raise ServicePlanError(changed_edition)
                try:
                    translation_id = _packaged_translation_id(database, expected["target"])
                    metadata, rows = database.packaged_bible_snapshot(translation_id)
                except KeyError as error:
                    raise ServicePlanError(changed_edition) from error
                if not BibleDatabase.exact_packaged_bible_matches(
                    metadata, rows, expected["metadata"], expected["rows"],
                ):
                    raise ServicePlanError(changed_edition)
                payload = _packaged_bible_payload_from_snapshot(metadata, rows)
            elif binding is not None:
                translation_id, stamp = binding
                if not database:
                    raise ServicePlanError(changed_edition)
                try:
                    metadata, rows = database.packaged_bible_snapshot(
                        translation_id, expected_installation=stamp,
                    )
                except KeyError as error:
                    raise ServicePlanError(changed_edition) from error
                if metadata["abbreviation"] != abbreviation:
                    raise ServicePlanError(changed_edition)
                payload = _packaged_bible_payload_from_snapshot(metadata, rows)
            else:
                if not database:
                    absent.append(label)
                    return ""
                payload = _packaged_bible_payload(database, _packaged_translation_id(database, abbreviation))
            encoded = _canonical_json_bytes(payload)
            if len(encoded) > MAX_PACKAGED_BIBLE_BYTES:
                raise ServicePlanError(_bible_asset_message(
                    "embedded_asset_export_too_large", "The embedded Bible exceeds the archive size limit.",
                ))
        except (KeyError, TypeError, ValueError, OSError, sqlite3.Error, ServicePlanError) as error:
            reason = error.messages[0] if isinstance(error, ServicePlanError) else str(error)
            absent.append(_bible_asset_message("save_detail", "{bible}: {reason}", bible=label, reason=reason))
            return ""
        fingerprint = hashlib.sha256(encoded).hexdigest()
        asset = assets_by_fingerprint.get(fingerprint)
        if asset is None:
            metadata = payload["metadata"]
            asset_id = f"bible-{fingerprint[:20]}"
            asset = {
                "asset_id": asset_id, "abbreviation": metadata["abbreviation"],
                "name": metadata["name"], "fingerprint_sha256": fingerprint,
                "archive_path": f"assets/bibles/{asset_id}.json", "payload": encoded,
            }
            assets_by_fingerprint[fingerprint] = asset
        resolved[key] = str(asset["asset_id"])
        return resolved[key]

    def link(item, abbreviation, source_field, binding_field, link_field, unavailable_field):
        source = str(item.get(source_field) or "host").strip().casefold()
        binding = item.pop(binding_field, None)
        if isinstance(binding, str):
            required_assets.add(binding)
        if item.get(unavailable_field):
            missing.append(abbreviation or binding or _bible_asset_message(
                "save_bound_edition_unavailable",
                "The bound edition is no longer available or no longer matches.",
            ))
        elif abbreviation:
            if asset_id := resolve(abbreviation, source, binding):
                item[link_field] = asset_id
            else:
                item[unavailable_field] = True
        return source

    original_settings = {
        "ot": str(presentation.get("original_text_ot_source", "WLC") or "WLC").strip(),
        "nt": str(presentation.get("original_text_nt_source", "TR") or "TR").strip(),
    }
    uses_original = False
    for item in queue:
        if not isinstance(item, dict) or str(item.get("type", "")).casefold() != "bible":
            continue

        item.pop("packaged_bible_asset", None)
        item.pop("packaged_parallel_bible_asset", None)
        link(item, str(item.get("translation", "")).strip(), "_bible_source",
             GUEST_PRIMARY_BIBLE_BINDING, "packaged_bible_asset", PACKAGED_BIBLE_UNAVAILABLE)

        display_mode = str(item.get("display_mode", "single") or "single").casefold()
        if display_mode not in {"parallel", "original"}:
            item.pop(GUEST_PARALLEL_BIBLE_BINDING, None)
            continue
        parallel = str(item.get("parallel_source", "")).strip()
        if display_mode == "original":
            uses_original = True
            book = str(item.get("book_code", "")).upper()
            testament = "ot" if book in OLD_TESTAMENT_BOOK_CODES else "nt" if book in NEW_TESTAMENT_BOOK_CODES else ""
            parallel = str(item.get(ORIGINAL_BIBLE_SOURCE) or original_settings.get(testament, "")).strip()
            if parallel:
                item[ORIGINAL_BIBLE_SOURCE] = parallel
        source = link(
            item, "" if parallel == "ORIGINAL" else parallel, "_parallel_bible_source",
            GUEST_PARALLEL_BIBLE_BINDING, "packaged_parallel_bible_asset", PACKAGED_PARALLEL_BIBLE_UNAVAILABLE,
        )
        if "packaged_parallel_bible_asset" in item and guest_bible_assets is None:
            captured = item.get("parallel")
            if not isinstance(captured, dict) or not captured.get("verses"):
                cached = database_for_source(source).parallel_passage(item, parallel)
                if cached:
                    item["parallel"] = cached

    if guest_bible_assets is not None:
        for asset_id, asset in guest_bible_assets.items():
            if asset_id not in required_assets:
                resolve(asset["target"] or asset["metadata"]["abbreviation"], "guest", asset_id, optional=True)
    elif uses_original:
        # Host saves continue to carry both configured Original mode resources.
        for abbreviation in original_settings.values():
            source = "host"
            if guest_bible_database is not None:
                try:
                    _packaged_translation_id(guest_bible_database, abbreviation)
                except KeyError:
                    pass
                else:
                    source = "guest"
            resolve(abbreviation, source)

    assets = list(assets_by_fingerprint.values())
    assets.sort(key=lambda item: (str(item.get("abbreviation", "")).casefold(), str(item.get("asset_id", ""))))
    return assets, list(dict.fromkeys(missing)), list(dict.fromkeys(missing_carried))



def _decode_packaged_bible(archive, asset, asset_id):
    member = str(asset.get("archive_path", "")).strip()
    if not member:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_missing_member", "the archive member is missing",
        ))
    try:
        info = archive.getinfo(member)
    except KeyError as error:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_missing_member", "the archive member is missing",
        )) from error
    if info.is_dir() or info.file_size > MAX_PACKAGED_BIBLE_BYTES:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_invalid_member", "the archive member is invalid or too large",
        ))
    try:
        payload = json.loads(archive.read(info).decode("utf-8"))
    except (OSError, RuntimeError, UnicodeDecodeError, ValueError, zipfile.BadZipFile) as error:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_unreadable", "the archive member could not be read ({error})", error=error,
        )) from error
    if not isinstance(payload, dict) or payload.get("format") != "chi-rho-service-plan-bible":
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_unsupported_format", "the asset format is unsupported",
        ))
    version = payload.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_unsupported_version", "the asset version is unsupported",
        ))
    expected = str(asset.get("fingerprint_sha256", "")).strip().casefold()
    actual = _packaged_bible_fingerprint(payload)
    if (version == 2 or expected) and expected != actual:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_archive_fingerprint_mismatch", "the archive fingerprint does not match",
        ))
    metadata, raw_rows = payload.get("metadata"), payload.get("verses")
    if not isinstance(metadata, dict) or not isinstance(raw_rows, list) or not raw_rows:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_invalid_records", "there are no valid Bible metadata and verse records",
        ))
    abbreviation = metadata.get("abbreviation") or asset.get("abbreviation")
    if not isinstance(abbreviation, str) or not abbreviation.strip():
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_missing_abbreviation", "the Bible abbreviation is missing",
        ))
    if metadata.get("direction", "ltr") not in ("ltr", "rtl"):
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_invalid_direction", "the Bible direction must be ltr or rtl",
        ))
    rows, seen = [], set()
    for index, raw in enumerate(raw_rows, 1):
        if (not isinstance(raw, list) or len(raw) != 8
                or any(type(raw[i]) is not str for i in (0, 1, 5, 6))
                or any(type(raw[i]) is not int or not -2**63 <= raw[i] < 2**63 for i in (2, 3, 4, 7))):
            raise ServicePlanError(_bible_asset_message(
                "embedded_asset_invalid_record_fields", "verse record {index} has invalid fields", index=index,
            ))
        identity = raw[0], raw[3], raw[5]
        if identity in seen:
            raise ServicePlanError(_bible_asset_message(
                "embedded_asset_duplicate_record", "verse record {index} repeats {book} {chapter}:{label}",
                index=index, book=raw[0], chapter=raw[3], label=raw[5],
            ))
        seen.add(identity)
        rows.append(tuple(raw))
    if version == 1 and not _verses_fit_bible_asset_v1(rows):
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_invalid_v1_rows", "the verse identities or stored order are invalid for version 1",
        ))
    digest = packaged_bible_content_fingerprint(rows)
    if version == 2 and metadata.get("content_fingerprint") != digest:
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_scripture_fingerprint_mismatch", "the ordered Scripture fingerprint does not match",
        ))
    # Restore only data fields. A package cannot supply database IDs or
    # request replacement of an existing translation.
    supplied = {
        key: metadata[key] for key in (
            "name", "language", "source", "license", "source_id", "language_code",
            "direction", "rights_status", "rights_url", "source_format", "scope",
            "user_supplied", "package_checksum",
        ) if key in metadata
    }
    supplied.update(abbreviation=abbreviation.strip().upper(), content_fingerprint=digest)
    return {
        "asset_id": asset_id, "fingerprint_sha256": actual, "schema_version": version,
        "metadata": supplied, "rows": rows, "book_count": len({row[0] for row in rows}),
        "verse_count": len(rows),
    }


def _collect_packaged_bible_assets(archive, manifest, queue):
    """Validate once for Guest restore, ordinary open and Local adoption."""
    raw_assets = manifest.get("bible_assets", [])
    if raw_assets in (None, ""):
        raw_assets = []
    if not isinstance(raw_assets, list):
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_list_invalid", "The Service Plan Bible asset list is invalid.",
        ))
    queue_refs = [{
        "primary": str(item.get("packaged_bible_asset", "")).strip(),
        "parallel": str(item.get("packaged_parallel_bible_asset", "")).strip(),
    } for item in queue]

    entries, repeated, warnings = {}, set(), []
    for asset in raw_assets:
        if not isinstance(asset, dict):
            continue
        asset_id = str(asset.get("asset_id", "")).strip()
        if asset_id:
            if asset_id in entries:
                repeated.add(asset_id)
            entries[asset_id] = asset
    assets = []
    for asset_id, asset in entries.items():
        label = asset.get("abbreviation") or asset_id
        try:
            if asset_id in repeated:
                raise ServicePlanError(_bible_asset_message(
                    "embedded_asset_duplicate_id", "the asset identifier occurs more than once",
                ))
            assets.append(_decode_packaged_bible(archive, asset, asset_id))
        except (ServicePlanError, UnicodeError, TypeError, ValueError, RecursionError) as error:
            reason = error.messages[0] if isinstance(error, ServicePlanError) else str(error)
            warnings.append(_bible_asset_message(
                "embedded_asset_unusable", "Packaged Bible {bible} could not be used: {reason}.",
                bible=label, reason=reason,
            ))
    for asset_id in sorted(_required_bible_assets(queue_refs) - entries.keys()):
        warnings.append(_missing_bible_manifest_entry(asset_id))
    return {"assets": assets, "queue_refs": queue_refs, "warnings": warnings}


def _missing_bible_manifest_entry(asset_id):
    return _bible_asset_message(
        "embedded_asset_missing_from_manifest",
        "Packaged Bible asset {id} is missing from the manifest.", id=asset_id,
    )


def _required_bible_assets(queue_refs):
    return {value for ref in queue_refs for value in ref.values() if value}


def _bind_packaged_bibles(queue, queue_refs, resolved, *, guest=False):
    """Remap bindings only to verified asset identities, or retain cached content."""
    for item, refs in zip(queue, queue_refs, strict=True):
        item.pop("packaged_bible_asset", None)
        item.pop("packaged_parallel_bible_asset", None)
        item.pop(GUEST_BIBLE_EDITION_EDITS, None)
        item.pop(GUEST_PRIMARY_BIBLE_BINDING, None)
        item.pop(GUEST_PARALLEL_BIBLE_BINDING, None)
        if guest:
            if refs["primary"]:
                item[GUEST_PRIMARY_BIBLE_BINDING] = refs["primary"]
            if refs["parallel"]:
                item[GUEST_PARALLEL_BIBLE_BINDING] = refs["parallel"]
        if refs["primary"]:
            target = resolved.get(refs["primary"])
            if target:
                item["translation"] = target
                item.pop(PACKAGED_BIBLE_UNAVAILABLE, None)
                if guest:
                    item["_bible_source"] = "guest"
                else:
                    item.pop("_bible_source", None)
            else:
                item[PACKAGED_BIBLE_UNAVAILABLE] = True
        if refs["parallel"]:
            target = resolved.get(refs["parallel"])
            if target:
                field = ORIGINAL_BIBLE_SOURCE if item.get("display_mode") == "original" else "parallel_source"
                item[field] = target
                item.pop(PACKAGED_PARALLEL_BIBLE_UNAVAILABLE, None)
                if guest:
                    item["_parallel_bible_source"] = "guest"
                else:
                    item.pop("_parallel_bible_source", None)
            else:
                item[PACKAGED_PARALLEL_BIBLE_UNAVAILABLE] = True


def adopt_packaged_bibles_for_local(bundle, queue, bible_database):
    assets = bundle["assets"]
    refs = bundle["queue_refs"]
    if len(queue) != len(refs):
        raise ServicePlanError(_bible_asset_message(
            "embedded_asset_queue_links_invalid", "The Service Plan Bible links do not match its queue.",
        ))
    unresolved = _required_bible_assets(refs) - {asset["asset_id"] for asset in assets}
    if unresolved:
        detail = bundle["warnings"] or [_missing_bible_manifest_entry(asset_id) for asset_id in sorted(unresolved)]
        raise ServicePlanError(*detail)
    resolved = bible_database.install_packaged_bibles(assets, reuse_matching=True) if assets else {}
    _bind_packaged_bibles(queue, refs, resolved)


MAX_PACKAGED_HYMN_BYTES = 8 * 1024 * 1024

_PACKAGED_HYMN_FIELDS = (
    "title",
    "alternate_title",
    "author",
    "composer",
    "tune",
    "language",
    "rights_status",
    "source",
    "attribution",
    "tags",
    "hymnal",
    "number",
)


def _packaged_hymn_payload(database, hymn_id: int) -> dict:
    hymn = database.get(int(hymn_id))
    if not isinstance(hymn, dict):
        raise KeyError(f"Unknown hymn id: {hymn_id}")

    packaged = {
        field: str(hymn.get(field, "") or "")
        for field in _PACKAGED_HYMN_FIELDS
    }
    if not packaged["title"].strip():
        raise ValueError("The hymn has no title.")

    sections: list[dict] = []
    for raw_section in list(hymn.get("sections") or []):
        if not isinstance(raw_section, dict):
            continue
        label = str(raw_section.get("label", "") or "").strip()
        text = str(raw_section.get("text", "") or "").strip()
        if not label or not text:
            continue
        sections.append(
            {
                "section_type": str(
                    raw_section.get("section_type", "custom") or "custom"
                ),
                "label": label,
                "text": text,
            }
        )

    if not sections:
        raise ValueError("The hymn has no lyric sections.")

    packaged["sections"] = sections
    return {
        "format": "chi-rho-service-plan-hymn",
        "schema_version": 1,
        "hymn": packaged,
    }


def _packaged_hymn_fingerprint(payload: dict) -> str:
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def _prepare_packaged_hymn_assets(
    queue: list[dict],
    hymn_database,
    guest_hymn_database,
) -> tuple[list[dict], list[str]]:
    assets_by_fingerprint: dict[str, dict] = {}
    missing: list[str] = []

    def database_for_source(source: str):
        normalized = str(source or "host").strip().casefold()
        if normalized == "guest":
            return guest_hymn_database
        return hymn_database

    for item in queue:
        if (
            not isinstance(item, dict)
            or str(item.get("type", "")).strip().casefold() != "hymn"
        ):
            continue

        source = str(item.get("_hymn_source", "host") or "host").casefold()
        try:
            hymn_id = int(item.get("hymn_id"))
        except (TypeError, ValueError):
            hymn_id = -1

        label = str(
            item.get("hymn_title", "")
            or item.get("reference", "")
            or f"Hymn {hymn_id}"
        ).strip()

        database = database_for_source(source)
        if database is None or hymn_id < 0:
            suffix = " [Guest]" if source == "guest" else ""
            missing.append(f"{label}{suffix}")
            continue

        try:
            payload = _packaged_hymn_payload(database, hymn_id)
        except (KeyError, TypeError, ValueError, OSError) as error:
            suffix = " [Guest]" if source == "guest" else ""
            missing.append(f"{label}{suffix}: {error}")
            continue

        fingerprint = _packaged_hymn_fingerprint(payload)
        asset = assets_by_fingerprint.get(fingerprint)
        if asset is None:
            hymn = payload["hymn"]
            asset_id = f"hymn-{fingerprint[:20]}"
            asset = {
                "asset_id": asset_id,
                "title": str(hymn.get("title", label)),
                "hymnal": str(hymn.get("hymnal", "")),
                "number": str(hymn.get("number", "")),
                "fingerprint_sha256": fingerprint,
                "identity_fingerprint_sha256": (
                    hymn_identity_fingerprint(hymn)
                ),
                "archive_path": f"assets/hymns/{asset_id}.json",
                "payload": payload,
            }
            assets_by_fingerprint[fingerprint] = asset

        item["packaged_hymn_asset"] = str(asset["asset_id"])

    return (
        list(assets_by_fingerprint.values()),
        list(dict.fromkeys(value for value in missing if value)),
    )



def _collect_packaged_hymn_assets_for_local(
    archive: zipfile.ZipFile,
    manifest: dict,
    queue: list[dict],
    warnings: list[str],
) -> dict:
    """Return validated packaged Hymns for permanent Local adoption."""
    raw_assets = manifest.get("hymn_assets", [])
    if raw_assets in (None, ""):
        raw_assets = []
    if not isinstance(raw_assets, list):
        raise ServicePlanError("The Service Plan Hymn asset list is invalid.")

    queue_refs: list[str] = []
    for item in queue:
        if (
            isinstance(item, dict)
            and str(item.get("type", "")).strip().casefold() == "hymn"
        ):
            queue_refs.append(
                str(item.get("packaged_hymn_asset", "")).strip()
            )
        else:
            queue_refs.append("")

    collected: list[dict] = []
    seen_asset_ids: set[str] = set()

    for asset in raw_assets:
        if not isinstance(asset, dict):
            continue

        asset_id = str(asset.get("asset_id", "")).strip()
        member = str(asset.get("archive_path", "")).strip()
        label = str(asset.get("title", "") or asset_id).strip()
        if not asset_id or not member or asset_id in seen_asset_ids:
            continue

        try:
            info = archive.getinfo(member)
        except KeyError:
            warnings.append(f"Packaged Hymn is missing: {label}.")
            continue

        if info.is_dir() or int(info.file_size) > MAX_PACKAGED_HYMN_BYTES:
            warnings.append(f"Packaged Hymn is invalid or too large: {label}.")
            continue

        try:
            payload = json.loads(archive.read(member).decode("utf-8"))
        except (
            KeyError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as error:
            warnings.append(f"Could not read packaged Hymn {label}: {error}")
            continue

        if (
            not isinstance(payload, dict)
            or payload.get("format") != "chi-rho-service-plan-hymn"
        ):
            warnings.append(
                f"Packaged Hymn has an unsupported format: {label}."
            )
            continue

        try:
            schema_version = int(payload.get("schema_version", 0))
        except (TypeError, ValueError):
            schema_version = 0
        if schema_version != 1:
            warnings.append(
                f"Packaged Hymn has an unsupported version: {label}."
            )
            continue

        expected = str(
            asset.get("fingerprint_sha256", "")
        ).strip().casefold()
        actual = _packaged_hymn_fingerprint(payload).casefold()
        if expected and expected != actual:
            warnings.append(
                f"Packaged Hymn failed integrity verification: {label}."
            )
            continue

        hymn = payload.get("hymn", {})
        if not isinstance(hymn, dict):
            warnings.append(f"Packaged Hymn payload is invalid: {label}.")
            continue

        sections = hymn.get("sections", [])
        if (
            not str(hymn.get("title", "")).strip()
            or not isinstance(sections, list)
            or not sections
        ):
            warnings.append(f"Packaged Hymn payload is invalid: {label}.")
            continue

        try:
            identity = hymn_identity_fingerprint(hymn)
        except (TypeError, ValueError) as error:
            warnings.append(
                f"Packaged Hymn identity is invalid for {label}: {error}"
            )
            continue

        expected_identity = str(
            asset.get("identity_fingerprint_sha256", "")
        ).strip().casefold()
        if expected_identity and expected_identity != identity.casefold():
            warnings.append(
                f"Packaged Hymn failed identity verification: {label}."
            )
            continue

        collected.append(
            {
                "asset_id": asset_id,
                "fingerprint_sha256": actual,
                "identity_fingerprint_sha256": identity,
                "hymn": copy.deepcopy(hymn),
            }
        )
        seen_asset_ids.add(asset_id)

    return {
        "assets": collected,
        "queue_refs": queue_refs,
    }


def adopt_packaged_hymns_for_local(
    bundle: object,
    queue: object,
    hymn_database,
) -> dict:
    """Reuse/install packaged Hymns and remap a Local Service queue."""
    if not isinstance(bundle, dict):
        return {
            "installed": 0,
            "reused": 0,
            "asset_map": {},
        }
    if not isinstance(queue, list):
        raise ServicePlanError("The Service Plan queue is invalid.")
    if hymn_database is None:
        raise ServicePlanError(
            "A Host Hymn Library is required for Local Hymn adoption."
        )

    assets = bundle.get("assets", [])
    queue_refs = bundle.get("queue_refs", [])
    if not isinstance(assets, list):
        assets = []
    if not isinstance(queue_refs, list):
        queue_refs = []

    referenced_assets = {
        str(queue_refs[index]).strip()
        for index, item in enumerate(queue)
        if (
            isinstance(item, dict)
            and str(item.get("type", "")).strip().casefold() == "hymn"
            and index < len(queue_refs)
            and str(queue_refs[index]).strip()
        )
    }

    asset_by_id: dict[str, dict] = {}
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        asset_id = str(asset.get("asset_id", "")).strip()
        hymn = asset.get("hymn")
        if not asset_id or not isinstance(hymn, dict):
            continue
        if asset_id in referenced_assets:
            asset_by_id[asset_id] = asset

    unresolved = sorted(referenced_assets - set(asset_by_id))
    if unresolved:
        raise ServicePlanError(
            "One or more Hymn resources required by this Service Plan "
            "could not be validated for Local installation: "
            + ", ".join(unresolved)
        )

    prepared: list[tuple[str, dict, str]] = []
    for asset_id in sorted(referenced_assets):
        asset = asset_by_id[asset_id]
        hymn = copy.deepcopy(asset["hymn"])
        try:
            identity = hymn_identity_fingerprint(hymn)
        except (TypeError, ValueError) as error:
            raise ServicePlanError(
                f"Packaged Hymn identity is invalid for {asset_id}: {error}"
            ) from error

        expected_identity = str(
            asset.get("identity_fingerprint_sha256", "")
        ).strip().casefold()
        if expected_identity and expected_identity != identity.casefold():
            raise ServicePlanError(
                f"Packaged Hymn identity verification failed: {asset_id}."
            )
        prepared.append((asset_id, hymn, identity))

    host_by_identity: dict[str, int] = {}
    for row in hymn_database.search(""):
        try:
            host_id = int(row.get("id"))
        except (AttributeError, TypeError, ValueError):
            continue
        host_hymn = hymn_database.get(host_id)
        if not isinstance(host_hymn, dict):
            continue
        try:
            identity = hymn_identity_fingerprint(host_hymn)
        except (TypeError, ValueError):
            continue
        host_by_identity.setdefault(identity, host_id)

    installed = 0
    reused = 0
    asset_map: dict[str, int] = {}

    for asset_id, hymn, identity in prepared:
        target_id = host_by_identity.get(identity)
        if target_id is None:
            try:
                target_id = int(hymn_database.save(hymn))
            except (KeyError, TypeError, ValueError, OSError) as error:
                title = str(hymn.get("title", "") or asset_id).strip()
                raise ServicePlanError(
                    f"Could not install packaged Hymn {title}: {error}"
                ) from error
            host_by_identity[identity] = target_id
            installed += 1
        else:
            reused += 1

        asset_map[asset_id] = target_id

    for index, item in enumerate(queue):
        if (
            not isinstance(item, dict)
            or str(item.get("type", "")).strip().casefold() != "hymn"
            or index >= len(queue_refs)
        ):
            continue

        asset_id = str(queue_refs[index]).strip()
        if not asset_id:
            continue

        target_id = asset_map.get(asset_id)
        if target_id is None:
            raise ServicePlanError(
                f"Required packaged Hymn was not adopted: {asset_id}."
            )

        item["hymn_id"] = int(target_id)
        item.pop("_hymn_source", None)

    return {
        "installed": installed,
        "reused": reused,
        "asset_map": asset_map,
    }


def _restore_packaged_hymn_assets(
    archive: zipfile.ZipFile,
    manifest: dict,
    queue: list[dict],
    hymn_database,
    warnings: list[str],
) -> int:
    raw_assets = manifest.get("hymn_assets", [])
    if raw_assets in (None, ""):
        raw_assets = []
    if not isinstance(raw_assets, list):
        raise ServicePlanError("The Service Plan Hymn asset list is invalid.")

    # Scripture-only and ordinary owner-workspace loading deliberately have no
    # Guest Hymn target. Keep the captured queue occurrence and simply discard
    # the package-only lookup key.
    if hymn_database is None:
        for item in queue:
            if isinstance(item, dict):
                item.pop("packaged_hymn_asset", None)
        return 0

    restored_ids: dict[str, int] = {}
    imported = 0

    for asset in raw_assets:
        if not isinstance(asset, dict):
            continue

        asset_id = str(asset.get("asset_id", "")).strip()
        member = str(asset.get("archive_path", "")).strip()
        label = str(asset.get("title", "") or asset_id).strip()
        if not asset_id or not member:
            continue

        try:
            info = archive.getinfo(member)
        except KeyError:
            warnings.append(f"Packaged Hymn is missing: {label}.")
            continue

        if info.is_dir() or int(info.file_size) > MAX_PACKAGED_HYMN_BYTES:
            warnings.append(f"Packaged Hymn is invalid or too large: {label}.")
            continue

        try:
            payload = json.loads(archive.read(member).decode("utf-8"))
        except (
            KeyError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as error:
            warnings.append(f"Could not read packaged Hymn {label}: {error}")
            continue

        if (
            not isinstance(payload, dict)
            or payload.get("format") != "chi-rho-service-plan-hymn"
        ):
            warnings.append(f"Packaged Hymn has an unsupported format: {label}.")
            continue

        try:
            schema_version = int(payload.get("schema_version", 0))
        except (TypeError, ValueError):
            schema_version = 0
        if schema_version != 1:
            warnings.append(f"Packaged Hymn has an unsupported version: {label}.")
            continue

        expected = str(asset.get("fingerprint_sha256", "")).strip().casefold()
        actual = _packaged_hymn_fingerprint(payload).casefold()
        if expected and expected != actual:
            warnings.append(
                f"Packaged Hymn failed integrity verification: {label}."
            )
            continue

        hymn = payload.get("hymn", {})
        if not isinstance(hymn, dict):
            warnings.append(f"Packaged Hymn payload is invalid: {label}.")
            continue

        sections = hymn.get("sections", [])
        if (
            not str(hymn.get("title", "")).strip()
            or not isinstance(sections, list)
            or not sections
        ):
            warnings.append(f"Packaged Hymn payload is invalid: {label}.")
            continue

        try:
            new_id = int(hymn_database.save(dict(hymn)))
        except (KeyError, TypeError, ValueError, OSError) as error:
            warnings.append(f"Could not restore packaged Hymn {label}: {error}")
            continue

        restored_ids[asset_id] = new_id
        imported += 1

    for item in queue:
        if not isinstance(item, dict):
            continue
        asset_id = str(item.pop("packaged_hymn_asset", "")).strip()
        restored_id = restored_ids.get(asset_id)
        if restored_id is None:
            continue
        item["hymn_id"] = int(restored_id)
        item["_hymn_source"] = "guest"

    return imported

def save_service_plan(
    path: Path,
    *,
    name: str,
    queue: list[dict],
    app_version: str,
    media_library,
    detached_media_records: dict[str, dict] | None = None,
    thumbnails_dir: Path | None = None,
    thumbnail_directories: dict[str, Path] | None = None,
    notes: str = "",
    progress=None,
    presentation: dict | None = None,
    visual_resources: dict | None = None,
    guest_media_library=None,
    owner_workspace_id: str = "",
    bible_database=None,
    guest_bible_database=None,
    guest_bible_assets: dict | None = None,
    hymn_database=None,
    guest_hymn_database=None,
) -> dict:
    target = normalized_plan_path(path)
    plan_name = str(name).strip() or target.stem
    queue_copy = _queue_without_runtime_state(
        queue,
        preserve_guest_media=True,
        preserve_bible_sources=True,
        preserve_hymn_sources=True,
        preserve_guest_bible_bindings=guest_bible_assets is not None,
    )

    if presentation is None:
        presentation_settings: dict = {}
    elif isinstance(presentation, dict):
        presentation_settings = copy.deepcopy(presentation)
    else:
        raise ServicePlanError(
            "Service Plan presentation settings must be an object."
        )

    prepared_visuals = _prepare_visual_resources(
        visual_resources
    )
    presentation_assets_root = "assets/presentation"
    bible_assets, missing_bibles, missing_carried_bibles = _prepare_packaged_bible_assets(
        queue_copy,
        presentation_settings,
        bible_database,
        guest_bible_database,
        guest_bible_assets,
    )
    hymn_assets, missing_hymns = _prepare_packaged_hymn_assets(
        queue_copy,
        hymn_database,
        guest_hymn_database,
    )

    presentation_visual_count = (
        len(prepared_visuals["components"])
        + len(prepared_visuals["images"])
    )

    thumbnail_payloads: list[tuple[str, bytes]] = []
    seen_thumbnail_members: set[str] = set()
    if thumbnails_dir is not None:
        for item in queue_copy:
            archive_name = thumbnail_archive_name(item)
            if not archive_name or archive_name in seen_thumbnail_members:
                continue
            directory = (thumbnail_directories or {}).get(occurrence_id(item), thumbnails_dir)
            data = read_occurrence_thumbnail_bytes(directory, item)
            if data is None:
                continue
            seen_thumbnail_members.add(archive_name)
            thumbnail_payloads.append((archive_name, data))

    assets: list[dict] = []
    jobs: list[dict] = []
    missing_assets: list[str] = []
    asset_by_media_id: dict[tuple[str, ...], str] = {}
    used_asset_ids: set[str] = set()
    total_bytes = 0
    _emit_save_progress(progress, "preparing")

    for item in queue_copy:
        if not isinstance(item, dict):
            continue
        content_type = str(item.get("type", "")).casefold()
        if content_type not in {"media", "announcement"}:
            continue
        media_id = str(item.get("media_id", "")).strip()
        preserved = UNRESOLVED_MEDIA_IDENTITY in item
        if preserved:
            item.pop("portable_media_asset", None)
        if not media_id:
            if preserved:
                missing_assets.append(str(item.get("reference", "")))
            continue

        guest_item = bool(item.get("_guest_media", False))
        asset_key = (
            "guest" if guest_item else "host",
            media_id,
        )
        if not preserved and asset_key in asset_by_media_id:
            item["portable_media_asset"] = asset_by_media_id[asset_key]
            continue

        item_media_library = (
            guest_media_library
            if guest_item and guest_media_library is not None
            else media_library
        )
        if preserved and guest_item:
            item_media_library = guest_media_library
        record = (
            item_media_library.get(media_id)
            if item_media_library is not None and not preserved
            else None
        )

        # Host Media deliberately removed from the Library may still belong to
        # the current working queue. The Host session keeps a detached record
        # journal so .chirho Save can archive that retained working copy.
        # A current Library record normally takes precedence.
        detached_record = None
        if (
            not record
            and not guest_item
            and isinstance(detached_media_records, dict)
        ):
            candidate = detached_media_records.get(media_id)
            if isinstance(candidate, dict) and item_media_library is not None:
                try:
                    detached_record = item_media_library.normalize_managed_record(candidate)
                except MediaLibraryError:
                    detached_record = None
                if not preserved:
                    record = detached_record
        if preserved:
            record = matching_preserved_media_record(item, item_media_library, detached_record)

        if not record:
            missing_assets.append(str(item.get("reference", media_id)))
            continue
        if preserved:
            # Check identity before sharing a payload with repeated occurrences.
            asset_key = (*asset_key, item[UNRESOLVED_MEDIA_IDENTITY]["sha256"])
            if asset_key in asset_by_media_id:
                item["portable_media_asset"] = asset_by_media_id[asset_key]
                continue
        # Portable plans carry presentation media, never editable CRS sources.
        # Normal selectors already exclude sources; reject legacy/unexpected
        # queue records here as well, before any archive is written.
        if isinstance(record.get("crs_scene_manifest"), dict):
            raise ServicePlanError(
                "Editable CRS HTML cannot be included in a Service Plan. "
                "Bake the scene and queue its published HTML before saving."
            )
        try:
            source_path = item_media_library.source_path(record)
        except Exception:
            source_path = Path()
        if not source_path.is_file():
            missing_assets.append(str(item.get("reference", media_id)))
            continue

        asset_id = _asset_id_for(media_id, used_asset_ids)
        kind = str(record.get("kind", "")).casefold()
        archive_root = f"assets/media/{asset_id}"
        asset = {
            "asset_id": asset_id,
            "media_id": media_id,
            "kind": kind,
            "title": str(record.get("title", "")).strip()
            or str(item.get("reference", "")).strip()
            or "Untitled",
            "original_filename": str(record.get("original_filename", "")),
            "record": copy.deepcopy(record),
        }

        if kind == "html":
            if view_definition(record):
                # The portable scene has no editable preset owner. Carry its
                # reusable preference separately from every queue override.
                asset["record"]["html_remember_last_view_default"] = preset_default(
                    item_media_library, record
                )
            source = record.get("source", {})
            relative_root = str(source.get("root", ""))
            html_root = (
                item_media_library.root / relative_root
            ).resolve()
            try:
                html_root.relative_to(item_media_library.root)
            except ValueError as error:
                raise ServicePlanError(
                    f"HTML media escapes the workspace: {asset['title']}"
                ) from error
            html_files = [
                (path, path.relative_to(html_root).as_posix())
                for path in sorted(html_root.rglob("*"))
                if path.is_file() and not path.is_symlink()
            ]
            if not html_files:
                missing_assets.append(asset["title"])
                continue
            size = sum(path.stat().st_size for path, _relative in html_files)
            asset["archive_root"] = archive_root
            asset["entry_point"] = str(source.get("entry_point", "index.html"))
            job = {
                "asset": asset,
                "kind": kind,
                "files": html_files,
                "archive_root": archive_root,
                "size": size,
            }
        else:
            archive_name = f"{archive_root}/{source_path.name}"
            size = source_path.stat().st_size
            asset["archive_path"] = archive_name
            job = {
                "asset": asset,
                "kind": kind,
                "source_path": source_path,
                "archive_name": archive_name,
                "size": size,
            }

        asset_by_media_id[asset_key] = asset_id
        item["portable_media_asset"] = asset_id
        assets.append(asset)
        jobs.append(job)
        total_bytes += size

    # Guest identity is session/runtime state. It must never become part
    # of the saved .chirho queue itself. Packaged Bible/Hymn asset IDs remain
    # in queue.json, but Host/Guest database source markers do not.
    for item in queue_copy:
        if isinstance(item, dict):
            item.pop("_guest_media", None)
            item.pop("_bible_source", None)
            item.pop("_parallel_bible_source", None)
            item.pop("_hymn_source", None)
            item.pop(GUEST_PRIMARY_BIBLE_BINDING, None)
            item.pop(GUEST_PARALLEL_BIBLE_BINDING, None)

    missing_assets = list(dict.fromkeys(missing_assets))
    now = _utc_now()
    created_at = now
    if target.is_file() and zipfile.is_zipfile(target):
        try:
            with zipfile.ZipFile(target, "r") as existing_archive:
                _validate_archive_members(existing_archive)
                existing_manifest = _manifest_from_archive(existing_archive)
                created_at = str(existing_manifest.get("created_at", "")).strip() or now
        except (OSError, zipfile.BadZipFile, ServicePlanError):
            created_at = now

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    bytes_done = 0
    current_label = ""
    current_index = 0
    asset_total = len(jobs)
    thumbnail_files: list[str] = []

    def report_bytes(count: int) -> None:
        nonlocal bytes_done
        bytes_done += int(count)
        _emit_save_progress(
            progress,
            "media",
            label=current_label,
            bytes_done=bytes_done,
            bytes_total=total_bytes,
            asset_index=current_index,
            asset_total=asset_total,
        )

    try:
        with zipfile.ZipFile(
            temporary,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
        ) as archive:
            for index, job in enumerate(jobs, start=1):
                current_index = index
                current_label = str(job["asset"].get("title", "Untitled"))
                _emit_save_progress(
                    progress,
                    "media",
                    label=current_label,
                    bytes_done=bytes_done,
                    bytes_total=total_bytes,
                    asset_index=current_index,
                    asset_total=asset_total,
                )
                if job["kind"] == "html":
                    files, checksum = _archive_html_tree_streamed(
                        archive,
                        job["files"],
                        job["archive_root"],
                        bytes_written=report_bytes,
                    )
                    job["asset"]["files"] = files
                    job["asset"]["package_checksum_sha256"] = checksum
                else:
                    digest = hashlib.sha256()
                    _archive_stream(
                        archive,
                        job["source_path"],
                        job["archive_name"],
                        compress_type=zipfile.ZIP_STORED,
                        digest=digest,
                        bytes_written=report_bytes,
                    )
                    job["asset"]["checksum_sha256"] = digest.hexdigest()

            # Exact normalized Bible resources are stored separately from
            # Media and presentation assets. JSON is deflated by the outer
            # .chirho ZIP and is reconstructed into the temporary Guest DB.
            for bible_asset in bible_assets:
                archive.writestr(
                    str(bible_asset["archive_path"]),
                    bible_asset["payload"],
                    compress_type=zipfile.ZIP_DEFLATED,
                )

            # Complete reusable Hymn records are packaged separately from
            # their captured queue occurrences. The queue stays independently
            # renderable while Guest mode gains browse/reset/rearrange access.
            for hymn_asset in hymn_assets:
                archive.writestr(
                    str(hymn_asset["archive_path"]),
                    _json_bytes(hymn_asset["payload"]),
                    compress_type=zipfile.ZIP_DEFLATED,
                )

            # Portable presentation dependencies are separate from Media.
            # They retain their original component/image IDs so the temporary
            # Guest visual overlay can resolve the authored Scene settings
            # without modifying the church's permanent library.
            for component in prepared_visuals["components"]:
                package_type = component["package_type"]
                component_id = component["id"]
                archive_component_root = (
                    f"{presentation_assets_root}/"
                    f"{package_type}s/{component_id}"
                )
                for source, relative in component["files"]:
                    archive.write(
                        source,
                        f"{archive_component_root}/{relative}",
                        compress_type=zipfile.ZIP_DEFLATED,
                    )

            for image in prepared_visuals["images"]:
                archive.write(
                    image["source_path"],
                    f"{presentation_assets_root}/"
                    f"{image['image_file']}",
                    compress_type=zipfile.ZIP_DEFLATED,
                )

            if prepared_visuals["component_metadata"]:
                archive.writestr(
                    f"{presentation_assets_root}/"
                    "guest_component_metadata.json",
                    _json_bytes(
                        {
                            "format": (
                                "chi-rho-guest-component-metadata"
                            ),
                            "schema_version": 1,
                            "items": prepared_visuals[
                                "component_metadata"
                            ],
                        }
                    ),
                )

            if prepared_visuals["image_items"]:
                archive.writestr(
                    f"{presentation_assets_root}/image_library.json",
                    _json_bytes(
                        {
                            "format_version": 1,
                            "items": prepared_visuals[
                                "image_items"
                            ],
                        }
                    ),
                )

            for archive_name, data in thumbnail_payloads:
                archive.writestr(
                    archive_name,
                    data,
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                thumbnail_files.append(archive_name)

            _emit_save_progress(
                progress,
                "finalizing",
                bytes_done=bytes_done,
                bytes_total=total_bytes,
                asset_index=asset_total,
                asset_total=asset_total,
            )
            queue_payload = {
                "format": "chi-rho-service-queue",
                "schema_version": 1,
                "queue": queue_copy,
            }
            presentation_payload = {
                "format": "chi-rho-service-presentation",
                "schema_version": 1,
                "settings": presentation_settings,
            }
            manifest = {
                "format": SERVICE_PLAN_FORMAT,
                "schema_version": SERVICE_PLAN_VERSION,
                "name": plan_name,
                "created_at": created_at,
                "modified_at": now,
                "created_by": "Chi Rho Studio",
                "application_version": str(app_version),
                "owner_workspace_id": str(owner_workspace_id).strip(),
                "queue_count": len(queue_copy),
                "queue_file": "queue.json",
                "notes_file": "notes.md",
                "thumbnail_files": thumbnail_files,
                "required_translations": _collect_required_translations(queue_copy),
                "assets": assets,
                "missing_assets": missing_assets,
                "bible_asset_count": len(bible_assets),
                "bible_assets": [
                    {key: value for key, value in asset.items() if key != "payload"}
                    for asset in bible_assets
                ],
                "missing_bibles": missing_bibles,
                "hymn_asset_count": len(hymn_assets),
                "hymn_assets": [
                    {key: value for key, value in asset.items() if key != "payload"}
                    for asset in hymn_assets
                ],
                "missing_hymns": missing_hymns,
            }
            if presentation_settings:
                manifest["presentation_file"] = "presentation.json"
            if presentation_visual_count:
                manifest["presentation_assets_root"] = (
                    presentation_assets_root
                )
                manifest["presentation_asset_count"] = (
                    presentation_visual_count
                )

            archive.writestr("manifest.json", _json_bytes(manifest))
            archive.writestr("queue.json", _json_bytes(queue_payload))
            if presentation_settings:
                archive.writestr(
                    "presentation.json",
                    _json_bytes(presentation_payload),
                )
            archive.writestr("notes.md", str(notes).encode("utf-8"))
        _atomic_replace(temporary, target)
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as error:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        if isinstance(error, ServicePlanError):
            raise
        raise ServicePlanError(f"The Service Plan could not be saved: {error}") from error

    _emit_save_progress(
        progress,
        "complete",
        bytes_done=bytes_done,
        bytes_total=total_bytes,
        asset_index=asset_total,
        asset_total=asset_total,
    )
    return {
        "path": target,
        "name": plan_name,
        "queue_count": len(queue_copy),
        "asset_count": len(assets),
        "presentation_asset_count": presentation_visual_count,
        "thumbnail_count": len(thumbnail_files),
        "missing_assets": missing_assets,
        "bible_asset_count": len(bible_assets),
        "missing_bibles": missing_bibles,
        "missing_carried_bibles": missing_carried_bibles,
        "hymn_asset_count": len(hymn_assets),
        "missing_hymns": missing_hymns,
        "required_translations": _collect_required_translations(queue_copy),
    }

def _extract_file_member(
    archive: zipfile.ZipFile,
    member: str,
    target: Path,
    *,
    bytes_written=None,
) -> Path:
    if not _zip_member_is_safe(member):
        raise ServicePlanError(f"Unsafe Service Plan asset path: {member}")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with archive.open(member, "r") as source, target.open("wb") as destination:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                destination.write(chunk)
                if bytes_written is not None:
                    bytes_written(len(chunk))
    except KeyError as error:
        raise ServicePlanError(f"The Service Plan is missing media asset {member}.") from error
    return target


def _extract_html_asset(
    archive: zipfile.ZipFile,
    archive_root: str,
    target_root: Path,
    *,
    bytes_written=None,
) -> None:
    prefix = archive_root.rstrip("/") + "/"
    found = False
    for info in archive.infolist():
        if info.is_dir() or not info.filename.startswith(prefix):
            continue
        relative = PurePosixPath(info.filename[len(prefix) :])
        if not relative.parts or ".." in relative.parts:
            raise ServicePlanError(f"Unsafe HTML asset path: {info.filename}")
        destination = target_root.joinpath(*relative.parts)
        _extract_file_member(
            archive, info.filename, destination, bytes_written=bytes_written
        )
        found = True
    if not found:
        raise ServicePlanError(f"The Service Plan is missing HTML assets under {archive_root}.")


def _existing_media_is_available(media_library, media_id: str) -> dict | None:
    record = media_library.get(media_id) if media_id else None
    if not record:
        return None
    try:
        if media_library.source_path(record).is_file():
            return record
    except Exception:
        return None
    return None


def _existing_media_matches_asset(
    media_library,
    media_id: str,
    asset: dict | None,
) -> dict | None:
    record = _existing_media_is_available(media_library, media_id)
    if not record or not asset:
        return record

    identity = portable_media_identity(asset)
    expected_kind = identity.get("kind")
    actual_kind = str(record.get("kind", "")).casefold()
    if expected_kind != actual_kind:
        return None

    if expected_kind in {"video", "image"}:
        expected = identity["sha256"]
        actual = str(record.get("checksum_sha256", "")).strip().lower()
        if expected and not actual:
            try:
                actual = _file_sha256(media_library.source_path(record))
            except OSError:
                return None
        return record if expected and actual == expected else None

    if expected_kind == "html":
        expected = identity["sha256"]
        actual = str(record.get("package_checksum_sha256", "")).strip().lower()
        if expected and not actual:
            source = record.get("source", {})
            root = str(source.get("root", "")) if isinstance(source, dict) else ""
            if not root:
                return None
            html_root = (media_library.root / root).resolve()
            try:
                html_root.relative_to(media_library.root)
                actual = _tree_sha256(html_root)
            except (OSError, ValueError):
                return None
        return record if expected and actual == expected else None

    return None


def _apply_media_record(item: dict, record: dict, media_library) -> None:
    item["media_id"] = record["id"]
    item["media_kind"] = record["kind"]
    item["source_snapshot"] = copy.deepcopy(record.get("source", {}))
    media_url = media_library.source_url(record)
    item["media_url"] = media_url
    kind = str(record.get("kind", "")).casefold()
    if kind == "video":
        item["video_url"] = media_url
        try:
            item["video_filename"] = media_library.source_path(record).name
        except Exception:
            pass
        item.pop("image_url", None)
        item.pop("html_url", None)
    elif kind == "image":
        item["image_url"] = media_url
        item.pop("video_url", None)
        item.pop("html_url", None)
    elif kind == "html":
        item["html_url"] = media_url
        item["html_audio_allowed"] = html_media_audio_capable(record)
        item.pop("video_url", None)
        item.pop("image_url", None)


def load_service_plan(
    path: Path,
    *,
    media_library,
    restore_media: bool = True,
    progress=None,
    visual_assets_root: Path | None = None,
    bible_database=None,
    host_bible_database=None,
    hymn_database=None,
    collect_bible_assets: bool = False,
    collect_hymn_assets: bool = False,
    defer_media_readiness: bool = False,
) -> dict:
    source_path = Path(path).expanduser().resolve()
    if not source_path.is_file():
        raise ServicePlanError(f"The Service Plan could not be found:\n\n{source_path}")
    if not zipfile.is_zipfile(source_path):
        raise ServicePlanError("The selected .chirho file is not a valid ZIP package.")

    _emit_load_progress(progress, "preparing")
    warnings: list[str] = []
    media_restore_warnings: dict[tuple[str, str], str] = {}
    imported_assets = 0
    thumbnail_data: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(source_path, "r") as archive:
            _validate_archive_members(archive)
            manifest = _manifest_from_archive(archive)

            extracted_visual_assets_root: Path | None = None
            presentation_assets_member = str(
                manifest.get("presentation_assets_root", "")
            ).strip()

            if (
                visual_assets_root is not None
                and presentation_assets_member
            ):
                requested_visual_root = Path(
                    visual_assets_root
                ).expanduser().resolve()

                if _extract_archive_tree(
                    archive,
                    presentation_assets_member,
                    requested_visual_root,
                ):
                    extracted_visual_assets_root = (
                        requested_visual_root
                    )

            presentation_settings: dict = {}
            presentation_file = str(
                manifest.get("presentation_file", "")
            ).strip()
            if presentation_file:
                presentation_payload = _read_json_member(
                    archive,
                    presentation_file,
                )
                if not isinstance(presentation_payload, dict):
                    raise ServicePlanError(
                        "The Service Plan presentation payload must be an object."
                    )
                if presentation_payload.get("format") != (
                    "chi-rho-service-presentation"
                ):
                    raise ServicePlanError(
                        "The Service Plan presentation payload has an "
                        "unsupported format."
                    )
                try:
                    presentation_version = int(
                        presentation_payload.get("schema_version", 0)
                    )
                except (TypeError, ValueError) as error:
                    raise ServicePlanError(
                        "The Service Plan presentation payload has an "
                        "invalid format version."
                    ) from error
                if presentation_version != 1:
                    raise ServicePlanError(
                        "The Service Plan presentation payload uses an "
                        "unsupported format version."
                    )
                raw_presentation_settings = presentation_payload.get(
                    "settings",
                    {},
                )
                if not isinstance(raw_presentation_settings, dict):
                    raise ServicePlanError(
                        "The Service Plan presentation settings must be "
                        "an object."
                    )
                presentation_settings = copy.deepcopy(
                    raw_presentation_settings
                )

            queue_file = str(manifest.get("queue_file", "queue.json"))
            queue_payload = _read_json_member(archive, queue_file)
            if isinstance(queue_payload, dict):
                queue = queue_payload.get("queue", [])
            else:
                queue = queue_payload
            if not isinstance(queue, list) or any(
                not isinstance(item, dict) for item in queue
            ):
                raise ServicePlanError("The Service Plan queue must be a list of items.")
            queue = copy.deepcopy(queue)

            if manifest.get("bible_assets"):
                _emit_load_progress(progress, "bibles")
            bible_bundle = _collect_packaged_bible_assets(archive, manifest, queue)
            warnings.extend(bible_bundle["warnings"])
            packaged_bibles = bible_bundle if collect_bible_assets else {"assets": [], "queue_refs": []}
            imported_bibles, resolved_bibles = 0, {}
            if bible_database is not None and bible_bundle["assets"]:
                try:
                    resolved_bibles = bible_database.install_packaged_bibles(
                        bible_bundle["assets"], reuse_matching=False,
                    )
                    imported_bibles = len(resolved_bibles)
                except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as error:
                    warnings.append(_bible_asset_message(
                        "embedded_asset_restore_failed",
                        "Could not restore the packaged Bibles: {error}", error=error,
                    ))
            elif host_bible_database is not None and not collect_bible_assets:
                resolved_bibles = host_bible_database.match_packaged_bibles(bible_bundle["assets"])
                unmatched = _required_bible_assets(bible_bundle["queue_refs"]) - resolved_bibles.keys()
                for asset in bible_bundle["assets"]:
                    if asset["asset_id"] in unmatched:
                        abbreviation = asset["metadata"]["abbreviation"]
                        warnings.append(_bible_asset_message(
                            "embedded_asset_installed_mismatch",
                            "The installed Bible does not match packaged Bible {abbreviation}. "
                            "Cached Scripture will be used where available.",
                            abbreviation=abbreviation,
                        ))
            _bind_packaged_bibles(queue, bible_bundle["queue_refs"], resolved_bibles,
                                 guest=bible_database is not None)

            guest_bible_assets = {}
            if bible_database is not None:
                for asset in bible_bundle["assets"]:
                    asset_id = asset["asset_id"]
                    target = resolved_bibles.get(asset_id, "")
                    installed = bible_database.translation_by_abbreviation(target) if target else None
                    guest_bible_assets[asset_id] = {
                        **asset, "target": target,
                        "translation_id": installed["id"] if installed else None,
                        "installation": bible_database.bible_installation_stamp(installed) if installed else None,
                    }

            packaged_hymns = {
                "assets": [],
                "queue_refs": [],
            }
            if collect_hymn_assets:
                packaged_hymns = (
                    _collect_packaged_hymn_assets_for_local(
                        archive,
                        manifest,
                        queue,
                        warnings,
                    )
                )

            imported_hymns = _restore_packaged_hymn_assets(
                archive,
                manifest,
                queue,
                hymn_database,
                warnings,
            )

            archive_names = set(archive.namelist())
            for item in queue:
                value = occurrence_id(item)
                member = thumbnail_archive_name(item)
                if not value or not member or member not in archive_names:
                    continue
                try:
                    info = archive.getinfo(member)
                except KeyError:
                    continue
                if info.is_dir() or int(info.file_size) > MAX_QUEUE_THUMBNAIL_BYTES:
                    continue
                try:
                    data = archive.read(member)
                except (KeyError, OSError, RuntimeError):
                    continue
                if thumbnail_bytes_are_valid(data):
                    thumbnail_data[value] = data

            notes = ""
            notes_file = str(manifest.get("notes_file", "notes.md"))
            if notes_file in archive.namelist():
                try:
                    notes = archive.read(notes_file).decode("utf-8")
                except (KeyError, UnicodeDecodeError):
                    notes = ""
            raw_assets = manifest.get("assets", [])
            if not isinstance(raw_assets, list):
                raise ServicePlanError("The Service Plan media asset list is invalid.")
            assets = {
                str(asset.get("asset_id", "")): asset
                for asset in raw_assets
                if isinstance(asset, dict) and str(asset.get("asset_id", ""))
            }
            remaining_references = Counter(
                str(item.get("portable_media_asset", "")).strip()
                for item in queue
                if str(item.get("type", "")).casefold() in {"media", "announcement"}
            ) if restore_media else Counter()
            asset_sizes: dict[str, int] = {}
            for asset_id in remaining_references.keys() & assets.keys():
                asset = assets[asset_id]
                kind = str(asset.get("kind", "")).casefold()
                size = 0
                if kind in {"video", "image"}:
                    member = str(asset.get("archive_path", ""))
                    if member:
                        try:
                            size = int(archive.getinfo(member).file_size)
                        except KeyError:
                            size = 0
                elif kind == "html":
                    prefix = str(asset.get("archive_root", "")).rstrip("/") + "/"
                    size = sum(
                        int(info.file_size)
                        for info in archive.infolist()
                        if not info.is_dir() and info.filename.startswith(prefix)
                    )
                asset_sizes[asset_id] = max(0, size)
            total_bytes = sum(asset_sizes.values())
            bytes_done = 0
            asset_total = len(asset_sizes)
            asset_indices: dict[str, int] = {}
            extracted_bytes: dict[str, int] = {}
            attempt_bytes = 0

            def report_media_progress(phase: str, *, asset_id: str, label: str) -> None:
                _emit_load_progress(
                    progress,
                    phase,
                    label=label,
                    bytes_done=bytes_done,
                    bytes_total=total_bytes,
                    asset_index=asset_indices[asset_id],
                    asset_total=asset_total,
                )

            def report_asset_bytes(count: int, *, asset_id: str, label: str) -> None:
                nonlocal bytes_done, attempt_bytes
                attempt_bytes += count
                # A later occurrence can retry an asset after a failed restore.
                # Count each archive byte once throughout the restore stage.
                previous = extracted_bytes.get(asset_id, 0)
                if attempt_bytes > previous:
                    bytes_done += attempt_bytes - previous
                    extracted_bytes[asset_id] = attempt_bytes
                report_media_progress("media", asset_id=asset_id, label=label)

            with tempfile.TemporaryDirectory(prefix="chi-rho-plan-") as directory:
                temp_root = Path(directory)
                restored: dict[str, dict] = {}
                for item in queue:
                    content_type = str(item.get("type", "")).casefold()
                    if content_type not in {"media", "announcement"}:
                        item.pop("portable_media_asset", None)
                        continue

                    # Scripture-only Guest loading needs the queue/package
                    # metadata but must not inspect, extract, import, or match
                    # packaged Media against any church Media Library.
                    if not restore_media:
                        item.pop("portable_media_asset", None)
                        continue

                    if media_library is None:
                        raise ServicePlanError(
                            "A Media Library is required when restoring "
                            "packaged Media."
                        )

                    media_id = str(item.get("media_id", "")).strip()
                    asset_id = str(item.get("portable_media_asset", "")).strip()
                    asset = assets.get(asset_id) if asset_id else None
                    if UNRESOLVED_MEDIA_IDENTITY in item:
                        record = matching_preserved_media_record(item, media_library)
                    elif asset_id and not asset:
                        record = None
                    else:
                        record = _existing_media_matches_asset(media_library, media_id, asset)
                    if asset_id in asset_sizes:
                        asset_indices.setdefault(asset_id, len(asset_indices) + 1)
                        remaining_references[asset_id] -= 1
                        # Keep the budget until the last reference resolves. An
                        # earlier match cannot rule out extraction for a later one.
                        if record and not remaining_references[asset_id] and asset_id not in extracted_bytes:
                            total_bytes -= asset_sizes[asset_id]
                    if not record and asset_id in restored:
                        record = restored[asset_id]
                    if not record and asset_id:
                        if not asset:
                            media_restore_warnings.setdefault(
                                ("restore", asset_id),
                                f"Missing packaged media metadata for {item.get('reference') or asset_id}."
                            )
                        else:
                            kind = str(asset.get("kind", "")).casefold()
                            title = str(asset.get("title", "")).strip() or str(
                                item.get("reference", "")
                            ).strip()
                            packaged_record = asset.get("record", {})
                            attempt_bytes = 0
                            try:
                                report_asset_bytes(0, asset_id=asset_id, label=title)
                                if kind in {"video", "image"}:
                                    member = str(asset.get("archive_path", ""))
                                    if not member:
                                        raise ServicePlanError(
                                            f"Packaged media is missing an archive path: {title}"
                                        )
                                    extracted = _extract_file_member(
                                        archive,
                                        member,
                                        temp_root / asset_id / Path(member).name,
                                        bytes_written=lambda count: report_asset_bytes(
                                            count, asset_id=asset_id, label=title
                                        ),
                                    )
                                    report_media_progress("media_installing", asset_id=asset_id, label=title)
                                    record = media_library.import_packaged_file(
                                        extracted,
                                        kind=kind,
                                        metadata=packaged_record,
                                        preferred_id=media_id,
                                        title=title,
                                    )
                                elif kind == "html":
                                    archive_root = str(asset.get("archive_root", ""))
                                    html_root = temp_root / asset_id / "html"
                                    _extract_html_asset(
                                        archive,
                                        archive_root,
                                        html_root,
                                        bytes_written=lambda count: report_asset_bytes(
                                            count, asset_id=asset_id, label=title
                                        ),
                                    )
                                    entry_point = str(asset.get("entry_point", "index.html"))
                                    if not _zip_member_is_safe(entry_point):
                                        raise ServicePlanError(
                                            f"Packaged HTML entry path is unsafe: {title}"
                                        )
                                    entry = html_root.joinpath(*PurePosixPath(entry_point).parts)
                                    try:
                                        entry.resolve().relative_to(html_root.resolve())
                                    except ValueError as error:
                                        raise ServicePlanError(
                                            f"Packaged HTML entry path escapes its asset: {title}"
                                        ) from error
                                    if not entry.is_file():
                                        raise ServicePlanError(
                                            f"Packaged HTML entry file is missing: {title}"
                                        )
                                    report_media_progress("media_installing", asset_id=asset_id, label=title)
                                    record = media_library.import_packaged_html(
                                        entry,
                                        metadata=packaged_record,
                                        preferred_id=media_id,
                                        title=title,
                                    )
                                else:
                                    raise ServicePlanError(
                                        f"Unsupported packaged media kind: {kind or 'unknown'}"
                                    )
                                imported_assets += 1
                                restored[asset_id] = record
                            except (OSError, RuntimeError, ValueError, ServicePlanError) as error:
                                media_restore_warnings.setdefault(
                                    ("restore", asset_id),
                                    f"Could not restore media {title}: {error}",
                                )
                    if record and media_record_matches(item, record):
                        _apply_media_record(item, record, media_library)
                    else:
                        if asset_id:
                            item.setdefault(
                                UNRESOLVED_MEDIA_IDENTITY, portable_media_identity(asset or {}),
                            )
                        if media_id and not defer_media_readiness:
                            media_restore_warnings.setdefault(
                                ("unresolved", asset_id or media_id),
                                f"Media remains unavailable: {item.get('reference') or media_id}."
                            )
                    item.pop("portable_media_asset", None)
    except (OSError, zipfile.BadZipFile) as error:
        raise ServicePlanError(f"The Service Plan could not be opened: {error}") from error

    _emit_load_progress(
        progress,
        "finalizing",
        bytes_done=bytes_done if "bytes_done" in locals() else 0,
        bytes_total=total_bytes if "total_bytes" in locals() else 0,
        asset_index=asset_total if "asset_total" in locals() else 0,
        asset_total=asset_total if "asset_total" in locals() else 0,
    )
    return {
        "presentation": presentation_settings,
        "visual_assets_root": extracted_visual_assets_root,
        "path": source_path,
        "name": str(manifest.get("name", "")).strip() or source_path.stem,
        "owner_workspace_id": str(manifest.get("owner_workspace_id", "")).strip(),
        "queue": queue,
        "queue_count": len(queue),
        "thumbnails": thumbnail_data,
        "thumbnail_count": len(thumbnail_data),
        "notes": notes,
        "warnings": list(dict.fromkeys([*warnings, *media_restore_warnings.values()])),
        "imported_assets": imported_assets,
        "imported_bibles": imported_bibles if "imported_bibles" in locals() else 0,
        "imported_hymns": imported_hymns if "imported_hymns" in locals() else 0,
        "packaged_bibles": (
            packaged_bibles
            if "packaged_bibles" in locals()
            else {
                "assets": [],
                "queue_refs": [],
            }
        ),
        "guest_bible_assets": guest_bible_assets,
        "packaged_hymns": (
            packaged_hymns
            if "packaged_hymns" in locals()
            else {
                "assets": [],
                "queue_refs": [],
            }
        ),
        "required_translations": _string_list(manifest.get("required_translations")),
    }


def export_queue_csv(path: Path, queue: list[dict]) -> Path:
    target = Path(path).expanduser().resolve()
    if target.suffix.casefold() != ".csv":
        target = target.with_suffix(".csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for item in queue:
                if not isinstance(item, dict):
                    continue
                content_type = str(item.get("type", "item"))
                reference = str(item.get("reference", ""))
                title = reference if content_type.casefold() in {"hymn", "media", "announcement"} else ""
                writer.writerow(
                    {
                        "type": content_type,
                        "reference": reference,
                        "title": title,
                        "translation": str(item.get("translation", "")),
                        "notes": str(item.get("notes", "")),
                        "payload_json": json.dumps(
                            item,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                    }
                )
        _atomic_replace(temporary, target)
    except (OSError, csv.Error, TypeError, ValueError) as error:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise ServicePlanError(f"The queue CSV could not be exported: {error}") from error
    return target


def import_queue_csv(path: Path) -> list[dict]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ServicePlanError(f"The queue CSV could not be found:\n\n{source}")
    rows: list[dict] = []
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise ServicePlanError("The queue CSV is missing a header row.")
            normalized_fields = {str(field).strip().casefold() for field in reader.fieldnames}
            if not ({"type", "reference", "title"} & normalized_fields):
                raise ServicePlanError(
                    "The queue CSV needs at least a type, reference, or title column."
                )
            for line_number, raw in enumerate(reader, start=2):
                normalized = {
                    str(key).strip().casefold(): str(value or "").strip()
                    for key, value in raw.items()
                    if key is not None
                }
                payload_text = normalized.get("payload_json", "")
                if payload_text:
                    try:
                        payload = json.loads(payload_text)
                    except json.JSONDecodeError as error:
                        raise ServicePlanError(
                            f"Invalid payload_json on CSV line {line_number}: {error.msg}"
                        ) from error
                    if not isinstance(payload, dict):
                        raise ServicePlanError(
                            f"payload_json on CSV line {line_number} must be an object."
                        )
                    rows.append(payload)
                    continue
                normalized["_csv_line"] = line_number
                rows.append({"_csv_row": normalized})
    except ServicePlanError:
        raise
    except (OSError, csv.Error, UnicodeDecodeError) as error:
        raise ServicePlanError(f"The queue CSV could not be imported: {error}") from error
    return rows
