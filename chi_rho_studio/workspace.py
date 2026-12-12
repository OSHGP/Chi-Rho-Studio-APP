from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .media_thumbnails import media_thumbnail_cache_root

WORKSPACE_FORMAT = "chi-rho-workspace"
WORKSPACE_VERSION = 1
WORKSPACE_MARKER = "workspace.json"
LOCATION_FORMAT = "chi-rho-workspace-location"
LOCATION_VERSION = 1
LOCATION_FILE = "workspace-location.json"
PENDING_CLEANUP_FILE = ".workspace-cleanup.json"


class WorkspaceError(RuntimeError):
    pass


class WorkspaceUnavailableError(WorkspaceError):
    pass


@dataclass(frozen=True)
class WorkspacePaths:
    root: Path
    marker: Path
    session: Path
    html_security_approvals: Path
    bibles_dir: Path
    bibles_db: Path
    catalog: Path
    hymns_dir: Path
    hymns_db: Path
    service_plans: Path
    thumbnails: Path
    component_packages: Path
    installed_components: Path
    backgrounds: Path
    cards: Path
    layouts: Path
    themes: Path
    media: Path
    imports: Path


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    temporary.replace(path)


def _workspace_paths(root: Path) -> WorkspacePaths:
    root = Path(root).expanduser().resolve()
    component_packages = root / "component_packages"
    installed_components = component_packages / "installed"
    return WorkspacePaths(
        root=root,
        marker=root / WORKSPACE_MARKER,
        session=root / "session.json",
        html_security_approvals=root / "html_security_approvals.json",
        bibles_dir=root / "bibles",
        bibles_db=root / "bibles" / "bibles.sqlite",
        catalog=root / "bibles" / "ebible_catalog.json",
        hymns_dir=root / "hymns",
        hymns_db=root / "hymns" / "hymns.sqlite",
        service_plans=root / "service_plans",
        thumbnails=root / "thumbnails",
        component_packages=component_packages,
        installed_components=installed_components,
        backgrounds=installed_components / "backgrounds",
        cards=installed_components / "cards",
        layouts=installed_components / "layouts",
        themes=root / "themes",
        media=root / "media",
        imports=root / "imports",
    )


class WorkspaceManager:
    """Manage a portable-first Chi Rho Studio workspace.

    The default workspace is ``workspace`` beside the application. Its location,
    or a user-chosen location, is recorded in ``workspace-location.json``.
    No operating-system data folders or legacy paths are searched automatically.
    """

    def __init__(self, application_root: Path, selected_path: str | Path | None = None):
        self.application_root = Path(application_root).expanduser().resolve()
        self.default_root = (self.application_root / "workspace").resolve()
        self.location_path = self.application_root / LOCATION_FILE
        self.pending_cleanup_path = self.application_root / PENDING_CLEANUP_FILE
        self.selected_path = Path(selected_path).expanduser() if selected_path else None
        self.root = self._resolve_root()
        self.paths = _workspace_paths(self.root)
        self._workspace_id: str | None = None

    def _resolve_root(self) -> Path:
        if self.selected_path is not None:
            return self.selected_path.resolve()
        try:
            payload = json.loads(self.location_path.read_text(encoding="utf-8"))
            if payload.get("format") != LOCATION_FORMAT:
                raise ValueError("Unsupported workspace-location file")
            value = str(payload.get("path", "")).strip()
            if not value:
                raise ValueError("Missing workspace path")
            path = Path(value).expanduser()
            if bool(payload.get("relative_to_application", False)):
                path = self.application_root / path
            return path.resolve()
        except (OSError, ValueError, json.JSONDecodeError, AttributeError):
            return self.default_root

    @staticmethod
    def is_workspace(path: Path) -> bool:
        marker = Path(path) / WORKSPACE_MARKER
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
            return (
                payload.get("format") == WORKSPACE_FORMAT
                and int(payload.get("version", 0)) == WORKSPACE_VERSION
            )
        except (OSError, ValueError, TypeError, AttributeError, OverflowError):
            return False

    @staticmethod
    def is_empty_directory(path: Path) -> bool:
        path = Path(path)
        return path.is_dir() and not any(path.iterdir())

    def open(self) -> WorkspacePaths:
        try:
            if not self.root.exists():
                if self.root == self.default_root and not self.location_path.exists():
                    self._initialize_current_root()
                else:
                    raise WorkspaceUnavailableError(
                        f"The selected workspace is unavailable:\n\n{self.root}"
                    )
            elif not self.root.is_dir():
                raise WorkspaceUnavailableError(
                    f"The selected workspace is not a folder:\n\n{self.root}"
                )
            elif not self.is_workspace(self.root):
                if (self.root == self.default_root and not self.location_path.exists()
                        and self.is_empty_directory(self.root)):
                    self._initialize_current_root()
                else:
                    raise WorkspaceUnavailableError(
                        "The selected folder is not a Chi Rho Studio workspace:\n\n"
                        f"{self.root}"
                    )
            else:
                self._ensure_directories()

            self._assert_writable()
            self._ensure_workspace_id()
            if self.selected_path is not None or not self.location_path.exists():
                self._write_location(self.root)
            self._cleanup_pending_move()
            return self.paths
        except WorkspaceUnavailableError:
            raise
        except OSError as error:
            raise WorkspaceUnavailableError(
                "Chi Rho Studio cannot create or write to the workspace:\n\n"
                f"{self.root}\n\n{error}"
            ) from error

    def _initialize_current_root(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.paths = _workspace_paths(self.root)
        self._ensure_directories()
        if not self.paths.marker.exists():
            _atomic_json(
                self.paths.marker,
                {
                    "format": WORKSPACE_FORMAT,
                    "version": WORKSPACE_VERSION,
                    "workspace_id": str(uuid.uuid4()),
                    "name": self.root.name or "Chi Rho Studio Workspace",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "created_by": "Chi Rho Studio",
                },
            )

    def _ensure_directories(self) -> None:
        self.paths = _workspace_paths(self.root)
        for path in (
            self.paths.bibles_dir,
            self.paths.hymns_dir,
            self.paths.service_plans,
            self.paths.thumbnails,
            self.paths.backgrounds,
            self.paths.cards,
            self.paths.layouts,
            self.paths.themes,
            self.paths.media,
            self.paths.imports,
        ):
            path.mkdir(parents=True, exist_ok=True)
        self._migrate_legacy_component_packages()

    def _migrate_legacy_component_packages(self) -> None:
        """Move pre-0.14.14 installed packages without overwriting anything."""
        legacy_root = self.root / "templates"
        for folder_name, destination in (
            ("backgrounds", self.paths.backgrounds),
            ("cards", self.paths.cards),
            ("layouts", self.paths.layouts),
        ):
            source = legacy_root / folder_name
            if not source.is_dir():
                continue
            destination.mkdir(parents=True, exist_ok=True)
            for entry in source.iterdir():
                target = destination / entry.name
                if target.exists():
                    continue
                shutil.move(str(entry), str(target))
            try:
                source.rmdir()
            except OSError:
                pass
        try:
            legacy_root.rmdir()
        except OSError:
            pass

    def _ensure_workspace_id(self) -> str:
        """Return the stable identity of this church workspace."""
        try:
            payload = json.loads(
                self.paths.marker.read_text(encoding="utf-8")
            )
        except (OSError, ValueError, json.JSONDecodeError) as error:
            raise WorkspaceUnavailableError(
                "The workspace marker could not be read."
            ) from error

        raw = str(payload.get("workspace_id", "")).strip()

        try:
            value = str(uuid.UUID(raw))
        except (ValueError, AttributeError):
            # Pre-release workspace created before workspace identity existed.
            value = str(uuid.uuid4())
            payload["workspace_id"] = value
            _atomic_json(self.paths.marker, payload)

        self._workspace_id = value
        return value

    @property
    def workspace_id(self) -> str:
        if self._workspace_id is None:
            return self._ensure_workspace_id()
        return self._workspace_id

    def _assert_writable(self) -> None:
        test_path = self.root / f".write-test-{uuid.uuid4().hex}"
        try:
            test_path.write_text("ok", encoding="utf-8")
            test_path.unlink()
        except OSError as error:
            try:
                test_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise WorkspaceUnavailableError(
                "The workspace is not writable:\n\n"
                f"{self.root}\n\nChoose another location in Workspace and Storage."
            ) from error

    def create_empty(self, target: Path, name: str | None = None) -> Path:
        target = Path(target).expanduser().resolve()
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise WorkspaceError("Choose an empty folder when creating a new workspace.")
        target.mkdir(parents=True, exist_ok=True)
        _atomic_json(
            target / WORKSPACE_MARKER,
            {
                "format": WORKSPACE_FORMAT,
                "version": WORKSPACE_VERSION,
                "workspace_id": str(uuid.uuid4()),
                "name": name or target.name or "Chi Rho Studio Workspace",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": "Chi Rho Studio",
            },
        )
        manager = object.__new__(WorkspaceManager)
        manager.root = target
        manager.paths = _workspace_paths(target)
        WorkspaceManager._ensure_directories(manager)
        return target

    def validate_existing(self, target: Path) -> Path:
        target = Path(target).expanduser().resolve()
        if not self.is_workspace(target):
            raise WorkspaceError(
                "The selected folder does not contain a valid workspace.json file."
            )
        return target

    def checkpoint(self) -> None:
        for database in self.root.rglob("*.sqlite"):
            try:
                with closing(sqlite3.connect(database, timeout=5)) as connection, connection:
                    connection.execute("PRAGMA wal_checkpoint(FULL)")
            except sqlite3.Error:
                continue

    @staticmethod
    def _sqlite_backup(source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        with (
            closing(sqlite3.connect(source)) as source_db,
            source_db,
            closing(sqlite3.connect(target)) as target_db,
            target_db,
        ):
            source_db.backup(target_db)

    def copy_to(self, target: Path) -> Path:
        source = self.root.resolve()
        target = Path(target).expanduser().resolve()
        if target == source or source in target.parents or target in source.parents:
            raise WorkspaceError("The destination must be outside the current workspace.")
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise WorkspaceError("Choose an empty folder for Copy or Move.")
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.parent / f".{target.name}.copying-{uuid.uuid4().hex}"
        if staging.exists():
            shutil.rmtree(staging)

        transient_paths = {
            Path(".cef_runtime"),
            Path("media") / ".guest-session",
            media_thumbnail_cache_root(Path("thumbnails")) / "guest",
        }

        def ignore(directory: str, names: list[str]) -> set[str]:
            relative = Path(directory).relative_to(source)
            return {
                name
                for name in names
                if relative / name in transient_paths
                or name.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm"))
            }

        try:
            shutil.copytree(source, staging, ignore=ignore)
            for directory, directories, files in os.walk(source):
                relative = Path(directory).relative_to(source)
                directories[:] = [
                    name for name in directories if relative / name not in transient_paths
                ]
                for name in (*directories, *files):
                    database = relative / name
                    if database.match("*.sqlite"):
                        self._sqlite_backup(source / database, staging / database)
            if not self.is_workspace(staging):
                raise WorkspaceError("The copied workspace is missing a valid workspace.json.")
            if target.exists():
                target.rmdir()
            staging.replace(target)
        except Exception:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            raise
        return target

    def activate(self, target: Path, move_source: Path | None = None) -> None:
        target = self.validate_existing(target)
        self._write_location(target)
        if move_source is not None:
            source = Path(move_source).resolve()
            if source != target:
                _atomic_json(
                    self.pending_cleanup_path,
                    {"path": str(source), "activated": str(target)},
                )

    def _write_location(self, target: Path) -> None:
        target = Path(target).expanduser().resolve()
        relative = False
        stored_path = str(target)
        try:
            stored_path = str(target.relative_to(self.application_root))
            relative = True
        except ValueError:
            pass
        _atomic_json(
            self.location_path,
            {
                "format": LOCATION_FORMAT,
                "version": LOCATION_VERSION,
                "path": stored_path,
                "relative_to_application": relative,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    def _cleanup_pending_move(self) -> None:
        try:
            payload = json.loads(self.pending_cleanup_path.read_text(encoding="utf-8"))
            source = Path(str(payload.get("path", ""))).expanduser().resolve()
            activated = Path(str(payload.get("activated", ""))).expanduser().resolve()
        except (OSError, ValueError, json.JSONDecodeError, AttributeError):
            return
        try:
            if activated == self.root.resolve() and source != self.root.resolve() and source.is_dir():
                shutil.rmtree(source)
            self.pending_cleanup_path.unlink(missing_ok=True)
        except OSError:
            return
