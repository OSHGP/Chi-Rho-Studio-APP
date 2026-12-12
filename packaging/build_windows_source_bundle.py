"""Stage corresponding source archives beside a Windows release candidate.

The source artifact must be published under the distributor's control with
the matching binary. GitHub Actions' temporary artifact is not that delivery.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
import tarfile
import urllib.request


# Annotated upstream tags resolved to these commits before this candidate.
SOURCES = (
    ("qtbase", "qt/qtbase", "v6.12.0", "025bdad181de241e81bf853c8a2d7bf3d19261a9"),
    ("qtdeclarative", "qt/qtdeclarative", "v6.12.0", "4332fbbb4c340463dc8cee36dda0c85d932122d8"),
    ("qtimageformats", "qt/qtimageformats", "v6.12.0", "dc13f2fbff1d579cfb2eb2d9092e3563b4d05b8e"),
    ("qtmultimedia", "qt/qtmultimedia", "v6.12.0", "6ca885f084a3984749d53bb50a0e08bdc60e86cc"),
    ("qtsvg", "qt/qtsvg", "v6.12.0", "883a58532078d003cefef0a549bfe9f885ce41f5"),
    ("qtwebsockets", "qt/qtwebsockets", "v6.12.0", "6aedb199b5d8ee4afa4cfc956ded22bc0a2632e9"),
    ("qt5-build-scripts", "qt/qt5", "v6.12.0", "ef25002ed292b132d1ed3246bfcee1d24a9cd966"),
    ("pyside-setup", "qtproject/pyside-pyside-setup", "v6.12.0", "f50facb83fc3dc5f3240c854668c7a6dd93871b2"),
)

# These are the release tarballs and checksums used by Qt's pinned Windows
# provisioning scripts, rather than repository snapshots of their version tags.
RELEASE_SOURCES = (
    ("ffmpeg-9.0.1.tar.gz", "https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.gz",
     "89c318905212e6b67e10e42ab10ab8007e0aefda", "ffmpeg-9.0.1"),
    ("zlib-1.3.1.tar.gz", "https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz",
     "f535367b1a11e2f9ac3bec723fb007fbc0d189e5", "zlib-1.3.1"),
)

FFMPEG_DLLS = ("avcodec-63.dll", "avformat-63.dll", "avutil-61.dll",
               "swresample-7.dll", "swscale-10.dll")
FFMPEG_CONFIGURATION = (
    "--prefix=/c/FFmpeg-n9.0.1/build/msvc/installed --disable-programs --disable-doc "
    "--disable-debug --enable-network --disable-lzma --enable-pic --disable-vulkan "
    "--disable-v4l2-m2m --disable-decoder=truemotion1 --disable-avdevice "
    "--disable-avfilter --enable-zlib "
    "--extra-cflags='-IC:/zlib-1.3.1/build/amd64' "
    "--extra-ldflags='-LIBPATH:C:/zlib-1.3.1/build/amd64' "
    "--toolchain=msvc --enable-shared --disable-static"
)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def stage_release_source(destination: Path, name: str, url: str,
                         expected_sha1: str, expected_root: str) -> dict:
    target = destination / name
    request = urllib.request.Request(url, headers={"User-Agent": "ChiRhoStudio-source-bundle"})
    sha1 = hashlib.sha1()
    with urllib.request.urlopen(request, timeout=90) as response, target.open("wb") as output:
        while block := response.read(1024 * 1024):
            sha1.update(block)
            output.write(block)
    if sha1.hexdigest() != expected_sha1:
        target.unlink()
        raise ValueError("Release source checksum changed: " + name)
    with tarfile.open(target, "r:gz") as tar:
        members = tar.getmembers()
    if not members or any(
        member.name.rstrip("/") != expected_root
        and not member.name.startswith(expected_root + "/")
        for member in members
    ):
        target.unlink()
        raise ValueError("Release source root changed: " + name)
    return {"file": name, "sha256": digest(target), "sha1": expected_sha1,
            "source": url, "version": expected_root}


def stage(root: Path, destination: Path, commit: str) -> Path:
    if destination.exists():
        raise FileExistsError(destination)
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if actual != commit or len(commit) != 40:
        raise ValueError("Source checkout does not match the Windows build commit")
    destination.mkdir(parents=True)
    archive = destination / f"ChiRhoStudio-app-{commit}.zip"
    with archive.open("wb") as stream:
        subprocess.run(["git", "-C", str(root), "archive", "--format=zip", "HEAD"],
                       stdout=stream, check=True)
    return stage_dependencies(root, destination, commit, archive)


def stage_export(root: Path, destination: Path, commit: str,
                 verified_export: Path, expected_sha256: str) -> Path:
    """Use the exact Git export selected for the local application build."""
    destination.mkdir(parents=True)
    archive = destination / f"ChiRhoStudio-app-{commit}.zip"
    shutil.copyfile(verified_export, archive)
    if digest(archive) != expected_sha256:
        raise ValueError("Application source export changed during staging")
    return stage_dependencies(root, destination, commit, archive)


def stage_dependencies(root: Path, destination: Path, commit: str, archive: Path) -> Path:
    manifest = {"application_commit": commit,
                "purpose": "corresponding source for the Windows binary; publish this artifact with the binary",
                "files": [{"file": archive.name, "sha256": digest(archive),
                           "source": ("tracked release source at the exact CRS build commit; "
                                      "git archive export-ignore applied")}]}
    for name, repo, version, sha in SOURCES:
        filename = f"{name}-{version}-{sha[:12]}.tar.gz"
        target = destination / filename
        url = f"https://github.com/{repo}/archive/{sha}.tar.gz"
        request = urllib.request.Request(url, headers={"User-Agent": "ChiRhoStudio-source-bundle"})
        with urllib.request.urlopen(request, timeout=90) as response, target.open("wb") as output:
            while block := response.read(1024 * 1024):
                output.write(block)
        with tarfile.open(target, "r:gz") as tar:
            first = tar.next()
            if first is None or sha[:7] not in first.name:
                raise ValueError("Downloaded archive does not identify pinned commit: " + name)
        manifest["files"].append({"file": filename, "sha256": digest(target),
                                  "repository": repo, "tag": version, "commit": sha, "source": url})
    for name, url, sha1, expected_root in RELEASE_SOURCES:
        manifest["files"].append(stage_release_source(destination, name, url, sha1, expected_root))
    replacement = (root / "packaging" / "release_licenses" / "SOURCE_AND_REPLACEMENT.md").read_text(encoding="utf-8")
    if FFMPEG_CONFIGURATION not in replacement:
        raise ValueError("FFmpeg build configuration in replacement instructions changed")
    build_note = destination / "FFMPEG_BUILD_CONFIG.txt"
    build_note.write_text(
        "FFmpeg 9.0.1 Windows x64 build configuration\n\n"
        "The packaged DLLs contain this configure line. The build's local paths "
        "may be adjusted when rebuilding.\n\n"
        + FFMPEG_CONFIGURATION + "\n\n"
        "Qt 6.12.0 provisioning scripts in qt5-build-scripts-v6.12.0-*.tar.gz:\n"
        "coin/provisioning/common/windows/install-ffmpeg.ps1\n"
        "coin/provisioning/common/windows/zlib.ps1\n"
        "coin/provisioning/common/shared/ffmpeg_config_options.txt\n"
        "The original upstream release tarballs are kept intact beside this note.\n",
        encoding="utf-8")
    manifest["files"].append({"file": build_note.name, "sha256": digest(build_note),
                              "source": "build configuration embedded in packaged FFmpeg DLLs"})
    (destination / "SOURCE-MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (destination / "README.md").write_text(
        "# Chi Rho Studio Windows corresponding source\n\n"
        "Publish this archive beside the matching Windows binary. The manifest binds each "
        "source archive to a commit and SHA-256. This contains the application source, "
        "Qt 6.12.0 and PySide6 6.12.0 module sources, the exact release tarballs "
        "Qt's Windows scripts use for FFmpeg 9.0.1 and zlib 1.3.1, and "
        "FFMPEG_BUILD_CONFIG.txt. The development TODO is excluded from this "
        "application source archive. Build and library replacement "
        "instructions accompany the binary in "
        "`SOURCE_AND_REPLACEMENT.md`.\n", encoding="utf-8")
    return destination


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    commit = os.environ.get("GITHUB_SHA", "")
    output = Path(os.environ["RUNNER_TEMP"]) / f"crs-source-{commit}"
    stage(root, output, commit)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write("source_dir=" + str(output) + "\n")
    print("Corresponding source staged: " + str(output), flush=True)
