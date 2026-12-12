"""Record native-file origins without exposing absolute build paths."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
from windows_ucrt_filter import UCRT_DLLS, is_ucrt_candidate, scan_ucrt_inventory


OPENSSL_DLLS = ("libcrypto-3.dll", "libssl-3.dll")
QT_TLS_DIR = "_internal/PySide6/plugins/tls"
QT_OPENSSL_BACKEND = f"{QT_TLS_DIR}/qopensslbackend.dll"
MYSQL_DLLS = ("_internal/libcrypto-3-x64.dll", "_internal/libssl-3-x64.dll")
QT_TLS_PLUGINS = (f"{QT_TLS_DIR}/qschannelbackend.dll", f"{QT_TLS_DIR}/qcertonlybackend.dll")
RETAINED_TLS = (*QT_TLS_PLUGINS, *(f"_internal/{name}" for name in OPENSSL_DLLS))
TLS_PLUGIN_NAMES = {PurePosixPath(path).name for path in (*QT_TLS_PLUGINS, QT_OPENSSL_BACKEND)}
# PyInstaller 6.22.3 Analysis._GUTS, as pinned by the Windows workflow.
BINARIES_INDEX = 15
GUTS_LENGTH = 20
# A colon can introduce a path label. Exempt the double slash in an HTTPS scheme.
LOCAL_PATH = re.compile(
    r"""(?:^|[\s=:('"\[])(?:[a-z]:[\\/]|\\[\\/]|file:/|/(?!/)|(?<!\bhttps:)//)""",
    re.I,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_tls_binary(relative: str) -> bool:
    path = PurePosixPath(relative.casefold())
    return path.suffix == ".dll" and (
        path.name in TLS_PLUGIN_NAMES
        or path.name.startswith(("libcrypto", "libssl"))
        or path.is_relative_to(QT_TLS_DIR.casefold())
    )


def read_binary_toc(analysis_toc: Path) -> list[tuple[str, Path, str]]:
    guts = ast.literal_eval(analysis_toc.read_text(encoding="utf-8"))
    if not isinstance(guts, tuple) or len(guts) != GUTS_LENGTH:
        raise ValueError("PyInstaller Analysis TOC format changed")
    binaries = guts[BINARIES_INDEX]
    if not isinstance(binaries, list):
        raise ValueError("PyInstaller binary TOC format changed")
    rows = []
    for row in binaries:
        if not isinstance(row, (tuple, list)) or len(row) != 3 or not all(
            isinstance(value, str) for value in row
        ):
            raise ValueError("Invalid PyInstaller binary entry")
        destination, source, kind = row
        relative = PureWindowsPath(destination)
        if relative.anchor or not relative.parts or ".." in relative.parts or ":" in destination:
            raise ValueError("Expected a package-relative PyInstaller destination")
        original = Path(source)
        if kind in {"BINARY", "EXTENSION"} and not original.is_absolute():
            raise ValueError("Expected an absolute PyInstaller binary source")
        rows.append((relative.as_posix(), original, kind))
    return rows


def _source_kind(path: Path) -> str:
    path = path.resolve()
    for root in path.parents:
        if root.parent.name.casefold() == "site-packages":
            if root.name.casefold() in {"pyside6", "shiboken6"}:
                return root.name.casefold() + " wheel"
            return "Python site-packages"
    if path.is_relative_to(Path(sys.base_prefix).resolve()) and "site-packages" not in path.parts:
        return "Python base installation"
    return "Other build input"


def verify_public_metadata(value: object) -> None:
    if isinstance(value, str) and LOCAL_PATH.search(value):
        raise ValueError("Absolute build path in public Windows metadata")
    if isinstance(value, dict):
        for key, item in value.items():
            verify_public_metadata(key)
            verify_public_metadata(item)
    elif isinstance(value, list):
        for item in value:
            verify_public_metadata(item)


def record(analysis_toc: Path, package: Path, *, omitted_qt_openssl: dict,
           ucrt_inventory: dict | None = None,
           cef_directx: dict | None = None,
           runtime_attributions: dict | None = None) -> dict:
    """Validate private build inputs and publish only relative names, categories and hashes."""
    final_ucrt = scan_ucrt_inventory(package) if ucrt_inventory is not None else []
    entries = {}
    collected_native = {}
    tls_toc = set()
    ucrt_toc = []
    for destination, original, kind in read_binary_toc(analysis_toc):
        relative = "_internal/" + destination
        if is_ucrt_candidate(PurePosixPath(destination).name):
            ucrt_toc.append((destination, kind))
        if is_tls_binary(relative):
            if relative in tls_toc:
                raise ValueError("Duplicate TLS binary in PyInstaller TOC: " + relative)
            tls_toc.add(relative)
        packaged = package / relative
        if kind in {"BINARY", "EXTENSION"} and packaged.is_file() and original.is_file():
            collected_native[destination] = {
                "source_kind": _source_kind(original), "source_sha256": _sha256(original),
                "packaged_sha256": _sha256(packaged),
            }
        if destination not in OPENSSL_DLLS:
            continue
        entry = collected_native.get(destination)
        if kind != "BINARY" or not entry:
            raise ValueError("OpenSSL binary source or copy missing: " + destination)
        if entry["source_sha256"] != entry["packaged_sha256"]:
            raise ValueError("OpenSSL binary changed after collection: " + destination)
        if entry["source_kind"] != "Python base installation":
            raise ValueError("OpenSSL DLL source outside the Python base installation: " + destination)
        entries[destination] = {"source_kind": entry["source_kind"], "sha256": entry["source_sha256"]}
    if set(entries) != set(OPENSSL_DLLS):
        raise ValueError("Expected Python OpenSSL DLL origins, found " + ", ".join(sorted(entries)))
    final_tls = {p.relative_to(package).as_posix() for p in package.rglob("*")
                 if is_tls_binary(p.relative_to(package).as_posix())}
    if final_tls != set(RETAINED_TLS):
        raise ValueError("Unexpected or missing TLS binary in the final package")
    collected_mysql = tls_toc.intersection(MYSQL_DLLS)
    if collected_mysql not in (set(), set(MYSQL_DLLS)):
        raise ValueError("Partial MySQL OpenSSL DLL collection in PyInstaller TOC")
    removed = {QT_OPENSSL_BACKEND, *collected_mysql}
    if (tls_toc != set(RETAINED_TLS) | removed
            or set(omitted_qt_openssl["files"]) != removed
            or set(omitted_qt_openssl["never_collected"]) != set(MYSQL_DLLS) - collected_mysql
            or set(omitted_qt_openssl["omitted_mysql_dlls"]) != {
                PurePosixPath(path).name for path in collected_mysql
            }
            or set(omitted_qt_openssl["retained"]) != set(RETAINED_TLS)):
        raise ValueError("TLS provenance report does not match the PyInstaller TOC")
    if ucrt_inventory is not None:
        expected_ucrt = set(UCRT_DLLS)
        collected_ucrt = {name for name, _ in ucrt_toc}
        if (len(ucrt_toc) != len(collected_ucrt)
                or collected_ucrt not in (set(), expected_ucrt)
                or any(kind != "BINARY" for _, kind in ucrt_toc)
                or final_ucrt
                or ucrt_inventory != {
                    "removed": list(UCRT_DLLS) if collected_ucrt else [],
                    "never_collected": [] if collected_ucrt else list(UCRT_DLLS),
                }):
            raise ValueError("UCRT provenance does not match the PyInstaller TOC")
    result = {"tool": "PyInstaller 6.22.3 Analysis TOC", "dlls": entries,
              "collected_native": collected_native,
              "omitted_qt_openssl": omitted_qt_openssl}
    if ucrt_inventory is not None:
        result["ucrt_inventory"] = ucrt_inventory
    if cef_directx is not None:
        result["cef_directx_payload"] = cef_directx
    if runtime_attributions is not None:
        mesa = runtime_attributions["mesa_llvm"]
        expected_runtime = {
            **runtime_attributions["cpython"]["binaries"],
            mesa["binary"].removeprefix("_internal/"): mesa["sha256"],
        }
        for name, expected_hash in expected_runtime.items():
            entry = collected_native.get(name, {})
            if entry.get("source_sha256") != expected_hash or entry.get("packaged_sha256") != expected_hash:
                raise ValueError("Runtime notice does not match the binary collection origin: " + name)
    verify_public_metadata(result)
    target = package / "third_party_licenses" / "binary-provenance.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
