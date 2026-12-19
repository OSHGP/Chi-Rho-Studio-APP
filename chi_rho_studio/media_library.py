from __future__ import annotations

import copy
import hashlib
import json
import math
import mimetypes
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote

from .package_origin import make_package_origin

from .html_security import (
    build_html_security_review,
    html_security_approval_is_current,
    html_security_review_status,
    inspect_html_security_tree,
    normalize_html_security_review,
)
from .html_security_approvals import (
    HtmlSecurityApprovalStore,
)
from .named_bakes import NamedBakeLibraryMixin, named_entries

from .html_scene_bake import (
    HtmlSceneBakeError,
    normalize_html_scene_bake,
)
from .html_scene_manifest import (
    HtmlSceneManifestError,
    html_scene_theme_control_value_is_valid,
    load_html_scene_manifest,
)
from .html_scene_values import (
    HtmlSceneValueError,
    html_scene_audio_control_value_is_valid,
    html_scene_image_control_value_is_valid,
    resolve_html_scene_control_values,
)

MEDIA_LIBRARY_FORMAT = "chi-rho-media-library"
MEDIA_LIBRARY_VERSION = 1
# Reserve room for workspace roots, extensions, and nested package resources.
MAX_GENERATED_MEDIA_SLUG = 32
VALID_MEDIA_KINDS = {"video", "image", "html"}
VIDEO_EXTENSIONS = {".mp4", ".webm", ".ogv", ".mov", ".m4v"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
HTML_SCENE_IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".svg",
}
HTML_SCENE_AUDIO_EXTENSIONS = {
    ".mp3",
    ".ogg",
    ".wav",
}
HTML_EXTENSIONS = {".html", ".htm"}
HTML_PACKAGE_EXTENSIONS = {".zip", ".chirho-html"}


class MediaLibraryError(RuntimeError):
    pass


def _validate_html_package_resources(root: Path, entry: Path) -> None:
    """Reject statically detected resources outside a new HTML package."""

    # ZIP extraction can expose the same Windows temp directory through its
    # long name and 8.3 short name. Resolve both paths before comparing them.
    root = Path(root).resolve()
    entry = Path(entry).resolve()
    try:
        relative_entry = entry.relative_to(root).as_posix()
    except ValueError as error:
        raise MediaLibraryError(
            "HTML package entry is outside the HTML package"
        ) from error

    detected = inspect_html_security_tree(root, relative_entry)
    if detected["local_file_directories"]:
        raise MediaLibraryError(
            "HTML package references local files outside the package. "
            "Include those files in the ZIP and use relative paths."
        )
    if detected["missing_local_resources"]:
        raise MediaLibraryError(
            "HTML package references files missing from the package. "
            "Include those files in the ZIP and use relative paths."
        )
    if detected["external_resource_origins"]:
        raise MediaLibraryError(
            "HTML package references web-hosted files. "
            "Include those files in the ZIP and use relative paths."
        )


def _html_scene_manifest(root: Path) -> dict | None:
    """Read the actual HTML tree's optional CRS scene manifest."""

    try:
        return load_html_scene_manifest(root)
    except HtmlSceneManifestError as error:
        raise MediaLibraryError(str(error)) from error


# CRS HTML Details: state-bearing scene controls.
def _html_scene_scalar_controls(
    controls: object,
) -> list[dict]:
    # Return state-bearing controls, flattening layout-only groups.
    if not isinstance(controls, list):
        return []

    flattened: list[dict] = []

    for control in controls:
        if not isinstance(control, dict):
            continue

        if str(control.get("type", "")).strip() == "group":
            flattened.extend(
                _html_scene_scalar_controls(
                    control.get("controls", [])
                )
            )
            continue

        if control.get("id"):
            flattened.append(control)

    return flattened


def html_scene_manifest_declares_audio(manifest: object) -> bool:
    """Whether an editable CRS scene offers an audio control."""

    if not isinstance(manifest, dict):
        return False

    def contains_audio(controls: object) -> bool:
        if not isinstance(controls, list):
            return False
        for control in controls:
            if not isinstance(control, dict):
                continue
            kind = str(control.get("type", "")).strip().casefold()
            if kind == "audio":
                return True
            if kind in {"group", "repeatable"} and contains_audio(
                control.get("controls", [])
            ):
                return True
        return False

    return contains_audio(manifest.get("controls", []))


def html_media_audio_capable(record: object) -> bool:
    """Derive HTML program-audio permission from the restored Media record."""

    if not isinstance(record, dict) or record.get("kind") != "html":
        return False

    manifest = record.get("crs_scene_manifest")
    if isinstance(manifest, dict):
        return html_scene_manifest_declares_audio(manifest)

    bake = record.get("crs_scene_bake")
    if isinstance(bake, dict):
        if type(record.get("html_audio_capable")) is bool:
            return record["html_audio_capable"]
        # Older baked plans have no capability marker, but a baked audio
        # asset proves that the published scene used an audio control.
        assets = bake.get("assets", {})
        return isinstance(assets, dict) and any(
            str(name).startswith("scene.audio.")
            for name in assets
        )

    # An ordinary HTML ZIP needs this workstation's checksum-bound approval.
    # Foreign plan metadata cannot carry its previous operator's approval.
    return html_security_approval_is_current(record, "audio")


def _html_scene_value_is_valid(
    control: dict,
    value: object,
) -> bool:
    control_type = str(control.get("type", ""))

    if control_type in {"text", "multiline", "markdown"}:
        return isinstance(value, str)

    if control_type == "image":
        return html_scene_image_control_value_is_valid(
            value
        )

    if control_type == "audio":
        return html_scene_audio_control_value_is_valid(
            value
        )

    if control_type == "checkbox":
        return isinstance(value, bool)

    if control_type == "choice":
        options = control.get("options", [])
        return (
            isinstance(value, str)
            and isinstance(options, list)
            and value in options
        )

    if control_type in {"theme", "theme_override"}:
        return html_scene_theme_control_value_is_valid(
            control,
            value,
        )

    if control_type in {"slider", "spinbox"}:
        minimum = control.get("min")
        maximum = control.get("max")
        return (
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(float(value))
            and not isinstance(minimum, bool)
            and isinstance(minimum, (int, float))
            and not isinstance(maximum, bool)
            and isinstance(maximum, (int, float))
            and minimum <= value <= maximum
        )

    if control_type == "repeatable":
        child_controls = control.get(
            "controls",
            [],
        )
        minimum = control.get(
            "min_items",
            0,
        )
        maximum = control.get(
            "max_items",
            25,
        )

        if (
            not isinstance(value, list)
            or not isinstance(child_controls, list)
            or not child_controls
            or isinstance(minimum, bool)
            or not isinstance(minimum, int)
            or isinstance(maximum, bool)
            or not isinstance(maximum, int)
            or len(value) < minimum
            or len(value) > maximum
        ):
            return False

        children_by_id = {
            str(child.get("id", "")): child
            for child in child_controls
            if (
                isinstance(child, dict)
                and child.get("id")
            )
        }

        for row in value:
            if not isinstance(row, dict):
                return False

            unknown_ids = {
                str(key)
                for key in row
                if str(key) not in children_by_id
            }
            if unknown_ids:
                return False

            for child_id, raw_value in row.items():
                child = children_by_id.get(
                    str(child_id)
                )
                if (
                    child is None
                    or not _html_scene_value_is_valid(
                        child,
                        raw_value,
                    )
                ):
                    return False

        return True

    return False


def _with_html_scene_manifest(
    item: dict,
    manifest: dict | None,
) -> dict:
    result = copy.deepcopy(item)

    if manifest is None:
        result.pop("crs_scene_manifest", None)
        result.pop("crs_scene_values", None)
        # Baked HTML has no editable scene manifest but retains its source
        # package release when it travels through a Service Plan.
        if not isinstance(result.get("crs_scene_bake"), dict):
            result.pop("html_package_version", None)
    else:
        result["crs_scene_manifest"] = copy.deepcopy(manifest)
        package_version = manifest.get("package_version")
        if isinstance(package_version, str) and package_version.strip():
            result["html_package_version"] = package_version.strip()
        else:
            result.pop("html_package_version", None)

        controls = _html_scene_scalar_controls(
            manifest.get("controls", [])
        )
        controls_by_id = {
            str(control.get("id", "")): control
            for control in controls
            if control.get("id")
        }

        existing_values = result.get("crs_scene_values")
        if isinstance(existing_values, dict) and controls_by_id:
            filtered_values = {}

            for key, value in existing_values.items():
                control_id = str(key)
                control = controls_by_id.get(control_id)

                if (
                    control is not None
                    and _html_scene_value_is_valid(control, value)
                ):
                    filtered_values[control_id] = copy.deepcopy(value)

            if filtered_values:
                result["crs_scene_values"] = filtered_values
            else:
                result.pop("crs_scene_values", None)
        else:
            result.pop("crs_scene_values", None)

    return result

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _bounded_volume(value: object, default: int = 100) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return int(default)


def _normalize_video_defaults(value: object) -> dict:
    defaults = value if isinstance(value, dict) else {}
    output_volume = _bounded_volume(defaults.get("output_volume", 100))
    return {
        "muted": bool(defaults.get("muted", False)),
        "loop": bool(defaults.get("loop", False)),

        "output_volume": output_volume,

    }


def _safe_slug(value: str, fallback: str = "media") -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value)).strip(".-_").lower()
    return slug or fallback


def _managed_slug(value: str, fallback: str = "media", *, suffix: str = "") -> str:
    """Bound only new filesystem names, never stored IDs or display titles."""
    budget = MAX_GENERATED_MEDIA_SLUG - len(suffix)
    slug = _safe_slug(value, fallback)[:budget].rstrip(".-_") or fallback
    return slug + suffix


def _portable_relative(value: str, label: str) -> str:
    normalized = str(value).replace("\\", "/").strip("/")
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Invalid {label} path")
    return path.as_posix()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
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


def _copy_html_tree(source_root: Path, target_dir: Path) -> None:
    source_root = Path(source_root).resolve()
    target_dir = Path(target_dir).resolve()
    if target_dir == source_root or source_root in target_dir.parents:
        raise MediaLibraryError(
            "Choose an HTML scene outside the destination Media library folder."
        )

    def ignore_unsafe(directory: str, names: list[str]) -> list[str]:
        ignored: list[str] = []
        for name in names:
            candidate = Path(directory) / name
            if name in {"__pycache__", ".git", ".svn"} or name.endswith(".pyc"):
                ignored.append(name)
            elif candidate.is_symlink():
                ignored.append(name)
        return ignored

    shutil.copytree(source_root, target_dir, symlinks=False, ignore=ignore_unsafe)


def _extract_html_package_archive(
    package_file: Path,
    target_root: Path,
) -> Path:
    """Safely extract a user-supplied HTML scene ZIP.

    The archive may either contain the scene directly at its root or wrap the
    whole scene in one top-level directory.  The scene root must contain
    index.html/index.htm, or exactly one root-level HTML entry file.
    """

    import stat
    import zipfile

    package_file = Path(package_file).expanduser().resolve()
    target_root = Path(target_root).resolve()

    if (
        not package_file.is_file()
        or package_file.suffix.lower() not in HTML_PACKAGE_EXTENSIONS
    ):
        raise MediaLibraryError("Choose an HTML scene ZIP package")

    try:
        archive = zipfile.ZipFile(package_file, "r")
    except (OSError, zipfile.BadZipFile) as error:
        raise MediaLibraryError(
            "The HTML scene package is not a valid ZIP archive"
        ) from error

    with archive:
        files: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
        total_size = 0

        for info in archive.infolist():
            raw_name = str(info.filename)

            if info.is_dir():
                continue

            if "\\" in raw_name:
                raise MediaLibraryError(
                    "HTML scene package contains an unsafe path"
                )

            member = PurePosixPath(raw_name)

            if (
                not raw_name
                or member.is_absolute()
                or ".." in member.parts
            ):
                raise MediaLibraryError(
                    "HTML scene package contains an unsafe path"
                )

            if (
                member.parts
                and member.parts[0] == "__MACOSX"
            ):
                continue
            if member.name == ".DS_Store":
                continue

            mode = (int(info.external_attr) >> 16) & 0xFFFF
            if mode and stat.S_ISLNK(mode):
                raise MediaLibraryError(
                    "HTML scene package may not contain symbolic links"
                )

            if info.flag_bits & 0x1:
                raise MediaLibraryError(
                    "Encrypted HTML scene packages are not supported"
                )

            total_size += int(info.file_size)

            if len(files) >= 2048:
                raise MediaLibraryError(
                    "HTML scene package contains too many files"
                )

            if total_size > 256 * 1024 * 1024:
                raise MediaLibraryError(
                    "HTML scene package is too large to import"
                )

            files.append((info, member))

        if not files:
            raise MediaLibraryError(
                "HTML scene package contains no files"
            )

        # Permit a conventional human-authored wrapper folder:
        #
        #   Tithes.zip
        #   └── Tithes/
        #       ├── index.html
        #       ├── crs-scene.json
        #       └── assets/
        #
        first_parts = {
            member.parts[0]
            for _info, member in files
            if member.parts
        }
        wrapped = bool(
            len(first_parts) == 1
            and all(
                len(member.parts) > 1
                for _info, member in files
            )
        )
        wrapper = next(iter(first_parts)) if wrapped else ""

        normalized: list[
            tuple[zipfile.ZipInfo, PurePosixPath]
        ] = []

        for info, member in files:
            relative = (
                PurePosixPath(*member.parts[1:])
                if wrapper
                else member
            )
            if not relative.parts:
                continue
            normalized.append((info, relative))

        root_html = [
            relative
            for _info, relative in normalized
            if len(relative.parts) == 1
            and relative.suffix.lower() in HTML_EXTENSIONS
        ]

        preferred = [
            relative
            for relative in root_html
            if relative.name.casefold() in {
                "index.html",
                "index.htm",
            }
        ]

        if len(preferred) == 1:
            entry_point = preferred[0]
        elif len(preferred) > 1:
            raise MediaLibraryError(
                "HTML scene package has multiple index entry files"
            )
        elif len(root_html) == 1:
            entry_point = root_html[0]
        elif not root_html:
            raise MediaLibraryError(
                "HTML scene package must contain a root-level HTML entry file"
            )
        else:
            raise MediaLibraryError(
                "HTML scene package has multiple possible HTML entry files; "
                "name the intended entry index.html"
            )

        target_root.mkdir(parents=True, exist_ok=False)
        seen_targets: set[str] = set()

        for info, relative in normalized:
            key = relative.as_posix().casefold()
            if key in seen_targets:
                raise MediaLibraryError(
                    "HTML scene package contains duplicate paths"
                )
            seen_targets.add(key)

            destination = target_root.joinpath(
                *relative.parts
            ).resolve()

            try:
                destination.relative_to(target_root)
            except ValueError as error:
                raise MediaLibraryError(
                    "HTML scene package contains an unsafe path"
                ) from error

            destination.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            try:
                with archive.open(info, "r") as source_handle:
                    with destination.open("wb") as target_handle:
                        shutil.copyfileobj(
                            source_handle,
                            target_handle,
                            length=1024 * 1024,
                        )
            except (
                OSError,
                RuntimeError,
                zipfile.BadZipFile,
            ) as error:
                raise MediaLibraryError(
                    "HTML scene package could not be extracted"
                ) from error

        entry_file = target_root / entry_point.as_posix()

        if not entry_file.is_file():
            raise MediaLibraryError(
                "HTML scene package entry file could not be found"
            )

        return entry_file


class MediaLibrary(NamedBakeLibraryMixin):
    """Portable JSON index for reusable video, image, and local HTML media."""

    def __init__(
        self,
        root: Path,
        *,
        url_prefix: str = "",
        html_security_approvals_path: Path | None = None,
    ):
        self.root = Path(root).expanduser().resolve()
        self.url_prefix = (
            _portable_relative(url_prefix, "media URL prefix")
            if str(url_prefix).strip()
            else ""
        )
        self.html_security_approvals_path = (
            Path(html_security_approvals_path)
            .expanduser()
            .resolve()
            if html_security_approvals_path is not None
            else None
        )
        self.items_root = self.root / "items"
        self.index_path = self.root / "media_library.json"
        self.root.mkdir(parents=True, exist_ok=True)
        self.items_root.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, dict] = {}
        self.load_warning = ""
        self._load()

    def _restore_html_security_approvals(
        self,
        review: dict,
    ) -> dict:
        """Restore locally remembered grants for one fresh HTML review."""

        if self.html_security_approvals_path is None:
            return review

        store = HtmlSecurityApprovalStore(
            self.html_security_approvals_path
        )

        try:
            return store.restore_review(
                review
            )
        except ValueError as error:
            raise MediaLibraryError(
                "Could not restore local HTML security approvals"
            ) from error

    def _remember_html_security_approvals(
        self,
        review: dict,
    ) -> None:
        """Persist one locally edited HTML review by exact checksum."""

        if self.html_security_approvals_path is None:
            return

        store = HtmlSecurityApprovalStore(
            self.html_security_approvals_path
        )

        try:
            store.remember_review(
                review
            )
        except ValueError as error:
            raise MediaLibraryError(
                "Could not remember local HTML security approvals"
            ) from error

    def _load(self) -> None:
        if not self.index_path.is_file():
            self._items = {}
            self.save()
            return
        try:
            payload = json.loads(self.index_path.read_text(encoding="utf-8"))
            if payload.get("format") != MEDIA_LIBRARY_FORMAT:
                raise ValueError("Unsupported media library format")
            if int(payload.get("schema_version", 0)) != MEDIA_LIBRARY_VERSION:
                raise ValueError("Unsupported media library schema")
            entries = payload.get("items", [])
            if not isinstance(entries, list):
                raise ValueError("Media library items must be a list")
            loaded: dict[str, dict] = {}
            for value in entries:
                item = self._normalize_item(value)
                loaded[item["id"]] = item
            self._items = loaded
        except (OSError, ValueError, TypeError, json.JSONDecodeError, AttributeError) as error:
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = self.index_path.with_name(
                f"{self.index_path.name}.invalid-{timestamp}"
            )
            try:
                self.index_path.replace(backup)
            except OSError:
                backup = self.index_path
            self._items = {}
            self.load_warning = (
                "The Media library index was invalid and a new empty index was "
                f"started. Preserved file: {backup}. Error: {error}"
            )
            try:
                self.save()
            except OSError:
                pass

    @staticmethod
    def _normalize_item(value: dict) -> dict:
        if not isinstance(value, dict):
            raise ValueError("Invalid media item")
        item_id = _safe_slug(value.get("id", ""), "")
        if not item_id:
            raise ValueError("Media item is missing an ID")
        kind = str(value.get("kind", "")).strip().casefold()
        if kind not in VALID_MEDIA_KINDS:
            raise ValueError(f"Unsupported media kind: {kind}")
        title = str(value.get("title", "")).strip() or "Untitled"
        source = value.get("source", {})
        if not isinstance(source, dict):
            raise ValueError("Media item source must be an object")
        source_type = str(source.get("type", "")).strip()
        if source_type not in {"local_file", "local_html"}:
            raise ValueError(f"Unsupported media source: {source_type}")
        raw_path = str(source.get("path", ""))
        raw_root = str(source.get("root", ""))
        raw_entry_point = str(source.get("entry_point", ""))
        path = _portable_relative(raw_path, "media") if raw_path else ""
        root = _portable_relative(raw_root, "HTML root") if raw_root else ""
        entry_point = _portable_relative(raw_entry_point, "HTML entry") if raw_entry_point else ""
        if kind == "html":
            if source_type != "local_html" or not root or not entry_point:
                raise ValueError("HTML media requires a root and entry point")
            normalized_source = {
                "type": "local_html",
                "root": root,
                "entry_point": entry_point,
            }
        else:
            if source_type != "local_file" or not path:
                raise ValueError("File media requires a relative path")
            normalized_source = {"type": "local_file", "path": path}
        item = copy.deepcopy(value)
        item.update({"id": item_id, "title": title, "kind": kind, "source": normalized_source})
        item.setdefault("added_at", _utc_now())
        item.setdefault("modified_at", item["added_at"])
        if kind in {"video", "image"}:
            item.setdefault("mime_type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        if kind == "video":
            item["playback_defaults"] = _normalize_video_defaults(
                item.get("playback_defaults", {})
            )
        return item

    @staticmethod
    def normalize_record(value: dict) -> dict:
        """Validate and normalize one portable Media record without storing it."""

        return MediaLibrary._normalize_item(value)

    def normalize_managed_record(
        self,
        value: dict,
    ) -> dict:
        """Validate one record as ownership under media/items/<Media ID>."""

        try:
            item = self.normalize_record(
                value
            )
        except (TypeError, ValueError) as error:
            raise MediaLibraryError(
                "Invalid managed Media record"
            ) from error

        item_id = str(
            item.get("id", "")
        ).strip()
        source = item.get(
            "source",
            {},
        )

        relative = (
            source.get("root")
            if item.get("kind") == "html"
            else source.get("path")
        )

        if not relative:
            raise MediaLibraryError(
                "Managed Media record is missing its source path"
            )

        target = self._absolute_relative(
            str(relative)
        )
        owned_root = (
            self.items_root
            / item_id
        ).resolve()

        try:
            target.relative_to(
                owned_root
            )
        except ValueError as error:
            raise MediaLibraryError(
                "Managed Media record source is outside its owned item root"
            ) from error

        if (
            item.get("kind") == "html"
            and target != owned_root
        ):
            raise MediaLibraryError(
                "Managed HTML Media root does not match its Media ID"
            )

        return item

    def delete_detached_managed_records(
        self,
        records: dict[str, dict],
    ) -> bool:
        """Delete exact managed roots for Media records no longer in the Library.

        Detached lifecycle ownership is validated completely before any
        filesystem mutation occurs. This method deliberately does not modify
        the Media Library index: callers use it only after the corresponding
        records have already been removed from the Library.
        """

        if not isinstance(records, dict) or not records:
            raise MediaLibraryError(
                "Detached Media deletion requires managed records"
            )

        items_root = self.items_root.resolve()
        owned_roots: list[Path] = []
        seen_ids: set[str] = set()

        for record_id, record in records.items():
            record_id = str(record_id).strip()
            if not record_id or not isinstance(record, dict):
                raise MediaLibraryError(
                    "Detached Media deletion contains an invalid record"
                )

            normalized = self.normalize_managed_record(record)
            normalized_id = str(normalized.get("id", "")).strip()

            if normalized_id != record_id:
                raise MediaLibraryError(
                    "Detached Media deletion ID does not match its record"
                )

            if normalized_id in seen_ids:
                raise MediaLibraryError(
                    "Detached Media deletion contains duplicate ownership"
                )
            seen_ids.add(normalized_id)

            if normalized_id in self._items:
                raise MediaLibraryError(
                    "Detached Media is currently registered in the Media Library"
                )

            owned_root = (
                self.items_root
                / normalized_id
            ).resolve()

            if owned_root.parent != items_root:
                raise MediaLibraryError(
                    "Detached Media ownership root is invalid"
                )

            if owned_root.exists() and not owned_root.is_dir():
                raise MediaLibraryError(
                    "Detached Media ownership root is not a directory"
                )

            owned_roots.append(owned_root)

        for owned_root in owned_roots:
            if owned_root.exists():
                shutil.rmtree(owned_root)

        return True

    def _payload(self) -> dict:
        return {
            "format": MEDIA_LIBRARY_FORMAT,
            "schema_version": MEDIA_LIBRARY_VERSION,
            "items": sorted(
                (copy.deepcopy(item) for item in self._items.values()),
                key=lambda item: (str(item.get("title", "")).casefold(), item["id"]),
            ),
        }

    def save(self) -> None:
        temporary = self.index_path.with_suffix(self.index_path.suffix + ".tmp")
        temporary.write_text(json.dumps(self._payload(), indent=2), encoding="utf-8")
        temporary.replace(self.index_path)

    def reload(self) -> None:
        """Reload the portable index after a background Service Plan import."""
        self.load_warning = ""
        self._load()

    def _absolute_relative(self, relative: str) -> Path:
        target = (self.root / relative).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as error:
            raise MediaLibraryError("Media path escapes the portable workspace") from error
        return target

    def _html_scene_assets_root(
        self,
        item_id: str,
    ) -> Path:
        """Return one HTML Media instance's managed scene-image root."""

        item_id = _safe_slug(
            item_id,
            "",
        )
        if not item_id:
            raise MediaLibraryError(
                "HTML scene image asset requires a valid Media ID"
            )

        root = (
            self.root
            / "html-scene-assets"
            / item_id
        ).resolve()

        try:
            root.relative_to(
                self.root
            )
        except ValueError as error:
            raise MediaLibraryError(
                "HTML scene image asset path escapes "
                "the portable workspace"
            ) from error

        return root

    def install_html_scene_image_asset(
        self,
        item_id: str,
        source: Path,
    ) -> str:
        """Copy one operator-selected image into managed scene storage.

        The returned value is renderer-safe scene state. Each selection gets
        a fresh asset identity; older unreferenced files are intentionally
        retained for later orphan management.
        """

        item_id = str(
            item_id
        ).strip()

        item = self.get(
            item_id
        )
        if item is None:
            raise MediaLibraryError(
                "HTML scene Media item was not found"
            )

        if (
            item.get("kind") != "html"
            or not isinstance(
                item.get(
                    "crs_scene_manifest"
                ),
                dict,
            )
        ):
            raise MediaLibraryError(
                "Scene image assets require editable "
                "CRS HTML Media"
            )

        source = Path(
            source
        ).expanduser().resolve()

        if not source.is_file():
            raise MediaLibraryError(
                "The selected scene image could not be found"
            )

        suffix = source.suffix.casefold()
        if suffix not in HTML_SCENE_IMAGE_EXTENSIONS:
            raise MediaLibraryError(
                "HTML scene images must be PNG, JPEG, "
                "WebP, or SVG"
            )

        owner_root = (
            self._html_scene_assets_root(
                item_id
            )
        )
        owner_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        while True:
            asset_id = uuid.uuid4().hex
            target = (
                owner_root
                / f"{asset_id}{suffix}"
            )

            if not target.exists():
                break

        try:
            shutil.copy2(
                source,
                target,
            )
        except OSError as error:
            try:
                target.unlink(
                    missing_ok=True
                )
            except OSError:
                pass

            raise MediaLibraryError(
                "The scene image could not be copied "
                f"into the workspace: {error}"
            ) from error

        relative = target.relative_to(
            self.root
        ).as_posix()

        managed_url = (
            "/user-assets/"
            + quote(
                relative,
                safe="/",
            )
        )
        stored = self._items[item_id]
        names = stored.get("crs_scene_image_filenames")
        if not isinstance(names, dict):
            names = {}
            stored["crs_scene_image_filenames"] = names
        names[managed_url] = source.name
        self.save()
        return managed_url

    def html_scene_image_filename(
        self,
        item_id: str,
        managed_url: str,
    ) -> str:
        """Return the original name for a selected, managed scene image."""

        item = self._items.get(str(item_id))
        if not isinstance(item, dict):
            return ""
        names = item.get("crs_scene_image_filenames")
        if not isinstance(names, dict):
            return ""
        name = names.get(str(managed_url))
        return name if isinstance(name, str) else ""

    def install_html_scene_audio_asset(
        self,
        item_id: str,
        source: Path,
    ) -> str:
        """Copy one operator-selected audio file into managed scene storage."""

        item_id = str(item_id).strip()

        item = self.get(item_id)
        if item is None:
            raise MediaLibraryError(
                "HTML scene Media item was not found"
            )

        if (
            item.get("kind") != "html"
            or not isinstance(
                item.get("crs_scene_manifest"),
                dict,
            )
        ):
            raise MediaLibraryError(
                "Scene audio assets require editable "
                "CRS HTML Media"
            )

        source = Path(source).expanduser().resolve()

        if not source.is_file():
            raise MediaLibraryError(
                "The selected scene audio could not be found"
            )

        suffix = source.suffix.casefold()
        if suffix not in HTML_SCENE_AUDIO_EXTENSIONS:
            raise MediaLibraryError(
                "HTML scene audio must be MP3, OGG, or WAV"
            )

        owner_root = self._html_scene_assets_root(
            item_id
        )
        owner_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        while True:
            asset_id = uuid.uuid4().hex
            target = owner_root / f"{asset_id}{suffix}"
            if not target.exists():
                break

        try:
            shutil.copy2(source, target)
        except OSError as error:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass

            raise MediaLibraryError(
                "The scene audio could not be copied "
                f"into the workspace: {error}"
            ) from error

        relative = target.relative_to(
            self.root
        ).as_posix()

        managed_url = "/user-assets/" + quote(relative, safe="/")
        stored = self._items[item_id]
        names = stored.get("crs_scene_audio_filenames")
        if not isinstance(names, dict):
            names = {}
            stored["crs_scene_audio_filenames"] = names
        names[managed_url] = source.name
        self.save()
        return managed_url

    def html_scene_audio_filename(self, item_id: str, managed_url: str) -> str:
        """Display metadata only; playback still uses the owned managed URL."""
        item = self._items.get(str(item_id))
        if not isinstance(item, dict):
            return ""
        names = item.get("crs_scene_audio_filenames")
        if not isinstance(names, dict):
            return ""
        name = names.get(str(managed_url))
        return name if isinstance(name, str) else ""


    def resolve_html_scene_image_asset(
        self,
        item_id: str,
        asset_url: str,
    ) -> Path:
        """Resolve one managed scene-image URL for its owning Media item."""

        item_id = str(
            item_id
        ).strip()

        item = self.get(
            item_id
        )
        if item is None:
            raise MediaLibraryError(
                "HTML scene Media item was not found"
            )

        if (
            item.get("kind") != "html"
            or not isinstance(
                item.get(
                    "crs_scene_manifest"
                ),
                dict,
            )
        ):
            raise MediaLibraryError(
                "Scene image assets require editable "
                "CRS HTML Media"
            )

        if not html_scene_image_control_value_is_valid(
            asset_url
        ):
            raise MediaLibraryError(
                "Invalid HTML scene image asset URL"
            )

        if not asset_url:
            raise MediaLibraryError(
                "HTML scene image asset URL is empty"
            )

        prefix = (
            "/user-assets/"
            "html-scene-assets/"
        )

        relative_text = unquote(
            str(asset_url)[
                len(prefix):
            ]
        ).replace(
            "\\",
            "/",
        )

        relative = PurePosixPath(
            relative_text
        )

        # Managed storage is exactly:
        #
        # html-scene-assets/<Media ID>/<asset filename>
        #
        # Do not permit another Media instance, nested paths, or traversal.
        if (
            len(relative.parts) != 2
            or relative.parts[0]
            != item_id
            or relative.parts[1]
            in {"", ".", ".."}
        ):
            raise MediaLibraryError(
                "HTML scene image asset belongs to "
                "another Media item"
            )

        suffix = PurePosixPath(
            relative.parts[1]
        ).suffix.casefold()

        if suffix not in HTML_SCENE_IMAGE_EXTENSIONS:
            raise MediaLibraryError(
                "Unsupported HTML scene image asset type"
            )

        owner_root = (
            self._html_scene_assets_root(
                item_id
            )
        )

        target = owner_root.joinpath(
            relative.parts[1]
        ).resolve()

        try:
            target.relative_to(
                owner_root
            )
        except ValueError as error:
            raise MediaLibraryError(
                "HTML scene image asset escapes "
                "its owning Media item"
            ) from error

        if not target.is_file():
            raise MediaLibraryError(
                "HTML scene image asset could not be found"
            )

        return target

    def resolve_html_scene_audio_asset(
        self,
        item_id: str,
        asset_url: str,
    ) -> Path:
        """Resolve one managed scene-audio URL for its owning Media item."""

        item_id = str(item_id).strip()

        item = self.get(item_id)
        if item is None:
            raise MediaLibraryError(
                "HTML scene Media item was not found"
            )

        if (
            item.get("kind") != "html"
            or not isinstance(
                item.get("crs_scene_manifest"),
                dict,
            )
        ):
            raise MediaLibraryError(
                "Scene audio assets require editable "
                "CRS HTML Media"
            )

        if not html_scene_audio_control_value_is_valid(
            asset_url
        ):
            raise MediaLibraryError(
                "Invalid HTML scene audio asset URL"
            )

        if not asset_url:
            raise MediaLibraryError(
                "HTML scene audio asset URL is empty"
            )

        prefix = (
            "/user-assets/"
            "html-scene-assets/"
        )

        relative_text = unquote(
            str(asset_url)[len(prefix):]
        ).replace(chr(92), "/")

        relative = PurePosixPath(relative_text)

        if (
            len(relative.parts) != 2
            or relative.parts[0] != item_id
            or relative.parts[1] in {"", ".", ".."}
        ):
            raise MediaLibraryError(
                "HTML scene audio asset belongs to "
                "another Media item"
            )

        suffix = PurePosixPath(
            relative.parts[1]
        ).suffix.casefold()

        if suffix not in HTML_SCENE_AUDIO_EXTENSIONS:
            raise MediaLibraryError(
                "Unsupported HTML scene audio asset type"
            )

        owner_root = self._html_scene_assets_root(
            item_id
        )

        target = owner_root.joinpath(
            relative.parts[1]
        ).resolve()

        try:
            target.relative_to(owner_root)
        except ValueError as error:
            raise MediaLibraryError(
                "HTML scene audio asset escapes "
                "its owning Media item"
            ) from error

        if not target.is_file():
            raise MediaLibraryError(
                "HTML scene audio asset could not be found"
            )

        return target

    def source_path(self, item_or_id: dict | str) -> Path:
        item = self.get(item_or_id) if isinstance(item_or_id, str) else item_or_id
        if not item:
            raise MediaLibraryError("Media item was not found")
        source = item["source"]
        if item["kind"] == "html":
            return self._absolute_relative(f"{source['root']}/{source['entry_point']}")
        return self._absolute_relative(source["path"])

    def html_package_root(self, item: dict) -> Path | None:
        """Return the active HTML package root, including nested entry points."""
        source = item.get("source", {})
        if item.get("kind") != "html" or not isinstance(source, dict):
            return None
        relative = source.get("root")
        if source.get("type") != "local_html" or not isinstance(relative, str) or not relative:
            return None
        try:
            return self._absolute_relative(relative)
        except (MediaLibraryError, OSError, ValueError, RuntimeError):
            return None

    def source_url(self, item_or_id: dict | str) -> str:
        item = self.get(item_or_id) if isinstance(item_or_id, str) else item_or_id
        if not item:
            return ""
        source = item["source"]
        relative = (
            f"{source['root']}/{source['entry_point']}"
            if item["kind"] == "html"
            else source["path"]
        )
        if self.url_prefix:
            relative = f"{self.url_prefix}/{relative}"
        return f"/user-assets/{quote(relative, safe='/')}"

    def get(self, item_id: str) -> dict | None:
        value = self._items.get(str(item_id))
        return copy.deepcopy(value) if value is not None else None

    def list_items(self) -> list[dict]:
        result: list[dict] = []
        for item in self._items.values():
            value = copy.deepcopy(item)
            try:
                value["missing"] = not self.source_path(item).is_file()
            except MediaLibraryError:
                value["missing"] = True
            value["url"] = self.source_url(item)
            result.append(value)
        return sorted(result, key=lambda item: (item["title"].casefold(), item["id"]))

    @staticmethod
    def _linked_bake_is_valid(
        source_item: dict,
        items_by_id: dict[str, dict],
    ) -> bool:
        """Return whether an editable CRS source owns a usable baked record."""

        if not isinstance(
            source_item.get("crs_scene_manifest"),
            dict,
        ):
            return False

        baked_id = str(
            source_item.get(
                "crs_scene_baked_media_id",
                "",
            )
        ).strip()
        if not baked_id:
            return False

        baked = items_by_id.get(baked_id)
        if (
            not isinstance(baked, dict)
            or baked.get("kind") != "html"
            or isinstance(
                baked.get("crs_scene_manifest"),
                dict,
            )
        ):
            return False

        try:
            normalize_html_scene_bake(
                baked.get("crs_scene_bake")
            )
        except HtmlSceneBakeError:
            return False

        return True

    def list_settings_items(self) -> list[dict]:
        """Return the one-row-per-logical-Media Settings projection.

        Ordinary Media is unchanged. An editable CRS source appears until it
        has a valid linked Bake. Once published, the baked artifact represents
        that logical scene in Settings and the internal editable source is
        hidden from the table.
        """

        items = self.list_items()
        items_by_id = {
            str(item.get("id", "")): item
            for item in items
        }

        hidden_source_ids = {
            str(item.get("id", ""))
            for item in items
            if not isinstance(item.get("crs_named_bakes"), list)
            and self._linked_bake_is_valid(
                item,
                items_by_id,
            )
        }

        return [
            item
            for item in items
            if str(item.get("id", ""))
            not in hidden_source_ids
            and not (self.named_owner(item["id"]) and not isinstance(item.get("crs_scene_manifest"), dict))
        ]

    def is_presentation_eligible(self, item: dict, *, named_revisions=None) -> bool:
        """Check whether this record can be reused as a presentation target."""
        if isinstance(item.get("crs_scene_manifest"), dict):
            return False
        if (
            str(item.get("kind", "")).casefold() == "html"
            and html_security_review_status(item) != "ready"
        ):
            return False
        if named_revisions is None:
            named_revisions = self._named_presentation_revisions()
        owned, current = named_revisions
        return item["id"] not in owned or item["id"] in current

    def list_presentation_items(self) -> list[dict]:
        """Return the reusable presentation choices in library order."""
        named_revisions = self._named_presentation_revisions()
        owned, current = named_revisions
        items = []
        for item in self.list_items():
            if not self.is_presentation_eligible(item, named_revisions=named_revisions):
                continue
            if item["id"] in owned:
                source, entry = current[item["id"]]
                item["title"] = source["title"] + "-" + entry["name"]
            items.append(item)
        return items

    def editable_source_for(
        self,
        item_id: str,
    ) -> dict | None:
        """Resolve a Settings item to its editable Host source when present.

        An editable CRS source resolves to itself. Its linked baked artifact
        resolves back to that hidden source. Ordinary Media and standalone
        baked HTML resolve to themselves.
        """

        item_id = str(item_id).strip()
        item = self.get(item_id)
        if item is None:
            return None

        owner = self.named_owner(item_id)
        if owner is not None and isinstance(owner.get("crs_named_bakes"), list):
            return owner

        if isinstance(
            item.get("crs_scene_manifest"),
            dict,
        ):
            return item

        if (
            item.get("kind") == "html"
            and isinstance(
                item.get("crs_scene_bake"),
                dict,
            )
        ):
            for candidate in self._items.values():
                if not isinstance(
                    candidate.get("crs_scene_manifest"),
                    dict,
                ):
                    continue
                if (
                    str(
                        candidate.get(
                            "crs_scene_baked_media_id",
                            "",
                        )
                    ).strip()
                    == item_id
                ):
                    return copy.deepcopy(candidate)

        return item

    def _logical_pair_ids(
        self,
        item_id: str,
    ) -> tuple[str, str | None]:
        """Resolve one Media ID to its editable source and optional Bake."""

        requested_id = str(item_id).strip()
        item = self._items.get(requested_id)
        if item is None:
            return "", None

        owner = self.named_owner(requested_id)
        if owner is not None and isinstance(owner.get('crs_named_bakes'), list):
            return owner['id'], (requested_id if requested_id != owner['id']
                                 else owner.get('crs_scene_baked_media_id') or None)

        if isinstance(
            item.get("crs_scene_manifest"),
            dict,
        ):
            if self._linked_bake_is_valid(
                item,
                self._items,
            ):
                baked_id = str(
                    item.get(
                        "crs_scene_baked_media_id",
                        "",
                    )
                ).strip()
                return requested_id, baked_id
            return requested_id, None

        if (
            item.get("kind") == "html"
            and isinstance(
                item.get("crs_scene_bake"),
                dict,
            )
        ):
            for candidate in self._items.values():
                if not isinstance(
                    candidate.get("crs_scene_manifest"),
                    dict,
                ):
                    continue
                if (
                    str(
                        candidate.get(
                            "crs_scene_baked_media_id",
                            "",
                        )
                    ).strip()
                    != requested_id
                ):
                    continue
                if self._linked_bake_is_valid(
                    candidate,
                    self._items,
                ):
                    return (
                        str(candidate.get("id", "")),
                        requested_id,
                    )

        return requested_id, None

    def logical_item_ids(
        self,
        item_id: str,
    ) -> tuple[str, ...]:
        """Return all Media IDs owned by one logical Settings item."""

        owner = self.named_owner(item_id)
        if owner is not None and isinstance(owner.get("crs_named_bakes"), list):
            return tuple(dict.fromkeys([owner["id"], *owner.get("crs_named_revision_ids", [])]))
        source_id, baked_id = self._logical_pair_ids(
            item_id
        )
        if not source_id:
            return ()

        item_ids = [source_id]
        if baked_id and baked_id != source_id:
            item_ids.append(baked_id)

        return tuple(item_ids)

    def has_editable_source_pair(
        self,
        item_id: str,
    ) -> bool:
        """Return whether this logical Media item owns source + Bake records."""

        source_id, baked_id = self._logical_pair_ids(
            item_id
        )
        return bool(source_id and baked_id)

    def rename_logical_item(
        self,
        item_id: str,
        title: str,
    ) -> dict:
        """Rename one logical Media item, keeping a CRS source/Bake pair aligned."""

        requested_id = str(item_id).strip()
        if requested_id not in self._items:
            raise MediaLibraryError(
                "Media item was not found"
            )

        title = str(title).strip()
        if not title:
            raise MediaLibraryError(
                "Enter a media name"
            )

        source_id, baked_id = self._logical_pair_ids(
            requested_id
        )
        item_ids = list(self.logical_item_ids(requested_id))

        previous = {
            current_id: copy.deepcopy(
                self._items[current_id]
            )
            for current_id in item_ids
        }

        now = _utc_now()
        try:
            for current_id in item_ids:
                record = self._items[current_id]
                record["title"] = (title + "-" + record.get("crs_named_name", "View 1")
                                   if current_id != source_id and isinstance(self._items[source_id].get("crs_named_bakes"), list)
                                   else title)
                self._items[current_id][
                    "modified_at"
                ] = now
            self.save()
        except Exception:
            for current_id, value in previous.items():
                self._items[current_id] = value
            raise

        return (
            self.get(requested_id)
            or self.get(source_id)
            or {}
        )

    def remove_logical_item(
        self,
        item_id: str,
        delete_files: bool = False,
    ) -> bool:
        """Remove one logical Media item and both halves of a CRS pair."""

        requested_id = str(item_id).strip()
        if requested_id not in self._items:
            return False

        source_id, baked_id = self._logical_pair_ids(
            requested_id
        )
        item_ids = list(self.logical_item_ids(requested_id))

        removed = {
            current_id: copy.deepcopy(
                self._items[current_id]
            )
            for current_id in item_ids
            if current_id in self._items
        }
        if not removed:
            return False

        try:
            for current_id in removed:
                self._items.pop(current_id, None)
            self.save()
        except Exception:
            self._items.update(removed)
            raise

        if delete_files:
            for item in removed.values():
                source = item.get("source", {})
                relative = (
                    source.get("root")
                    if item.get("kind") == "html"
                    else source.get("path")
                )
                if not relative:
                    continue

                target = self._absolute_relative(
                    str(relative)
                )
                if target.is_file():
                    target.unlink(missing_ok=True)
                    parent = target.parent
                else:
                    parent = target

                try:
                    parent.relative_to(
                        self.items_root
                    )
                except ValueError:
                    continue

                if parent.is_dir():
                    shutil.rmtree(
                        parent,
                        ignore_errors=True,
                    )

        return True

    @staticmethod
    def display_label(item: dict) -> str:
        names = {"video": "Video", "image": "Image", "html": "HTML"}
        prefix = f"Missing {names.get(item.get('kind'), 'Media')}" if item.get("missing") else names.get(item.get("kind"), "Media")
        return f"[{prefix}] {item.get('title') or 'Untitled'}"

    def _new_id(self, title: str, *, suffix: str = "") -> str:
        base = _managed_slug(title, suffix=suffix)
        while True:
            candidate = f"{base}-{uuid.uuid4().hex[:8]}"
            if candidate not in self._items:
                return candidate

    def _new_staging_path(self, operation: str, item_id: str) -> Path:
        """Choose a compact sibling path without embedding a legacy long ID."""
        identity = hashlib.sha256(item_id.encode("utf-8")).hexdigest()[:8]
        while True:
            path = self.items_root / f".{operation}-{identity}-{uuid.uuid4().hex[:12]}"
            if not path.exists() and not path.is_symlink():
                return path

    def import_file(self, source: Path, kind: str, title: str = "") -> dict:
        source = Path(source).expanduser().resolve()
        kind = str(kind).casefold()
        if kind not in {"video", "image"}:
            raise MediaLibraryError("Choose video or image for a file import")
        if not source.is_file():
            raise MediaLibraryError("The selected media file could not be found")
        allowed = VIDEO_EXTENSIONS if kind == "video" else IMAGE_EXTENSIONS
        if source.suffix.lower() not in allowed:
            raise MediaLibraryError(f"Unsupported {kind} file: {source.suffix or source.name}")
        title = str(title).strip() or source.stem.replace("_", " ")
        item_id = self._new_id(title)
        target_dir = self.items_root / item_id
        target_dir.mkdir(parents=True, exist_ok=False)
        target_name = _managed_slug(source.stem, kind) + source.suffix.lower()
        target = target_dir / target_name
        try:
            shutil.copy2(source, target)
            relative = target.relative_to(self.root).as_posix()
            now = _utc_now()
            item = {
                "id": item_id,
                "title": title,
                "kind": kind,
                "source": {"type": "local_file", "path": relative},
                "original_filename": source.name,
                "mime_type": mimetypes.guess_type(target.name)[0] or "application/octet-stream",
                "file_extension": target.suffix.lower(),
                "checksum_sha256": _sha256(target),
                "added_at": now,
                "modified_at": now,
            }
            self._items[item_id] = self._normalize_item(item)
            self.save()
            return self.get(item_id) or item
        except Exception:
            shutil.rmtree(target_dir, ignore_errors=True)
            raise

    def import_html_package(
        self,
        package_file: Path,
        title: str = "",
    ) -> dict:
        """Validate and import a multi-file HTML scene ZIP."""

        import tempfile

        package_file = Path(package_file).expanduser().resolve()
        title = str(title).strip()

        with tempfile.TemporaryDirectory(
            prefix="chi-rho-html-package-"
        ) as temporary:
            staging_root = Path(temporary) / "scene"
            staged_entry = _extract_html_package_archive(
                package_file,
                staging_root,
            )
            _validate_html_package_resources(
                staging_root,
                staged_entry,
            )
            manifest = _html_scene_manifest(staged_entry.parent) or {}
            effective_title = (title or manifest.get('suggested_name', '')
                               or package_file.stem.replace('_', ' '))
            return self.import_html(
                staged_entry,
                effective_title,
            )

    def relink_html(
        self,
        item_id: str,
        source: Path,
    ) -> dict:
        """Relink HTML from an explicit ZIP package."""

        import tempfile

        source = Path(source).expanduser().resolve()
        suffix = source.suffix.lower()

        with tempfile.TemporaryDirectory(
            prefix="chi-rho-html-relink-"
        ) as temporary:
            temporary_root = Path(temporary)

            if suffix not in HTML_PACKAGE_EXTENSIONS:
                raise MediaLibraryError(
                    "Choose an HTML scene ZIP package"
                )
            staging_root = temporary_root / "scene"
            staged_entry = _extract_html_package_archive(
                source,
                staging_root,
            )
            _validate_html_package_resources(
                staging_root,
                staged_entry,
            )

            return self.relink(
                item_id,
                staged_entry,
            )

    def import_html(self, entry_file: Path, title: str = "") -> dict:
        entry_file = Path(entry_file).expanduser().resolve()
        if not entry_file.is_file() or entry_file.suffix.lower() not in HTML_EXTENSIONS:
            raise MediaLibraryError("Choose an HTML or HTM entry file")
        source_root = entry_file.parent
        manifest = _html_scene_manifest(source_root) or {}
        title = (str(title).strip() or manifest.get('suggested_name', '')
                 or source_root.name.replace("_", " ") or entry_file.stem)
        item_id = self._new_id(title)
        target_dir = self.items_root / item_id
        try:
            _copy_html_tree(source_root, target_dir)
            scene_manifest = _html_scene_manifest(target_dir)
            relative_root = target_dir.relative_to(self.root).as_posix()
            entry_point = entry_file.relative_to(source_root).as_posix()
            checksum = _tree_sha256(target_dir)
            detected = inspect_html_security_tree(
                target_dir,
                entry_point,
            )
            security_review = build_html_security_review(
                checksum,
                detected,
            )
            security_review = self._restore_html_security_approvals(
                security_review
            )
            now = _utc_now()
            item = {
                "id": item_id,
                "title": title,
                "kind": "html",
                "source": {
                    "type": "local_html",
                    "root": relative_root,
                    "entry_point": entry_point,
                },
                "original_filename": entry_file.name,
                "file_extension": entry_file.suffix.lower(),
                "package_checksum_sha256": checksum,
                "html_security_review": security_review,
                "added_at": now,
                "modified_at": now,
            }
            item = _with_html_scene_manifest(
                item,
                scene_manifest,
            )
            if scene_manifest and scene_manifest.get("package_id"):
                item["package_origin"] = make_package_origin(
                    "html", scene_manifest["package_id"],
                    scene_manifest.get("package_version", ""), scene_manifest["package_id"],
                )
            self._items[item_id] = self._normalize_item(item)
            self.save()
            return self.get(item_id) or item
        except Exception:
            self._items.pop(item_id, None)
            shutil.rmtree(target_dir, ignore_errors=True)
            raise

    def import_packaged_file(
        self,
        source: Path,
        *,
        kind: str,
        metadata: dict | None = None,
        preferred_id: str = "",
        title: str = "",
    ) -> dict:
        """Restore a Video or Image embedded in a portable Service Plan.

        A matching checksum is reused. A missing library item with the same ID
        is repaired in place. An occupied ID with different content is never
        overwritten; a new stable library ID is created instead.
        """

        source = Path(source).expanduser().resolve()
        kind = str(kind).casefold()
        if kind not in {"video", "image"}:
            raise MediaLibraryError("Packaged file media must be Video or Image")
        if not source.is_file():
            raise MediaLibraryError("The packaged media file could not be found")
        allowed = VIDEO_EXTENSIONS if kind == "video" else IMAGE_EXTENSIONS
        if source.suffix.lower() not in allowed:
            raise MediaLibraryError(
                f"Unsupported packaged {kind} file: {source.suffix or source.name}"
            )

        metadata = copy.deepcopy(metadata) if isinstance(metadata, dict) else {}
        checksum = _sha256(source)
        title = str(title).strip() or str(metadata.get("title", "")).strip() or source.stem.replace("_", " ")
        preferred = _safe_slug(preferred_id, "")
        item_id = ""

        if preferred:
            existing = self.get(preferred)
            if existing and existing.get("kind") == kind:
                try:
                    existing_path = self.source_path(existing)
                except MediaLibraryError:
                    existing_path = Path()
                if existing_path.is_file():
                    existing_checksum = str(existing.get("checksum_sha256", ""))
                    if existing_checksum and existing_checksum == checksum:
                        return existing
                else:
                    item_id = preferred
                    shutil.rmtree(self.items_root / preferred, ignore_errors=True)
            elif not existing:
                # A directory can outlive its Media Library index entry
                # after an interrupted/older workflow. Do not assume an
                # unregistered filesystem path is safe to overwrite.
                # Preserve that orphan and allocate a new ID instead.
                preferred_dir = self.items_root / preferred
                if not preferred_dir.exists():
                    item_id = preferred

        if not item_id:
            for existing in self._items.values():
                if (
                    existing.get("kind") == kind
                    and str(existing.get("checksum_sha256", "")) == checksum
                ):
                    try:
                        if self.source_path(existing).is_file():
                            return self.get(existing["id"]) or copy.deepcopy(existing)
                    except MediaLibraryError:
                        continue
            item_id = self._new_id(title)

        target_dir = self.items_root / item_id
        target_dir.mkdir(parents=True, exist_ok=False)
        target_name = _managed_slug(source.stem, kind) + source.suffix.lower()
        target = target_dir / target_name
        try:
            shutil.copy2(source, target)
            relative = target.relative_to(self.root).as_posix()
            now = _utc_now()
            item = metadata
            item.update(
                {
                    "id": item_id,
                    "title": title,
                    "kind": kind,
                    "source": {"type": "local_file", "path": relative},
                    "original_filename": str(metadata.get("original_filename", "")) or source.name,
                    "mime_type": mimetypes.guess_type(target.name)[0]
                    or "application/octet-stream",
                    "file_extension": target.suffix.lower(),
                    "checksum_sha256": checksum,
                    "added_at": str(metadata.get("added_at", "")) or now,
                    "modified_at": now,
                }
            )
            self._items[item_id] = self._normalize_item(item)
            self.save()
            return self.get(item_id) or item
        except Exception:
            shutil.rmtree(target_dir, ignore_errors=True)
            raise

    def import_packaged_html(
        self,
        entry_file: Path,
        *,
        metadata: dict | None = None,
        preferred_id: str = "",
        title: str = "",
    ) -> dict:
        """Restore a local HTML tree embedded in a portable Service Plan."""

        entry_file = Path(entry_file).expanduser().resolve()
        if not entry_file.is_file() or entry_file.suffix.lower() not in HTML_EXTENSIONS:
            raise MediaLibraryError("The packaged HTML entry file is invalid")
        source_root = entry_file.parent
        metadata = copy.deepcopy(metadata) if isinstance(metadata, dict) else {}

        # Security approval is local operator state. A portable/foreign HTML
        # package may carry descriptive metadata, but it cannot grant itself
        # permission to use sensitive HTML capabilities on this workstation.
        metadata.pop("html_security_review", None)

        scene_manifest = _html_scene_manifest(source_root)
        checksum = _tree_sha256(source_root)
        title = str(title).strip() or str(metadata.get("title", "")).strip() or source_root.name.replace("_", " ") or entry_file.stem
        preferred = _safe_slug(preferred_id, "")
        item_id = ""

        if preferred:
            existing = self.get(preferred)
            if existing and existing.get("kind") == "html":
                try:
                    existing_path = self.source_path(existing)
                except MediaLibraryError:
                    existing_path = Path()
                if existing_path.is_file():
                    if str(existing.get("package_checksum_sha256", "")) == checksum:
                        refreshed = _with_html_scene_manifest(
                            existing,
                            scene_manifest,
                        )
                        if refreshed != existing:
                            self._items[existing["id"]] = self._normalize_item(
                                refreshed
                            )
                            self.save()
                            return self.get(existing["id"]) or refreshed
                        return existing
                else:
                    item_id = preferred
                    shutil.rmtree(self.items_root / preferred, ignore_errors=True)
            elif not existing:
                # A directory can outlive its Media Library index entry
                # after an interrupted/older workflow. Do not assume an
                # unregistered filesystem path is safe to overwrite.
                # Preserve that orphan and allocate a new ID instead.
                preferred_dir = self.items_root / preferred
                if not preferred_dir.exists():
                    item_id = preferred

        if not item_id:
            for existing in self._items.values():
                if (
                    existing.get("kind") == "html"
                    and str(existing.get("package_checksum_sha256", "")) == checksum
                ):
                    try:
                        if self.source_path(existing).is_file():
                            refreshed = _with_html_scene_manifest(
                                existing,
                                scene_manifest,
                            )
                            if refreshed != existing:
                                self._items[existing["id"]] = self._normalize_item(
                                    refreshed
                                )
                                self.save()
                                return self.get(existing["id"]) or refreshed
                            return self.get(existing["id"]) or copy.deepcopy(existing)
                    except MediaLibraryError:
                        continue
            item_id = self._new_id(title)

        target_dir = self.items_root / item_id
        try:
            _copy_html_tree(source_root, target_dir)
            relative_root = target_dir.relative_to(self.root).as_posix()
            entry_point = entry_file.relative_to(source_root).as_posix()
            detected = inspect_html_security_tree(
                target_dir,
                entry_point,
            )
            security_review = build_html_security_review(
                checksum,
                detected,
            )
            security_review = self._restore_html_security_approvals(
                security_review
            )
            now = _utc_now()
            item = metadata
            item.update(
                {
                    "id": item_id,
                    "title": title,
                    "kind": "html",
                    "source": {
                        "type": "local_html",
                        "root": relative_root,
                        "entry_point": entry_point,
                    },
                    "original_filename": str(metadata.get("original_filename", "")) or entry_file.name,
                    "file_extension": entry_file.suffix.lower(),
                    "package_checksum_sha256": checksum,
                    "html_security_review": security_review,
                    "added_at": str(metadata.get("added_at", "")) or now,
                    "modified_at": now,
                }
            )
            item = _with_html_scene_manifest(
                item,
                scene_manifest,
            )
            self._items[item_id] = self._normalize_item(item)
            self.save()
            return self.get(item_id) or item
        except Exception:
            shutil.rmtree(target_dir, ignore_errors=True)
            raise

    def publish_html_scene_bake(
        self,
        source_media_id: str,
        baked_root: Path,
        bake_snapshot: dict,
    ) -> dict:
        """Create or atomically replace one CRS scene's published HTML artifact.

        The editable CRS source remains its own Media record. That source owns
        the Host-local link to one stable baked Media ID. The baked artifact
        carries only portable Bake provenance and behaves as ordinary HTML.
        """

        source_media_id = str(source_media_id).strip()
        source_item = self.get(source_media_id)
        if source_item is None:
            raise MediaLibraryError(
                "CRS HTML source media was not found"
            )
        if source_item.get("kind") != "html":
            raise MediaLibraryError(
                "CRS scene Bake source must be HTML media"
            )
        if not isinstance(
            source_item.get("crs_scene_manifest"),
            dict,
        ):
            raise MediaLibraryError(
                "CRS scene Bake source is not an editable CRS HTML scene"
            )

        try:
            bake = normalize_html_scene_bake(bake_snapshot)
        except HtmlSceneBakeError as error:
            raise MediaLibraryError(str(error)) from error

        source_info = source_item.get("source", {})
        if not isinstance(source_info, dict):
            raise MediaLibraryError(
                "CRS HTML source media is missing source information"
            )

        source_root_relative = str(
            source_info.get("root", "")
        ).strip()
        if not source_root_relative:
            raise MediaLibraryError(
                "CRS HTML source media is missing its managed root"
            )

        source_root = self._absolute_relative(
            source_root_relative
        )
        if not source_root.is_dir():
            raise MediaLibraryError(
                "CRS HTML source tree could not be found"
            )

        source_checksum = str(
            source_item.get("package_checksum_sha256", "")
        ).strip().casefold()

        try:
            actual_source_checksum = _tree_sha256(
                source_root
            )
        except OSError as error:
            raise MediaLibraryError(
                f"CRS HTML source tree could not be verified: {error}"
            ) from error

        if (
            not source_checksum
            or actual_source_checksum != source_checksum
        ):
            raise MediaLibraryError(
                "CRS HTML source tree has changed since its Media "
                "record was created"
            )

        bake_source = bake["source"]

        if (
            source_checksum
            != bake_source["package_checksum_sha256"]
        ):
            raise MediaLibraryError(
                "CRS scene Bake snapshot does not match the source tree"
            )

        source_entry_point = (
            str(source_info.get("entry_point", ""))
            .replace("\\", "/")
            .strip("/")
        )
        if source_entry_point != bake_source["entry_point"]:
            raise MediaLibraryError(
                "CRS scene Bake snapshot does not match the source entry point"
            )

        baked_root = Path(baked_root).expanduser().resolve()
        if not baked_root.is_dir():
            raise MediaLibraryError(
                "Baked HTML artifact tree could not be found"
            )

        scene_manifest = _html_scene_manifest(baked_root)
        if scene_manifest is not None:
            raise MediaLibraryError(
                "Baked HTML artifact must not contain a CRS scene manifest"
            )

        entry_relative = PurePosixPath(
            bake_source["entry_point"]
        )
        baked_entry = baked_root.joinpath(
            *entry_relative.parts
        ).resolve()

        try:
            baked_entry.relative_to(baked_root)
        except ValueError as error:
            raise MediaLibraryError(
                "Baked HTML entry point escapes its artifact tree"
            ) from error

        if (
            not baked_entry.is_file()
            or baked_entry.suffix.lower() not in HTML_EXTENSIONS
        ):
            raise MediaLibraryError(
                "Baked HTML artifact entry point could not be found"
            )

        artifact_checksum = _tree_sha256(baked_root)

        linked_baked_id = str(
            source_item.get(
                "crs_scene_baked_media_id",
                "",
            )
        ).strip()

        selected_name = next((e for e in named_entries(source_item)
                              if e['id'] == source_item.get('crs_named_selected_id')), None)
        if isinstance(source_item.get('crs_named_bakes'), list):
            if selected_name is None:
                raise MediaLibraryError('Choose or enter a preset name before baking.')
            linked_baked_id = ''

        existing_baked = None

        if linked_baked_id:
            existing_baked = self.get(linked_baked_id)
            if existing_baked is None:
                raise MediaLibraryError(
                    "CRS scene source references a missing baked Media item"
                )
            if (
                existing_baked.get("kind") != "html"
                or not isinstance(
                    existing_baked.get("crs_scene_bake"),
                    dict,
                )
            ):
                raise MediaLibraryError(
                    "CRS scene source references an invalid baked Media item"
                )
            baked_id = linked_baked_id
            target_dir = self.items_root / baked_id
            expected_root = target_dir.relative_to(
                self.root
            ).as_posix()
            existing_source = existing_baked.get(
                "source",
                {},
            )
            if (
                not isinstance(existing_source, dict)
                or existing_source.get("root")
                != expected_root
            ):
                raise MediaLibraryError(
                    "CRS scene baked Media item has an unexpected managed path"
                )
        else:
            while True:
                baked_id = self._new_id(
                    source_item.get("title", "Scene"), suffix="-baked"
                )
                target_dir = self.items_root / baked_id
                if not target_dir.exists():
                    break

        temporary_dir = self._new_staging_path("bake", baked_id)
        backup_dir = self._new_staging_path("bake-backup", baked_id)

        old_source_record = copy.deepcopy(
            self._items[source_media_id]
        )
        old_baked_record = copy.deepcopy(
            self._items.get(baked_id)
        )

        backup_moved = False
        target_installed = False

        try:
            _copy_html_tree(
                baked_root,
                temporary_dir,
            )

            copied_manifest = _html_scene_manifest(
                temporary_dir
            )
            if copied_manifest is not None:
                raise MediaLibraryError(
                    "Copied baked HTML artifact unexpectedly contains "
                    "a CRS scene manifest"
                )

            copied_checksum = _tree_sha256(
                temporary_dir
            )
            if copied_checksum != artifact_checksum:
                raise MediaLibraryError(
                    "Baked HTML artifact changed while being published"
                )

            security_detection = inspect_html_security_tree(
                temporary_dir,
                bake_source["entry_point"],
            )
            security_review = build_html_security_review(
                copied_checksum,
                security_detection,
            )
            security_review = self._restore_html_security_approvals(
                security_review
            )

            now = _utc_now()
            relative_root = target_dir.relative_to(
                self.root
            ).as_posix()

            baked_item = (
                copy.deepcopy(existing_baked)
                if existing_baked is not None
                else {}
            )
            baked_item.update(
                {
                    "id": baked_id,
                    "title": str(
                        source_item.get(
                            "title",
                            "Untitled",
                        )
                    ),
                    "kind": "html",
                    "source": {
                        "type": "local_html",
                        "root": relative_root,
                        "entry_point": bake_source[
                            "entry_point"
                        ],
                    },
                    "original_filename": baked_entry.name,
                    "file_extension": baked_entry.suffix.lower(),
                    "package_checksum_sha256": copied_checksum,
                    "html_security_review": security_review,
                    "crs_scene_bake": copy.deepcopy(bake),
                    "html_audio_capable": html_scene_manifest_declares_audio(
                        source_item.get("crs_scene_manifest")
                    ),
                    "html_package_version": str(
                        source_item.get("html_package_version", "")
                    ).strip(),
                    "added_at": (
                        str(
                            baked_item.get(
                                "added_at",
                                "",
                            )
                        )
                        or now
                    ),
                    "modified_at": now,
                }
            )

            # A published Bake is ordinary runtime HTML. Editable CRS state
            # belongs only to its source record.
            baked_item.pop(
                "crs_scene_manifest",
                None,
            )
            baked_item.pop(
                "crs_scene_values",
                None,
            )
            baked_item.pop(
                "crs_scene_baked_media_id",
                None,
            )
            baked_item.pop(
                "crs_scene_source_media_id",
                None,
            )
            baked_item.pop(
                "checksum_sha256",
                None,
            )

            if selected_name is not None:
                baked_item.update(crs_named_source_id=source_media_id,
                                  crs_named_bake_id=selected_name['id'],
                                  crs_named_name=selected_name['name'],
                                  title=source_item['title'] + '-' + selected_name['name'])
            from .html_view_state import view_definition
            capability = view_definition(source_item)
            if capability:
                baked_item['html_view_state'] = capability
            else:
                baked_item.pop('html_view_state', None)
            normalized_baked = self._normalize_item(
                baked_item
            )

            updated_source = copy.deepcopy(
                self._items[source_media_id]
            )
            updated_source[
                "crs_scene_baked_media_id"
            ] = baked_id
            if selected_name is not None:
                for entry in updated_source['crs_named_bakes']:
                    if entry['id'] == selected_name['id']:
                        entry['baked_media_id'] = baked_id
                updated_source.setdefault('crs_named_revision_ids', []).append(baked_id)

            if target_dir.exists():
                target_dir.replace(backup_dir)
                backup_moved = True

            try:
                temporary_dir.replace(target_dir)
                target_installed = True
            except Exception:
                if (
                    backup_moved
                    and backup_dir.exists()
                    and not target_dir.exists()
                ):
                    backup_dir.replace(target_dir)
                    backup_moved = False
                raise

            self._items[source_media_id] = (
                self._normalize_item(updated_source)
            )
            self._items[baked_id] = normalized_baked

            try:
                self.save()
            except Exception:
                self._items[source_media_id] = (
                    old_source_record
                )
                if old_baked_record is None:
                    self._items.pop(
                        baked_id,
                        None,
                    )
                else:
                    self._items[baked_id] = (
                        old_baked_record
                    )

                if target_installed:
                    shutil.rmtree(
                        target_dir,
                        ignore_errors=True,
                    )
                    target_installed = False

                if backup_moved and backup_dir.exists():
                    backup_dir.replace(target_dir)
                    backup_moved = False

                raise

            if backup_moved:
                shutil.rmtree(
                    backup_dir,
                    ignore_errors=True,
                )
                backup_moved = False

            return self.get(baked_id) or normalized_baked

        except Exception:
            shutil.rmtree(
                temporary_dir,
                ignore_errors=True,
            )

            if (
                backup_moved
                and backup_dir.exists()
                and not target_dir.exists()
            ):
                backup_dir.replace(target_dir)

            raise

    def register_legacy_video(self, video_url: str, title: str, filename: str = "") -> dict | None:
        value = str(video_url).strip()
        if not value.startswith("/user-assets/"):
            return None
        relative = unquote(value.removeprefix("/user-assets/")).replace("\\", "/").strip("/")
        if not relative:
            return None
        item_id = f"legacy-{hashlib.sha256(relative.encode('utf-8')).hexdigest()[:12]}"
        existing = self.get(item_id)
        if existing:
            return existing
        now = _utc_now()
        item = {
            "id": item_id,
            "title": str(title).strip() or Path(filename or relative).stem,
            "kind": "video",
            "source": {"type": "local_file", "path": relative},
            "original_filename": filename or Path(relative).name,
            "mime_type": mimetypes.guess_type(relative)[0] or "application/octet-stream",
            "added_at": now,
            "modified_at": now,
        }
        target = self._absolute_relative(relative)
        if target.is_file():
            try:
                item["checksum_sha256"] = _sha256(target)
            except OSError:
                pass
        self._items[item_id] = self._normalize_item(item)
        self.save()
        return self.get(item_id)

    def rename(self, item_id: str, title: str) -> dict:
        if item_id not in self._items:
            raise MediaLibraryError("Media item was not found")
        title = str(title).strip()
        if not title:
            raise MediaLibraryError("Enter a media name")
        self._items[item_id]["title"] = title
        self._items[item_id]["modified_at"] = _utc_now()
        self.save()
        return self.get(item_id) or {}

    def update_html_security_review(
        self,
        item_id: str,
        review: dict,
    ) -> dict:
        item = self._items.get(str(item_id))

        if item is None:
            raise MediaLibraryError("Media item was not found")

        if item.get("kind") != "html":
            raise MediaLibraryError(
                "HTML security review applies only to HTML media"
            )

        normalized = normalize_html_security_review(review)

        if normalized is None:
            raise MediaLibraryError(
                "HTML security review is invalid"
            )

        current_checksum = str(
            item.get("package_checksum_sha256", "")
        ).strip().lower()

        if (
            not current_checksum
            or normalized["content_checksum_sha256"]
            != current_checksum
        ):
            raise MediaLibraryError(
                "HTML security review does not match the current HTML content"
            )

        item["html_security_review"] = normalized
        item["modified_at"] = _utc_now()
        self.save()

        self._remember_html_security_approvals(
            normalized
        )

        return self.get(item_id) or copy.deepcopy(item)

    def update_html_view_default(self, item_id: str, remember: bool) -> dict:
        """Store a reusable preference for standalone baked/Guest HTML."""
        from .html_view_state import view_definition

        item = self._items.get(str(item_id))
        if item is None:
            raise MediaLibraryError("Media item was not found")
        if type(remember) is not bool or not view_definition(item):
            raise MediaLibraryError("Remember Last View requires supported HTML media")
        if isinstance(item.get("crs_scene_manifest"), dict) or self.named_owner(item_id):
            raise MediaLibraryError("Set Remember Last View on the editable preset")
        updated = copy.deepcopy(item)
        updated["html_remember_last_view_default"] = remember
        updated["modified_at"] = _utc_now()
        self._items[str(item_id)] = updated
        try:
            self.save()
        except Exception:
            self._items[str(item_id)] = item
            raise
        return self.get(item_id) or copy.deepcopy(updated)

    def update_video_defaults(
        self,
        item_id: str,
        *,
        muted: bool,
        loop: bool,
        output_volume: int,
    ) -> dict:
        item = self._items.get(str(item_id))
        if item is None:
            raise MediaLibraryError("Media item was not found")
        if item.get("kind") != "video":
            raise MediaLibraryError("Audio playback defaults apply only to Video media")
        defaults = _normalize_video_defaults(
            {
                "muted": muted,
                "loop": loop,

                "output_volume": output_volume,

            }
        )
        item["playback_defaults"] = defaults
        item["modified_at"] = _utc_now()
        self.save()
        return self.get(item_id) or copy.deepcopy(item)

    def _html_scene_control_assets_are_valid(
        self,
        item_id: str,
        control: dict,
        value: object,
    ) -> bool:
        control_type = str(
            control.get(
                "type",
                "",
            )
        ).strip()

        if control_type == "image":
            if value == "":
                return True

            if not isinstance(
                value,
                str,
            ):
                return False

            try:
                self.resolve_html_scene_image_asset(
                    item_id,
                    value,
                )
            except MediaLibraryError:
                return False

            return True

        if control_type == "audio":
            if value == "":
                return True

            if not isinstance(value, str):
                return False

            try:
                self.resolve_html_scene_audio_asset(
                    item_id,
                    value,
                )
            except MediaLibraryError:
                return False

            return True

        if control_type != "repeatable":
            return True

        child_controls = control.get(
            "controls",
            [],
        )

        if (
            not isinstance(value, list)
            or not isinstance(
                child_controls,
                list,
            )
        ):
            return False

        children_by_id = {
            str(
                child.get(
                    "id",
                    "",
                )
            ): child
            for child in child_controls
            if (
                isinstance(
                    child,
                    dict,
                )
                and child.get(
                    "id"
                )
            )
        }

        for row in value:
            if not isinstance(
                row,
                dict,
            ):
                return False

            for child_id, child_value in row.items():
                child = children_by_id.get(
                    str(child_id)
                )

                if (
                    child is None
                    or not self._html_scene_control_assets_are_valid(
                        item_id,
                        child,
                        child_value,
                    )
                ):
                    return False

        return True

    def update_html_scene_values(
        self,
        item_id: str,
        values: dict,
    ) -> dict:
        item = self._items.get(str(item_id))
        if item is None:
            raise MediaLibraryError("Media item was not found")

        if item.get("kind") != "html":
            raise MediaLibraryError(
                "CRS scene controls are only available for HTML media"
            )

        manifest = item.get("crs_scene_manifest")
        if not isinstance(manifest, dict):
            raise MediaLibraryError(
                "HTML media does not declare CRS scene controls"
            )

        scalar_controls = _html_scene_scalar_controls(
            manifest.get("controls", [])
        )
        if not scalar_controls:
            raise MediaLibraryError(
                "HTML media does not declare CRS scene controls"
            )

        if not isinstance(values, dict):
            raise MediaLibraryError(
                "Scene control values must be an object"
            )

        controls_by_id = {
            str(control.get("id", "")): control
            for control in scalar_controls
            if control.get("id")
        }

        unknown_ids = {
            str(key)
            for key in values
            if str(key) not in controls_by_id
        }
        if unknown_ids:
            names = ", ".join(sorted(unknown_ids))
            raise MediaLibraryError(
                f"Unknown scene control values: {names}"
            )

        for control_id, raw_value in values.items():
            control = controls_by_id[str(control_id)]
            if (
                not _html_scene_value_is_valid(
                    control,
                    raw_value,
                )
                or not self._html_scene_control_assets_are_valid(
                    str(item_id),
                    control,
                    raw_value,
                )
            ):
                raise MediaLibraryError(
                    f"Invalid scene control value: {control_id}"
                )

        try:
            resolved = resolve_html_scene_control_values(
                manifest,
                values,
            )
        except HtmlSceneValueError as error:
            raise MediaLibraryError(str(error)) from error

        normalized: dict[str, object] = {}
        for control_id, control in controls_by_id.items():
            if control_id not in resolved:
                raise MediaLibraryError(
                    f"Scene control {control_id} could not be resolved"
                )

            resolved_value = resolved[control_id]
            if not _html_scene_value_is_valid(
                control,
                resolved_value,
            ):
                raise MediaLibraryError(
                    f"Scene control {control_id} resolved to an invalid value"
                )

            normalized[control_id] = copy.deepcopy(
                resolved_value
            )

        item["crs_scene_values"] = normalized
        for entry in item.get('crs_named_bakes', []):
            if entry['id'] == item.get('crs_named_selected_id'):
                entry['values'] = copy.deepcopy(normalized)
        item["modified_at"] = _utc_now()
        self.save()
        return self.get(item_id) or copy.deepcopy(item)

    def remove(self, item_id: str, delete_files: bool = False) -> bool:
        item = self._items.pop(str(item_id), None)
        if item is None:
            return False
        self.save()
        if delete_files:
            source = item.get("source", {})
            relative = source.get("root") if item.get("kind") == "html" else source.get("path")
            if relative:
                target = self._absolute_relative(str(relative))
                if target.is_file():
                    target.unlink(missing_ok=True)
                    parent = target.parent
                else:
                    parent = target
                try:
                    parent.relative_to(self.items_root)
                except ValueError:
                    return True
                if parent.is_dir():
                    shutil.rmtree(parent, ignore_errors=True)
        return True

    def relink(self, item_id: str, source: Path) -> dict:
        item = self.get(item_id)
        if not item:
            raise MediaLibraryError("Media item was not found")
        source = Path(source).expanduser().resolve()
        target_dir = self.items_root / item_id
        temporary_dir = self._new_staging_path("relink", item_id)
        try:
            if item["kind"] == "html":
                if not source.is_file() or source.suffix.lower() not in HTML_EXTENSIONS:
                    raise MediaLibraryError("Choose an HTML or HTM entry file")
                _copy_html_tree(source.parent, temporary_dir)
                scene_manifest = _html_scene_manifest(temporary_dir)
                replacement_source = {
                    "type": "local_html",
                    "root": target_dir.relative_to(self.root).as_posix(),
                    "entry_point": source.name,
                }
                checksum = _tree_sha256(temporary_dir)
                detected = inspect_html_security_tree(
                    temporary_dir,
                    source.name,
                )
                fresh_security_review = build_html_security_review(
                    checksum,
                    detected,
                )
                fresh_security_review = (
                    self._restore_html_security_approvals(
                        fresh_security_review
                    )
                )
            else:
                allowed = VIDEO_EXTENSIONS if item["kind"] == "video" else IMAGE_EXTENSIONS
                if not source.is_file() or source.suffix.lower() not in allowed:
                    raise MediaLibraryError(f"Choose a supported {item['kind']} file")
                temporary_dir.mkdir(parents=True, exist_ok=False)
                target_name = _managed_slug(source.stem, item["kind"]) + source.suffix.lower()
                temporary_target = temporary_dir / target_name
                shutil.copy2(source, temporary_target)
                replacement_source = {
                    "type": "local_file",
                    "path": (target_dir / target_name).relative_to(self.root).as_posix(),
                }
                checksum = _sha256(temporary_target)

            shutil.rmtree(target_dir, ignore_errors=True)
            temporary_dir.replace(target_dir)
            item["source"] = replacement_source
            item["original_filename"] = source.name
            item["file_extension"] = source.suffix.lower()
            if item["kind"] != "html":
                item["mime_type"] = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
                item["checksum_sha256"] = checksum
            else:
                existing_review = normalize_html_security_review(
                    item.get("html_security_review")
                )
                review_is_current = bool(
                    existing_review
                    and existing_review[
                        "content_checksum_sha256"
                    ]
                    == checksum
                )

                item.pop("checksum_sha256", None)
                item["package_checksum_sha256"] = checksum
                item = _with_html_scene_manifest(
                    item,
                    scene_manifest,
                )

                # Preserve local approvals only when they were granted for
                # these exact bytes. Changed or previously unreviewed HTML gets
                # a fresh preflight review with approvals reset.
                if not review_is_current:
                    item["html_security_review"] = (
                        fresh_security_review
                    )
            item["modified_at"] = _utc_now()
            self._items[item_id] = self._normalize_item(item)
            self.save()
            return self.get(item_id) or item
        except Exception:
            shutil.rmtree(temporary_dir, ignore_errors=True)
            raise
