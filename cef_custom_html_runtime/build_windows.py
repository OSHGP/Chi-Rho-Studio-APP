"""Build the pinned sandboxed helper using an existing Windows C++ toolchain.

SDK, object files and the candidate runtime stay outside the CRS checkout.
This does not install the candidate into a running copy of CRS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen
from uuid import uuid4

CEF_VERSION = "151.3.17+gf059e67+chromium-151.0.7922.138"
ARCHIVE = f"cef_binary_{CEF_VERSION}_windows64.tar.bz2"
URL = "https://cef-builds.spotifycdn.com/" + ARCHIVE.replace("+", "%2B")
ROOT = Path(__file__).resolve().parent


def run(*args: str | Path) -> None:
    subprocess.run([str(arg) for arg in args], check=True)


def check_sdk(sdk: Path) -> None:
    for relative in (
        "CMakeLists.txt", "cmake/FindCEF.cmake", "include/cef_sandbox_win.h",
        "libcef_dll/CMakeLists.txt", "Release/libcef.lib", "Release/libcef.dll",
        "Release/bootstrapc.exe", "Resources/icudtl.dat", "LICENSE.txt",
    ):
        if not (sdk / relative).is_file():
            raise ValueError(f"Missing Windows x64 CEF SDK file: {relative}")
    header = (sdk / "include/cef_version.h").read_text(encoding="utf-8")
    match = re.search(r'^#define CEF_VERSION\s+"([^"]+)"', header, re.MULTILINE)
    if not match or match[1] != CEF_VERSION:
        raise ValueError(f"The SDK must be exactly CEF {CEF_VERSION}")


def download_sdk(work: Path) -> Path:
    archive = work / ARCHIVE
    with urlopen(URL + ".sha1", timeout=60) as response:
        expected = response.read(1024).decode("ascii").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("The official CEF SHA-1 response is invalid")
    digest = hashlib.sha1()
    with urlopen(URL, timeout=60) as response, archive.open("xb") as output:
        while block := response.read(1024 * 1024):
            digest.update(block)
            output.write(block)
    if digest.hexdigest() != expected:
        raise ValueError("Official CEF archive SHA-1 mismatch; refusing extraction")
    print(f"Official CEF archive SHA-1 verified: {expected}", flush=True)
    with tarfile.open(archive, "r:bz2") as bundle:
        bundle.extractall(work, filter="data")
    return work / ARCHIVE.removesuffix(".tar.bz2")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path,
                        help="New, unused build directory outside the checkout")
    parser.add_argument("--cef-root", type=Path, help="Existing matching Windows x64 SDK")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run this on the hosted Windows runner, using MSVC 2022")
    work = (args.work_dir or Path(tempfile.gettempdir()) /
            f"crs-cef151-{uuid4().hex}").resolve()
    repo = ROOT.parent.resolve()
    if work.is_relative_to(repo) or repo.is_relative_to(work):
        parser.error("The build directory must be outside the checkout")
    work.mkdir(parents=True, exist_ok=False)
    sdk = args.cef_root.resolve() if args.cef_root else download_sdk(work)
    check_sdk(sdk)
    build = work / "build"
    run("cmake", "-S", ROOT, "-B", build, "-G", "Visual Studio 17 2022", "-A", "x64",
        f"-DCEF_ROOT={sdk}", "-DUSE_SANDBOX=ON", "-DCRS_BUILD_FRAMEBUFFER_TEST=ON")
    run("cmake", "--build", build, "--config", "Release", "--target",
        "crs_cef_osr_helper", "crs_framebuffer_test", "--parallel", "4")
    run(sys.executable, ROOT.parent / "tests/test_cef_portable_runtime.py",
        "--framebuffer-exe", build / "Release/crs_framebuffer_test.exe")
    stage = work / "runtime"
    stage.mkdir()
    for path in (build / "Release").iterdir():
        if path.name == "locales":
            shutil.copytree(path, stage / path.name)
        elif path.is_file() and path.suffix.lower() in {
            ".dll", ".exe", ".bin", ".pak", ".json", ".dat",
        } and path.name != "crs_framebuffer_test.exe":
            shutil.copy2(path, stage / path.name)
    shutil.copy2(sdk / "LICENSE.txt", stage / "LICENSE.txt")
    shutil.copy2(ROOT / "prepare_windows_runtime.ps1", stage)
    for relative in (
        "crs_cef_osr_helper.exe", "crs_cef_osr_helper.dll", "libcef.dll",
        "chrome_elf.dll", "icudtl.dat", "resources.pak", "v8_context_snapshot.bin",
        "locales/en-US.pak", "LICENSE.txt",
    ):
        if not (stage / relative).is_file():
            raise ValueError(f"Incomplete runtime: {relative}")
    bootstrap = sdk / "Release/bootstrapc.exe"
    if bootstrap.read_bytes() != (stage / "crs_cef_osr_helper.exe").read_bytes():
        raise ValueError("The helper EXE is not the matching SDK bootstrapc.exe")
    manifest = {
        "cef_version": CEF_VERSION,
        "platform": "windows64",
        "sandbox": "bootstrapc",
        "source_commit": os.environ.get("GITHUB_SHA", "unrecorded-local-build"),
        "source_sha256": {
            p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted([ROOT / "CMakeLists.txt", *ROOT.glob("src/*")]) if p.is_file()
        },
        "files_sha256": {
            p.relative_to(stage).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(stage.rglob("*")) if p.is_file()
        },
        "acceptance": "candidate; Windows VM rendering and workspace tests pending",
    }
    (stage / "runtime-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
        stage / "prepare_windows_runtime.ps1")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"runtime={stage}\n")
    print(f"Candidate runtime: {stage}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
