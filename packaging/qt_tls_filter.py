"""Exclude the unused Qt OpenSSL backend from reviewed Windows layouts."""
from __future__ import annotations

import hashlib
import importlib
from importlib.metadata import distribution
from pathlib import Path
import sys

from windows_binary_provenance import (
    MYSQL_DLLS, QT_OPENSSL_BACKEND, RETAINED_TLS, is_tls_binary, read_binary_toc,
)


QT_OPENSSL_SHA256 = "94b3492bc4087da2818e2749a5a03f7d810611b2e3648bd8d580ad087363046f"
MYSQL_SOURCE = "c:\\program files\\mysql\\mysql server 8.4\\bin"
MYSQL_HASHES = {
    "libcrypto-3-x64.dll": "d51f2b081e5ac0f94c2bf15650a6b55cf48da1de8c313c9f90003d9ed08ccc9e",
    "libssl-3-x64.dll": "a2cb46897a5365a740c8f898bf1b9119ba23f01807ad0ba1efb69a9997b43ba0",
}
EXCLUDED_NAMES = {Path(name).name for name in (QT_OPENSSL_BACKEND, *MYSQL_DLLS)}
PE_SUFFIXES = {".dll", ".exe", ".pyd"}
FORBIDDEN_SOURCE = (b"qssl", b"qnetworkaccessmanager", b"qnetworkrequest", b"wss://")
REVIEWED_SCHANNEL_SOURCE = "chi_rho_studio/download.py"
REVIEWED_SCHANNEL_SHA256 = "bab32204d0806065a035455e77abe8f765361c5c8cc47c1750f9de47e90fbd35"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_source(source_root: Path) -> None:
    obs = source_root / "chi_rho_studio" / "obs_control.py"
    source = obs.read_bytes()
    if b'QUrl(f"ws://{self.host}:{self.port}")' not in source:
        raise RuntimeError("OBS Qt WebSocket URL changed; review TLS requirements")
    for path in (source_root / "chi_rho_studio").rglob("*.py"):
        data = path.read_bytes()
        if path.relative_to(source_root).as_posix() == REVIEWED_SCHANNEL_SOURCE:
            # The Git export uses LF. Allow the same source from a CRLF checkout.
            if hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() != REVIEWED_SCHANNEL_SHA256:
                raise RuntimeError("Reviewed Schannel transport source changed; review TLS requirements")
        elif any(marker in data.lower() for marker in FORBIDDEN_SOURCE):
            raise RuntimeError(f"CRS now references Qt TLS or secure WebSockets: {path}")


def _check_inventory(analysis_toc: Path, package: Path) -> dict:
    found = {path.relative_to(package).as_posix(): path for path in package.rglob("*")
             if is_tls_binary(path.relative_to(package).as_posix())}
    expected = {*RETAINED_TLS, QT_OPENSSL_BACKEND}
    with_mysql = expected | set(MYSQL_DLLS)
    if set(found) not in (expected, with_mysql):
        raise RuntimeError("Unexpected TLS bundle inventory: " + repr(sorted(found)))
    origins = {}
    for destination, source, kind in read_binary_toc(analysis_toc):
        relative = "_internal/" + destination
        if not is_tls_binary(relative):
            continue
        if relative in origins or relative not in found or kind != "BINARY":
            raise RuntimeError("Unexpected TLS binary TOC entry: " + relative)
        origins[relative] = source
    if set(origins) != set(found):
        raise RuntimeError("TLS binary TOC does not match the collected inventory")

    pyside_root = _pyside_root()
    hashes = {}
    for relative, original in origins.items():
        collected = found[relative]
        if not original.is_file() or not collected.is_file() or collected.is_symlink():
            raise RuntimeError("TLS binary source or copy missing: " + relative)
        name = collected.name
        if relative in MYSQL_DLLS:
            if str(original.parent).casefold() != MYSQL_SOURCE or original.name.casefold() != name:
                raise RuntimeError("TLS DLL origin is not the reviewed MySQL runner path: " + name)
        elif relative.startswith("_internal/PySide6/"):
            wheel_file = pyside_root / relative.removeprefix("_internal/PySide6/")
            if original.resolve() != wheel_file or wheel_file.resolve() != wheel_file:
                raise RuntimeError("TLS plugin origin does not match the PySide6 wheel: " + name)
        elif original.resolve() != Path(sys.base_prefix).resolve() / "DLLs" / name:
            raise RuntimeError("OpenSSL DLL origin does not match the Python installation: " + name)

        sha = _sha256(original)
        pinned = QT_OPENSSL_SHA256 if relative == QT_OPENSSL_BACKEND else MYSQL_HASHES.get(name)
        if sha != _sha256(collected) or (pinned is not None and sha != pinned):
            raise RuntimeError("TLS binary bytes changed: " + relative)
        hashes[relative] = sha
    return hashes


def _pyside_root() -> Path:
    essentials = distribution("PySide6-Essentials")
    if essentials.version != "6.12.0":
        raise RuntimeError("TLS filter requires PySide6-Essentials 6.12.0")
    return essentials.locate_file("PySide6").resolve()


def _imports_excluded(path: Path, pefile_module: object) -> bool:
    pe = pefile_module.PE(str(path), fast_load=True)
    try:
        entry = pefile_module.DIRECTORY_ENTRY
        pe.parse_data_directories(directories=[
            entry["IMAGE_DIRECTORY_ENTRY_IMPORT"], entry["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        imports = (*getattr(pe, "DIRECTORY_ENTRY_IMPORT", ()),
                   *getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", ()))
        return any(item.dll.decode("ascii", errors="replace").casefold() in EXCLUDED_NAMES
                   for item in imports)
    finally:
        pe.close()


def exclude_unused_qt_openssl(package: Path, source_root: Path, analysis_toc: Path,
                              *, pefile_module: object | None = None) -> dict:
    _check_source(source_root)
    hashes = _check_inventory(analysis_toc, package)
    removed = [relative for relative in (QT_OPENSSL_BACKEND, *MYSQL_DLLS)
               if relative in hashes]
    pefile_module = pefile_module or importlib.import_module("pefile")
    needles = [(name.encode("ascii"), name.encode("utf-16-le")) for name in EXCLUDED_NAMES]
    for path in package.rglob("*"):
        if not path.is_file() or path.suffix.casefold() not in PE_SUFFIXES:
            continue
        if path.relative_to(package).as_posix() in removed:
            continue
        try:
            if _imports_excluded(path, pefile_module):
                raise RuntimeError(f"Native binary imports excluded Qt OpenSSL DLL: {path}")
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Cannot inspect native imports: {path}") from exc
        data = path.read_bytes().lower()
        if any(ascii_name in data or wide_name in data for ascii_name, wide_name in needles):
            raise RuntimeError(f"Native binary references excluded Qt OpenSSL component: {path}")
    for relative in removed:
        (package / relative).unlink()
    return {
        "files": removed,
        "qt_openssl_backend": {
            "source_kind": "PySide6 6.12.0 wheel",
            "sha256": hashes[QT_OPENSSL_BACKEND],
        },
        "omitted_mysql_dlls": {
            Path(relative).name: {"source_kind": "MySQL Server 8.4 bin", "sha256": hashes[relative]}
            for relative in MYSQL_DLLS if relative in hashes
        },
        "never_collected": [relative for relative in MYSQL_DLLS if relative not in hashes],
        "retained": list(RETAINED_TLS),
    }
