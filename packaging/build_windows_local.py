"""Build both local Windows candidate ZIPs from a reviewed Git export."""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import ntpath
from pathlib import Path
import re
import shutil
import stat
import sys
import sysconfig
import zipfile

from build_windows_exe import build
from build_windows_source_bundle import stage_export
from windows_cef_payload import HOSTED_CHECK, MANIFEST, SIDECAR, digest, file_hashes, verify_portable_runtime


CEF_COMMIT = "6fb0e738f5084e202f84d84979ee45aafa7348a7"
CEF_ARCHIVE_SHA256 = "15de4b1bd011fa348a7e1295c100d5ee4ca50560cd7ec6b6f6d3af157480c4e5"
CEF_MANIFEST_SHA256 = "f8dcb72ee5ea0e4ca705c47a70cbb46422330060bd8635c0926ac0fa50cabe43"
CEF_HOSTED_CHECK_SHA256 = "dfc0291b690152d3505bf9aa4ccaea783aa60bd91bccc45a1050e92cbc200e46"
CEF_VERSION = "151.3.17+gf059e67+chromium-151.0.7922.138"
PREPARE_RUNTIME = "prepare_windows_runtime.ps1"
MPL_COMMENTS = {
    "CMakeLists.txt": b"# CRS-authored portions: MPL-2.0 (see ../LICENSE).",
    "src/crs_cef_osr_helper.cpp": b"// CRS-authored portions: MPL-2.0 (see ../../LICENSE).",
}
PRIVATE_ENTRIES = {".git", "workspace", "workspace-location.json", "application-settings.json"}
BUILD_VERSIONS = {
    "PySide6": "6.12.0", "PySide6-Essentials": "6.12.0",
    "PySide6-Addons": "6.12.0", "shiboken6": "6.12.0",
    "qrcode": "8.2", "pyinstaller": "6.22.3",
}


def _is_reserved_windows_component(name: str) -> bool:
    # Use Windows semantics even when preparing a ZIP on Linux.
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    # Python 3.12 fallback. archive_members checks syntax and trailing dots
    # and spaces separately, so only the device-name rules are needed here.
    stem = name.partition(".")[0].rstrip(" ").upper()
    return (
        stem in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
        or re.fullmatch(r"(?:COM|LPT)[1-9¹²³]", stem) is not None
    )


def archive_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    """Check Windows names and types before extracting or verifying ZIP members."""
    entries = {}
    spellings = {}
    files = {}
    for entry in archive.infolist():
        name = entry.filename.removesuffix("/")
        parts = name.split("/")
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if (entry.orig_filename != entry.filename or name in entries
                or kind not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)
                or any(not part or part in {".", ".."}
                       or part.endswith((" ", "."))
                       or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
                       or _is_reserved_windows_component(part)
                       or part.casefold() in PRIVATE_ENTRIES
                       for part in parts)):
            raise ValueError(f"Invalid or duplicate ZIP member: {name!r}")
        entries[name] = entry
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            previous = spellings.setdefault(prefix.casefold(), prefix)
            if previous != prefix:
                raise ValueError(f"Case collision in ZIP members: {name!r}")
        if not entry.is_dir():
            files[name] = entry
    for name in entries:
        if any(prefix in files for prefix in _parent_names(name)):
            raise ValueError(f"ZIP file used as a directory: {name!r}")
    return files


def _parent_names(name: str):
    while "/" in name:
        name = name.rsplit("/", 1)[0]
        yield name


def unpack(archive: zipfile.ZipFile, destination: Path) -> None:
    members = archive_members(archive)
    destination.mkdir()
    for name, entry in members.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)


def unpack_source(archive: Path, expected_sha256: str, commit: str, destination: Path) -> None:
    if digest(archive) != expected_sha256:
        raise ValueError("Application source export SHA-256 mismatch")
    with zipfile.ZipFile(archive) as source:
        if source.comment != commit.encode("ascii"):
            raise ValueError("Application source export does not identify the approved commit")
        if any(name.casefold().rstrip("/") == "todo.md" for name in source.namelist()):
            raise ValueError("Application source export includes the development TODO")
        unpack(source, destination)


def verify_helper_sources(source: Path, manifest: dict) -> None:
    expected = manifest["source_sha256"]
    helper = source / "cef_custom_html_runtime"
    names = {"CMakeLists.txt", *(p.relative_to(helper).as_posix()
                                for p in (helper / "src").rglob("*") if p.is_file())}
    if names != expected.keys():
        raise ValueError("CEF helper source inventory changed")
    for name, sha in {**expected, PREPARE_RUNTIME: manifest["files_sha256"][PREPARE_RUNTIME]}.items():
        current = (helper / name).read_bytes()
        lf = current.replace(b"\r\n", b"\n")
        if current not in (lf, lf.replace(b"\n", b"\r\n")):
            raise ValueError(f"Mixed line endings in CEF build input: {name}")
        candidates = [lf]
        lines = lf.split(b"\n")
        if name in MPL_COMMENTS and lines[4:5] == [MPL_COMMENTS[name]]:
            candidates.append(b"\n".join(lines[:4] + lines[5:]))
        if not any(hashlib.sha256(data).hexdigest() == sha
                   for item in candidates for data in (item, item.replace(b"\n", b"\r\n"))):
            raise ValueError(f"CEF build input changed: {name}")


def unpack_runtime(archive: Path, runtime: Path, source: Path) -> tuple[dict, dict]:
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != CEF_ARCHIVE_SHA256:
            raise ValueError("Standalone CEF archive SHA-256 mismatch")
        stream.seek(0)
        with zipfile.ZipFile(stream) as bundle:
            unpack(bundle, runtime)
    if digest(runtime / MANIFEST) != CEF_MANIFEST_SHA256:
        raise ValueError("Standalone CEF runtime manifest SHA-256 mismatch")
    if digest(runtime / HOSTED_CHECK) != CEF_HOSTED_CHECK_SHA256:
        raise ValueError("Historical CEF hosted check SHA-256 mismatch")
    manifest = json.loads((runtime / MANIFEST).read_text(encoding="utf-8"))
    if (manifest["source_commit"], manifest["cef_version"], manifest["platform"], manifest["sandbox"]) != (
        CEF_COMMIT, CEF_VERSION, "windows64", "bootstrapc"
    ):
        raise ValueError("Standalone CEF build identity changed")
    actual = file_hashes(runtime)
    del actual[MANIFEST], actual[HOSTED_CHECK]
    if len(actual) != 239 or actual != manifest["files_sha256"]:
        raise ValueError("Standalone CEF runtime inventory or hashes changed")
    verify_helper_sources(source, manifest)
    return manifest, {"build_commit": CEF_COMMIT, "archive_sha256": CEF_ARCHIVE_SHA256,
                      "historical_hosted_check_sha256": CEF_HOSTED_CHECK_SHA256}


def verify_driver(source: Path) -> None:
    """Bind the Python packaging code already loaded by this launcher to the export."""
    launcher = Path(__file__).resolve().parent
    original = {p.name: digest(p) for p in launcher.glob("*.py")}
    exported = {p.name: digest(p) for p in (source / "packaging").glob("*.py")}
    if original != exported:
        raise ValueError("Run the packaging launcher from the same approved source export")


def pack(root: Path, target: Path, expected: dict[str, str]) -> None:
    if file_hashes(root) != expected:
        raise ValueError("Staged files do not match the expected ZIP contents")
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(expected):
            bundle.write(root / name, name)
    with zipfile.ZipFile(target) as bundle:
        members = archive_members(bundle)
        if members.keys() != expected.keys():
            raise ValueError("Written candidate ZIP inventory changed")
        for name, entry in members.items():
            with bundle.open(entry) as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != expected[name]:
                    raise ValueError(f"Written candidate ZIP file changed: {name}")


def local_check_passed(report: object) -> bool:
    if not isinstance(report, dict):
        return False
    coverage = report.get("coverage")
    if not isinstance(coverage, str) or not coverage.startswith("local Windows build software rendering;"):
        return False
    if any(report.get(key) != "passed" for key in
           ("osr_two_documents", "unicode_workspace", "clean_shutdown")):
        return False
    renderers = report.get("renderer_restrictions")
    if not isinstance(renderers, list) or not renderers:
        return False
    for renderer in renderers:
        if not isinstance(renderer, dict):
            return False
        pid = renderer.get("pid")
        integrity = renderer.get("integrity_rid")
        app_container = renderer.get("app_container")
        # Match the Windows checker's low-integrity or AppContainer policy.
        if (type(pid) is not int or pid <= 0 or type(integrity) is not int or integrity < 0
                or type(app_container) is not bool or (integrity > 0x1000 and not app_container)):
            return False
    return True


def archive_candidates(package: Path, sources: Path, candidate_dir: Path, commit: str,
                       source_sha256: str, cef_reuse: dict) -> None:
    app_manifest = package / "package-manifest.json"
    app = json.loads(app_manifest.read_text(encoding="utf-8"))
    source_manifest = sources / "SOURCE-MANIFEST.json"
    source = json.loads(source_manifest.read_text(encoding="utf-8"))
    application_archive = f"ChiRhoStudio-app-{commit}.zip"
    source_files = {item["file"]: item["sha256"] for item in source["files"]}
    if (app["source_commit"] != commit or source["application_commit"] != commit
            or source_files.get(application_archive) != source_sha256
            or app["source_archive_sha256"] != source_sha256
            or app["cef_reuse"] != cef_reuse
            or len(source_files) != len(source["files"])):
        raise ValueError("Candidate APP, CEF and corresponding source identities disagree")
    app_files = app["files_sha256"]
    sidecar = package / SIDECAR
    runtime_manifest = sidecar / MANIFEST
    runtime = json.loads(runtime_manifest.read_text(encoding="utf-8"))
    report = json.loads((sidecar / HOSTED_CHECK).read_text(encoding="utf-8"))
    if (runtime["source_commit"] != cef_reuse["build_commit"]
            or digest(runtime_manifest) != app["runtime_manifest_sha256"]
            or runtime["directx_payload"]["input_runtime_manifest_sha256"] != CEF_MANIFEST_SHA256
            or digest(sidecar / HOSTED_CHECK) == cef_reuse["historical_hosted_check_sha256"]
            or not local_check_passed(report)):
        raise ValueError("Candidate CEF build or fresh verification provenance disagrees")
    if verify_portable_runtime(package, app_files) != app["cef_directx_payload"]:
        raise ValueError("Candidate CEF payload provenance changed before archiving")
    candidate_dir.mkdir()
    app_name = f"CRS-portable-windows64-{commit}.zip"
    source_name = f"CRS-source-windows64-{commit}.zip"
    pack(package, candidate_dir / app_name, {**app_files, app_manifest.name: digest(app_manifest)})
    pack(sources, candidate_dir / source_name,
         {**source_files, source_manifest.name: digest(source_manifest),
          "README.md": digest(sources / "README.md")})
    (candidate_dir / "SHA256SUMS.txt").write_text(
        "".join(f"{digest(candidate_dir / name)}  {name}\n" for name in (app_name, source_name)),
        encoding="ascii",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-commit", required=True)
    parser.add_argument("--source-archive", required=True, type=Path)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--cef-archive", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    if (sys.platform != "win32" or sysconfig.get_platform() != "win-amd64"
            or sys.version_info[:3] != (3, 12, 10)):
        parser.error("Use the dedicated Windows x64 Python 3.12.10 build environment")
    for distribution, expected in BUILD_VERSIONS.items():
        try:
            installed = version(distribution)
        except PackageNotFoundError:
            installed = None
        if installed != expected:
            parser.error(f"Expected {distribution}=={expected} in the build environment")
    if not re.fullmatch("[0-9a-f]{40}", args.app_commit) or not re.fullmatch("[0-9a-f]{64}", args.source_sha256):
        parser.error("Supply the full approved Git commit and source ZIP SHA-256 in lowercase")
    work = args.work_dir.resolve()
    launcher = Path(__file__).resolve().parents[1]
    if work.is_relative_to(launcher) or launcher.is_relative_to(work):
        parser.error("Use a new work directory outside the launcher tree")
    work.mkdir(parents=True, exist_ok=False)
    export = work / "app-input.zip"
    shutil.copyfile(args.source_archive, export)
    source = work / "app-source"
    unpack_source(export, args.source_sha256, args.app_commit, source)
    verify_driver(source)
    runtime = work / "cef-input"
    manifest, cef_reuse = unpack_runtime(args.cef_archive, runtime, source)
    package = build(source, runtime, work / "app-build", args.app_commit, manifest,
                    source_archive_sha256=args.source_sha256, cef_reuse=cef_reuse)
    sources = stage_export(source, work / "corresponding-source", args.app_commit,
                           export, args.source_sha256)
    pending = work / "pending-artifacts"
    archive_candidates(package, sources, pending, args.app_commit, args.source_sha256, cef_reuse)
    pending.rename(work / "artifacts")
    print(f"Verified local candidate ZIPs: {work / 'artifacts'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
