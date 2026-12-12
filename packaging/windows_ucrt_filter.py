"""Exclude app-local UCRT copies not used on supported Windows 10/11.

Microsoft documents that the system UCRT is always used on Windows 10/11,
even when app-local UCRT DLLs are packaged. The fixed inventory guards against
removing an unexpected build input after the builder changes. The local builder
may collect none of these files; this is recorded separately from removal.
"""
from __future__ import annotations

from pathlib import Path


UCRT_DLLS = (
    'api-ms-win-core-console-l1-1-0.dll',
    'api-ms-win-core-datetime-l1-1-0.dll',
    'api-ms-win-core-debug-l1-1-0.dll',
    'api-ms-win-core-errorhandling-l1-1-0.dll',
    'api-ms-win-core-fibers-l1-1-0.dll',
    'api-ms-win-core-fibers-l1-1-1.dll',
    'api-ms-win-core-file-l1-1-0.dll',
    'api-ms-win-core-file-l1-2-0.dll',
    'api-ms-win-core-file-l2-1-0.dll',
    'api-ms-win-core-handle-l1-1-0.dll',
    'api-ms-win-core-heap-l1-1-0.dll',
    'api-ms-win-core-interlocked-l1-1-0.dll',
    'api-ms-win-core-kernel32-legacy-l1-1-1.dll',
    'api-ms-win-core-libraryloader-l1-1-0.dll',
    'api-ms-win-core-localization-l1-2-0.dll',
    'api-ms-win-core-memory-l1-1-0.dll',
    'api-ms-win-core-namedpipe-l1-1-0.dll',
    'api-ms-win-core-processenvironment-l1-1-0.dll',
    'api-ms-win-core-processthreads-l1-1-0.dll',
    'api-ms-win-core-processthreads-l1-1-1.dll',
    'api-ms-win-core-profile-l1-1-0.dll',
    'api-ms-win-core-rtlsupport-l1-1-0.dll',
    'api-ms-win-core-string-l1-1-0.dll',
    'api-ms-win-core-synch-l1-1-0.dll',
    'api-ms-win-core-synch-l1-2-0.dll',
    'api-ms-win-core-sysinfo-l1-1-0.dll',
    'api-ms-win-core-sysinfo-l1-2-0.dll',
    'api-ms-win-core-timezone-l1-1-0.dll',
    'api-ms-win-core-util-l1-1-0.dll',
    'api-ms-win-crt-conio-l1-1-0.dll',
    'api-ms-win-crt-convert-l1-1-0.dll',
    'api-ms-win-crt-environment-l1-1-0.dll',
    'api-ms-win-crt-filesystem-l1-1-0.dll',
    'api-ms-win-crt-heap-l1-1-0.dll',
    'api-ms-win-crt-locale-l1-1-0.dll',
    'api-ms-win-crt-math-l1-1-0.dll',
    'api-ms-win-crt-process-l1-1-0.dll',
    'api-ms-win-crt-runtime-l1-1-0.dll',
    'api-ms-win-crt-stdio-l1-1-0.dll',
    'api-ms-win-crt-string-l1-1-0.dll',
    'api-ms-win-crt-time-l1-1-0.dll',
    'api-ms-win-crt-utility-l1-1-0.dll',
    'ucrtbase.dll',
 )


def is_ucrt_candidate(name: str) -> bool:
    name = name.casefold()
    return name in {"ucrtbase.dll", "ucrtbased.dll"} or (
        name.startswith("api-ms-win-") and name.endswith(".dll")
    )


def scan_ucrt_inventory(package: Path) -> list[str]:
    """Find candidate DLLs without descending into junctions or symlinked directories."""
    internal = package / "_internal"
    for directory in (package, internal):
        if directory.is_junction():
            raise ValueError("App-local UCRT inventory changed; directory junction")
        if directory.is_symlink():
            raise ValueError("App-local UCRT inventory changed; symlinked directory")
    if not internal.is_dir():
        raise ValueError("Portable _internal folder missing")

    names = []
    pending = [package]
    while pending:
        for path in pending.pop().iterdir():
            if path.is_junction():
                raise ValueError("App-local UCRT inventory changed; directory junction")
            candidate = is_ucrt_candidate(path.name)
            if path.is_symlink():
                if candidate or path.is_dir():
                    raise ValueError("App-local UCRT inventory changed; symbolic link")
            elif candidate:
                if not path.is_file():
                    raise ValueError("App-local UCRT inventory changed; expected a regular DLL file")
                names.append(path.relative_to(package).as_posix())
            elif path.is_dir():
                pending.append(path)
    return names


def exclude_unused_ucrt(package: Path) -> dict[str, list[str]]:
    found = scan_ucrt_inventory(package)
    expected = {f"_internal/{name}" for name in UCRT_DLLS}
    # Compare names as strings: Windows Path equality folds case.
    if found and (len(found) != len(expected) or set(found) != expected):
        raise ValueError("App-local UCRT inventory changed; review before excluding")
    if found:
        for name in UCRT_DLLS:
            (package / "_internal" / name).unlink()
    return {"removed": list(UCRT_DLLS) if found else [],
            "never_collected": [] if found else list(UCRT_DLLS)}
