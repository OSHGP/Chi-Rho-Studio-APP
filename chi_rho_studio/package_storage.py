"""Failure-safe directory replacement for validated local package installs.

Keep staging/backup beside the destination so renames stay on one filesystem.
This rolls back handled failures; it is not a power-loss recovery journal or
an inter-process installation lock.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import shutil
import tempfile


@contextmanager
def staged_package_directory(target: Path, *, replace: bool = False, on_commit=None):
    """Yield an empty staging directory; commit it only after the body succeeds."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError("Installed package target must be a regular directory.")
    if target.exists() and not replace:
        raise FileExistsError("The package is already installed.")
    transaction = Path(tempfile.mkdtemp(prefix=f".{target.name}.install-", dir=target.parent))
    retain_backup = False
    try:
        staging = transaction / "new"
        backup = transaction / "previous"
        staging.mkdir()
        yield staging
        # Recheck after building, before changing existing content.
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ValueError("Installed package target changed during preparation.")
        if target.exists() and not replace:
            raise FileExistsError("The package was installed during preparation.")
        had_previous = target.exists()
        if had_previous:
            target.replace(backup)
        installed = False
        try:
            staging.replace(target)
            installed = True
            if on_commit is not None:
                on_commit()
        except BaseException:
            try:
                if installed:
                    shutil.rmtree(target)
                if had_previous:
                    backup.replace(target)
            except BaseException as recovery_error:
                retain_backup = had_previous
                raise OSError(f"Package restore failed; previous package retained at {backup}") from recovery_error
            raise
    finally:
        if not retain_backup:
            shutil.rmtree(transaction, ignore_errors=True)
