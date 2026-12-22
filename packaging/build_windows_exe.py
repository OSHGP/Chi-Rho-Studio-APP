"""Build a portable Windows CRS candidate using the verified CEF runtime."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from collect_windows_notices import collect as collect_licenses
from shared_license_payload import shared_license_data, verify_shared_license_payload
from qt_pdf_filter import exclude_unused_qt_pdf
from qt_tls_filter import exclude_unused_qt_openssl
from virtual_keyboard_filter import exclude_unused_virtual_keyboard
from windows_binary_provenance import record as record_binary_provenance, verify_public_metadata
from windows_cef_payload import (
    SIDECAR, digest, file_hashes, record_hosted_check, stage_portable_runtime,
    verify_portable_runtime,
)
from windows_version_info import metadata, render_resource, verify_executable
from windows_ucrt_filter import exclude_unused_ucrt
from windows_vc_runtime_filter import exclude_bundled_vc_runtime

ROOT = Path(__file__).resolve().parent.parent
DATA_DIRS = ("assets", "locales", "examples", "templates")
DATA_FILES = ("version.json", "ABOUT.md", "LICENSE", "LICENSE-SCOPE.md")
EXCLUDED_APP_LOCALE = "ru-RU.json"
CEF_REQUIRED = ("crs_cef_osr_helper.exe", "crs_cef_osr_helper.dll", "libcef.dll",
                "chrome_elf.dll", "icudtl.dat", "resources.pak",
                "v8_context_snapshot.bin", "LICENSE.txt", "runtime-manifest.json",
                "prepare_windows_runtime.ps1")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--diagnostic-console", action="store_true",
                        help="Retain the console for a diagnostic build")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run on a Windows x64 hosted runner")
    runtime, work = args.runtime.resolve(), args.work_dir.resolve()
    manifest_path = runtime / "runtime-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("cef_version") != "151.3.17+gf059e67+chromium-151.0.7922.138":
        parser.error("CEF version mismatch")
    source_commit = os.environ.get("GITHUB_SHA", "")
    if not source_commit or manifest.get("source_commit") != source_commit:
        parser.error("CEF runtime must be built from this exact source commit")
    package = build(ROOT, runtime, work, source_commit, manifest,
                    diagnostic_console=args.diagnostic_console)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"package={package}\n")
    print(f"Portable candidate: {package}", flush=True)
    return 0


def build(root: Path, runtime: Path, work: Path, source_commit: str, manifest: dict, *,
          diagnostic_console: bool = False, source_archive_sha256: str | None = None,
          cef_reuse: dict | None = None) -> Path:
    """Stage the existing guarded payload from the selected application tree."""
    if work.exists() or work.is_relative_to(root) or root.is_relative_to(work):
        raise ValueError("Use a new work directory outside the source tree")
    for name in CEF_REQUIRED:
        if not (runtime / name).is_file():
            raise ValueError(f"CEF runtime missing {name}")
    work.mkdir(parents=True)
    icon = root / "assets" / "chi_rho_studio_icon.ico"
    if not icon.is_file():
        raise ValueError(f"Application icon missing: {icon}")
    version_info = metadata(root / "version.json")
    version_resource = work / "windows-version-info.txt"
    version_resource.write_text(render_resource(version_info), encoding="utf-8")
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--onedir", "--console" if diagnostic_console else "--windowed",
           "--icon", str(icon), "--name", "ChiRhoStudio",
           "--version-file", str(version_resource),
           "--contents-directory", "_internal", "--distpath", str(work / "dist"),
           "--workpath", str(work / "build"), "--specpath", str(work / "spec")]
    for name in DATA_DIRS:
        source = root / name
        if not source.is_dir():
            raise ValueError(f"Source directory missing: {name}")
        if name == "locales":
            staged = work / "app-locales"
            shutil.copytree(source, staged, ignore=lambda directory, entries: [
                entry for entry in entries
                if Path(directory) == root / "locales"
                and entry.casefold() == EXCLUDED_APP_LOCALE.casefold()
            ])
            source = staged
        cmd += ["--add-data", f"{source}{os.pathsep}{name}"]
    for name in DATA_FILES:
        if not (root / name).is_file():
            raise ValueError(f"Source file missing: {name}")
        cmd += ["--add-data", f"{root / name}{os.pathsep}."]
    for source, destination in shared_license_data(root):
        cmd += ["--add-data", f"{source}{os.pathsep}{destination.as_posix()}"]
    bundled = root / "chi_rho_studio" / "component_packages" / "bundled"
    if not bundled.is_dir():
        raise ValueError("Bundled components missing")
    cmd += ["--add-data", f"{bundled}{os.pathsep}chi_rho_studio/component_packages/bundled"]
    cmd += ["--hidden-import", "PySide6.QtMultimedia", "--hidden-import", "PySide6.QtWebSockets",
            "--hidden-import", "PySide6.QtSvg",
            "--hidden-import", "chi_rho_studio.presentation_process", str(root / "app.py")]
    subprocess.run(cmd, cwd=root, check=True)
    package = work / "dist" / "ChiRhoStudio"
    if not (package / "ChiRhoStudio.exe").is_file():
        raise RuntimeError("PyInstaller did not produce the expected EXE")
    verify_executable(package / "ChiRhoStudio.exe", version_info)
    print("Verified embedded Windows application version resource", flush=True)
    for name in (*DATA_DIRS, *DATA_FILES):
        if not (package / "_internal" / name).exists():
            raise RuntimeError(f"Frozen resources missing: {name}")
    verify_shared_license_payload(root, package / "_internal")
    omitted_keyboard = exclude_unused_virtual_keyboard(package, root)
    if omitted_keyboard:
        print("Omitted unused Qt Virtual Keyboard: " + ", ".join(omitted_keyboard), flush=True)
    omitted_pdf = exclude_unused_qt_pdf(package, root)
    if omitted_pdf:
        print("Omitted unused Qt PDF: " + ", ".join(omitted_pdf), flush=True)
    analysis_toc = work / "build" / "ChiRhoStudio" / "Analysis-00.toc"
    omitted_qt_openssl = exclude_unused_qt_openssl(package, root, analysis_toc)
    print("Removed unused Qt OpenSSL components: "
          + ", ".join(omitted_qt_openssl["files"]), flush=True)
    ucrt_inventory = exclude_unused_ucrt(package)
    print(f"Removed {len(ucrt_inventory['removed'])} app-local UCRT/API-set copies; "
          f"{len(ucrt_inventory['never_collected'])} never collected; "
          "Windows supplies the system UCRT", flush=True)
    stage = package / SIDECAR
    cef_directx = stage_portable_runtime(runtime, stage, manifest)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(stage / "prepare_windows_runtime.ps1")], check=True)
    omitted_vc = exclude_bundled_vc_runtime(package)
    print(f"Omitted {len(omitted_vc)} VC++ runtime DLLs; Microsoft x64 v14 Redistributable is required", flush=True)
    check = [sys.executable, str(root / "cef_custom_html_runtime/check_windows_runtime.py"),
             "--runtime", str(stage)]
    if cef_reuse is not None:
        check.append("--local-build")
    subprocess.run(check, check=True)
    record_hosted_check(stage)
    if any((package / name).exists() for name in (
        "workspace", "workspace-location.json", "application-settings.json",
    )):
        raise RuntimeError("Private application or workspace data found in package")
    installed_packages = subprocess.run(
        [sys.executable, "-m", "pip", "list", "--format=freeze"], check=True,
        capture_output=True, text=True,
    )
    (package / "python-packages.txt").write_text(installed_packages.stdout, encoding="utf-8")
    license_root = root / "packaging" / "release_licenses"
    notice_index = collect_licenses(package, cef_directx=cef_directx,
                                    license_root=license_root,
                                    ucrt_inventory=ucrt_inventory)
    record_binary_provenance(analysis_toc, package, omitted_qt_openssl=omitted_qt_openssl,
                             ucrt_inventory=ucrt_inventory,
                             cef_directx=cef_directx,
                             runtime_attributions=notice_index["runtime_attributions"])
    source_instructions = (license_root / "SOURCE_AND_REPLACEMENT.md").read_text(encoding="utf-8")
    (package / "SOURCE_AND_REPLACEMENT.md").write_text(
        source_instructions.replace("<commit>", source_commit), encoding="utf-8")
    missing = [name for name, item in notice_index["distributions"].items()
               if not item["files"]]
    if notice_index["python"]["status"] == "license file not found":
        missing.append("Python")
    if missing:
        print("REVIEW: no installed license file found for " + ", ".join(missing), flush=True)
    files = file_hashes(package)
    excluded_locale = f"_internal/locales/{EXCLUDED_APP_LOCALE}"
    if any(path.casefold() == excluded_locale.casefold() for path in files):
        raise ValueError(f"Excluded application locale in the portable package: {excluded_locale}")
    if "_internal/locales/en-US.json" not in files:
        raise ValueError("Built-in English application locale missing from the portable package")
    if verify_portable_runtime(package, files) != cef_directx:
        raise ValueError("Portable CEF provenance changed during packaging")
    record = {"source_commit": source_commit, "cef_version": manifest["cef_version"],
              "runtime_manifest_sha256": files[f"{SIDECAR}/runtime-manifest.json"],
              "cef_directx_payload": cef_directx,
              "builder": "PyInstaller onedir", "console": diagnostic_console,
              "icon_sha256": digest(icon), "python": sys.version,
              "excluded_app_data": [excluded_locale],
              "files_sha256": files, "acceptance": "candidate; no-Python Windows VM test pending"}
    if cef_reuse is not None:
        record["cef_reuse"] = cef_reuse
        record["source_archive_sha256"] = source_archive_sha256
    verify_public_metadata(json.loads((stage / "runtime-manifest.json").read_text(encoding="utf-8")))
    verify_public_metadata(json.loads((stage / "hosted-check.json").read_text(encoding="utf-8")))
    verify_public_metadata(record)
    (package / "package-manifest.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return package


if __name__ == "__main__":
    raise SystemExit(main())
