"""Stage and validate the pinned CEF runtime used by the source launchers."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

from build_windows_local import CEF_COMMIT, CEF_VERSION, archive_members, verify_helper_sources
from windows_cef_payload import (
    MANIFEST, SIDECAR, digest, file_hashes, stage_portable_runtime, verify_source_sidecar,
)

ROOT = Path(__file__).resolve().parent.parent
HELPER_DIR = ROOT / "cef_custom_html_runtime"
WINDOWS_ARCHIVE_SHA256 = "7945d8110f572701d393551a0f4f44617545e1ec36eae4b77717f68fff003e51"
WINDOWS_SIDECAR_SHA256 = "9b7d310cce3886d64266e60d237f6f7d3af4fad2f71b4798bbf7c0be8b951685"
HELPER = "crs_cef_osr_helper"
CEF_RESOURCES = {"icudtl.dat", "resources.pak", "chrome_100_percent.pak",
                 "chrome_200_percent.pak", "locales/en-US.pak",
                 "v8_context_snapshot.bin", "LICENSE.txt"}
WINDOWS_REQUIRED = CEF_RESOURCES | {
    f"{HELPER}.exe", f"{HELPER}.dll", "libcef.dll", "chrome_elf.dll",
    "libEGL.dll", "libGLESv2.dll", "vulkan-1.dll", "vk_swiftshader.dll",
    "vk_swiftshader_icd.json", "prepare_windows_runtime.ps1",
}
LINUX_REQUIRED = CEF_RESOURCES | {HELPER, "libcef.so", "chrome-sandbox"}


def helper_sources(root: Path) -> dict[str, str]:
    helper = root / "cef_custom_html_runtime"
    names = ["CMakeLists.txt", *(f"src/{p.name}" for p in (helper / "src").iterdir() if p.is_file())]
    return {name: digest(helper / name) for name in sorted(names)}


def read_manifest(stage: Path) -> dict:
    path = stage / MANIFEST
    if not path.is_file():
        raise ValueError(f"Missing {path}. Install or build the complete CEF runtime.")
    return json.loads(path.read_text(encoding="utf-8"))


def verify_runtime(root: Path, stage: Path, platform: str, *, published=False) -> None:
    manifest = read_manifest(stage)
    sandbox = "bootstrapc" if platform == "windows64" else "userns"
    if (manifest["platform"], manifest["cef_version"], manifest["sandbox"]) != (
        platform, CEF_VERSION, sandbox
    ):
        raise ValueError(f"Expected sandboxed CEF {CEF_VERSION} for {platform} at {stage}")
    if published and (manifest["source_commit"] != CEF_COMMIT or
                      digest(stage / MANIFEST) != WINDOWS_SIDECAR_SHA256):
        raise ValueError("Published Windows CEF sidecar identity does not match the beta")

    required = WINDOWS_REQUIRED if platform == "windows64" else LINUX_REQUIRED
    missing = sorted(name for name in required if not (stage / name).is_file())
    if missing:
        raise ValueError(f"CEF runtime is incomplete at {stage} (missing {', '.join(missing)})")
    files = file_hashes(stage)
    if platform == "windows64":
        verify_source_sidecar(stage, files, require_hosted_check=published)
        verify_helper_sources(root, manifest)
    else:
        files.pop(MANIFEST)
        if files != manifest["files_sha256"]:
            raise ValueError(f"CEF runtime inventory or SHA-256 mismatch at {stage}")
        if manifest["source_sha256"] != helper_sources(root):
            raise ValueError("CEF helper sources have changed. Build the Linux runtime from this checkout.")
        if not os.access(stage / HELPER, os.X_OK):
            raise ValueError(f"CEF helper is not executable at {stage / HELPER}")


@contextmanager
def staging_directory(destination: Path):
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"{destination} already exists. Move that directory aside before installing.")
    with tempfile.TemporaryDirectory(prefix=".crs-cef-", dir=destination.parent) as temp:
        stage = Path(temp) / "runtime"
        yield stage
        if destination.exists() or destination.is_symlink():
            raise ValueError(f"{destination} appeared during staging. Existing runtime was preserved.")
        stage.rename(destination)


def install_windows_release(archive: Path, root: Path = ROOT) -> None:
    """Extract only the sidecar from the already published, hash-pinned ZIP."""
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != WINDOWS_ARCHIVE_SHA256:
            raise ValueError("Windows portable ZIP SHA-256 does not match the published beta")
        stream.seek(0)
        with zipfile.ZipFile(stream) as bundle, staging_directory(root / SIDECAR) as stage:
            prefix = "Chi-Rho-Studio-0.16.0-b.2/" + SIDECAR + "/"
            for name, member in archive_members(bundle).items():
                if name.startswith(prefix):
                    dest = stage / name.removeprefix(prefix)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(member) as source, dest.open("xb") as output:
                        shutil.copyfileobj(source, output)
            verify_runtime(root, stage, "windows64", published=True)


def stage_windows_build(runtime: Path, root: Path = ROOT) -> None:
    """Apply the portable DLL policy to the output of the local Windows CEF build."""
    manifest = read_manifest(runtime)
    verify_helper_sources(root, manifest)
    with staging_directory(root / SIDECAR) as stage:
        stage_portable_runtime(runtime, stage, manifest)
        verify_runtime(root, stage, "windows64")


def record_linux_build(stage: Path, root: Path = ROOT) -> None:
    """Record an already-staged build made by the pinned Linux build script."""
    manifest_path = stage / MANIFEST
    files = file_hashes(stage)
    files.pop(MANIFEST, None)
    manifest = {"cef_version": CEF_VERSION, "platform": "linux64", "sandbox": "userns",
                "source_sha256": helper_sources(root), "files_sha256": files}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    verify_runtime(root, stage, "linux64")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install-windows-release", "stage-windows-build",
                                           "record-linux-build"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    path = args.path.resolve()
    try:
        if args.action == "record-linux-build":
            record_linux_build(path)
            print(f"Verified Linux CEF runtime at {path}.")
            return 0
        if args.action == "install-windows-release":
            install_windows_release(path)
        else:
            stage_windows_build(path)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        print(f"Chi Rho Studio CEF setup: {error}", file=sys.stderr)
        return 1
    print(f"Verified Windows CEF runtime at {ROOT / SIDECAR}.")
    print("Prepare its sandbox directory permissions as described in docs/SOURCE_SETUP.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
