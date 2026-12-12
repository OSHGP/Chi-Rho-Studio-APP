"""Copy installed distribution license texts into a portable candidate.

This is an evidence collection step, not a declaration of release clearance.
"""
from __future__ import annotations

import importlib.metadata as metadata
import hashlib
import json
from pathlib import Path
import shutil
import sys

from build_windows_source_bundle import FFMPEG_CONFIGURATION, FFMPEG_DLLS
from chromium_credits import collect as collect_chromium_credits
from qt_third_party import collect as collect_qt_third_party
from windows_cef_payload import DAWN_DXC, DAWN_DXC_NAME, OMITTED_SDK_DLLS, SIDECAR, digest
from windows_runtime_notices import collect as collect_runtime_notices


WHEELS = (
    "PySide6", "PySide6-Essentials", "PySide6-Addons",
    "shiboken6", "qrcode", "pyinstaller",
)
EXTRA_WHEELS = {"Qt6WebEngineCore.dll": "PySide6-WebEngine"}
LICENSE_NAMES = ("license", "licence", "copying", "notice", "authors", "copyright")
MAX_LICENSE_BYTES = 8 * 1024 * 1024
CURATED = {
    "Qt/LGPL-3.0-only.txt": (
        "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
        "https://github.com/qtproject/pyside-pyside-setup/blob/v6.12.0/LICENSES/LGPL-3.0-only.txt"),
    "Qt/GPL-3.0-only.txt": (
        "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
        "https://github.com/qtproject/pyside-pyside-setup/blob/v6.12.0/LICENSES/GPL-3.0-only.txt"),
    "FFmpeg/COPYING.LGPLv2.1": (
        "246041b6ecf9bc32d718a62c57877c78b5eb397b6467e74ed7ae2626ab189c30",
        "https://github.com/FFmpeg/FFmpeg/blob/n9.0.1/COPYING.LGPLv2.1"),
    "FFmpeg/LICENSE.md": (
        "2e1d16c72fd74e12063776371da757322f8b77589386532f4fd8634bde7de1af",
        "https://github.com/FFmpeg/FFmpeg/blob/n9.0.1/LICENSE.md"),
    "OpenSSL/LICENSE.txt": (
        "7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a",
        "https://github.com/openssl/openssl/blob/openssl-3.0.16/LICENSE.txt"),
}


def _license_member(member: object) -> bool:
    parts = Path(str(member)).parts
    if not parts or ".dist-info" not in parts[0].lower():
        return False
    return ("licenses" in (part.lower() for part in parts[1:-1])
            or any(parts[-1].lower().startswith(prefix) for prefix in LICENSE_NAMES))


def collect(package: Path, *, python_prefix: Path | None = None,
            license_root: Path | None = None, cef_directx: dict | None = None,
            ucrt_inventory: dict | None = None) -> dict:
    """Collect verbatim files from the installed build environment.

    Missing files are reported so the candidate can be inspected without
    inventing replacement license text or claiming the notices are complete.
    """
    destination = package / "third_party_licenses"
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir()
    names = list(WHEELS)
    internal = package / "_internal"
    qt_pdf_dll = (internal / "PySide6" / "Qt6Pdf.dll").is_file()
    qt_pdf_plugin = (internal / "PySide6" / "plugins" / "imageformats" / "qpdf.dll").is_file()
    if qt_pdf_dll != qt_pdf_plugin:
        raise ValueError("Qt PDF bundle pair changed")
    if qt_pdf_dll:
        names.append("PySide6-Pdf")
    for binary, wheel in EXTRA_WHEELS.items():
        if any(p.name.lower() == binary.lower() for p in (package / "_internal").rglob("*")):
            names.append(wheel)
    result: dict = {"purpose": "candidate license evidence; public release gate remains open",
                    "release_gate": "OPEN -- manual attribution and source review required",
                    "distributions": {}, "python": {}, "curated_terms": {},
                    "review_required": [
                        "Confirm the staged Qt/PySide6 LGPLv3 module inventory, prominent notice and replacement instructions.",
                        "Verify and publish the matching APP, Qt/PySide6 and FFmpeg source bundle alongside the binary.",
                        "Reconcile the shipped files with the packaged Qt, FFmpeg and CEF/Chromium credits, including Chromium PDFium.",
                        "Verify retained Python OpenSSL provenance and notices against the final package.",
                        "Confirm the final package contains the reviewed Mesa/LLVM and CPython notices.",
                    ]}
    for name in names:
        entry: dict = {"version": None, "files": [], "status": "license file not found"}
        result["distributions"][name] = entry
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            entry["status"] = "distribution not installed"
            continue
        entry["version"] = distribution.version
        for member in sorted(distribution.files or (), key=str):
            if not _license_member(member):
                continue
            path = Path(distribution.locate_file(member))
            if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_LICENSE_BYTES:
                continue
            # Never import wheel-provided traversal paths into the release tree.
            rel = Path(str(member))
            if ".." in rel.parts or rel.is_absolute():
                continue
            target = destination / name / Path(*rel.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            entry["files"].append(target.relative_to(package).as_posix())
        if entry["files"]:
            entry["status"] = "files copied; review required"
        if name.startswith("PySide6") or name == "shiboken6":
            if entry["files"] and not any(
                "LGPL" in file or "/GPL-" in file for file in entry["files"]
            ):
                entry["status"] = "commercial reference only in wheel; open-source terms require separate review"

    prefix = python_prefix or Path(sys.base_prefix)
    python_entry = result["python"]
    python_entry["version"] = sys.version.split()[0]
    python_entry["status"] = "license file not found"
    for name in ("LICENSE.txt", "LICENSE", "LICENSE.md"):
        candidate = prefix / name
        if candidate.is_file() and not candidate.is_symlink() and candidate.stat().st_size <= MAX_LICENSE_BYTES:
            target = destination / "Python" / candidate.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(candidate, target)
            python_entry["file"] = target.relative_to(package).as_posix()
            python_entry["status"] = "file copied; review required"
            break

    qt_present = (internal / "PySide6" / "Qt6Core.dll").is_file()
    qt_directory = internal / "PySide6"
    ffmpeg_present = any((qt_directory / name).is_file() for name in FFMPEG_DLLS)
    openssl_path = internal / "libcrypto-3.dll"
    openssl_present = openssl_path.is_file()
    if any((internal / name).exists() for name in
           ("libcrypto-3-x64.dll", "libssl-3-x64.dll")) or \
       (internal / "PySide6" / "plugins" / "tls" / "qopensslbackend.dll").exists():
        raise ValueError("Excluded Qt OpenSSL component found in candidate")
    ucrt_notice = (
        "The 43 historical app-local UCRT/API-set copies were removed from this build.\n\n"
        if ucrt_inventory and ucrt_inventory["removed"] else
        "No app-local UCRT/API-set copies were collected in this build.\n\n"
        if ucrt_inventory and ucrt_inventory["never_collected"] else
        "The app-local UCRT/API-set inventory is recorded in "
        "`third_party_licenses/binary-provenance.json`.\n\n"
    )
    if qt_present:
        pinned = [("PySide6-Essentials", "6.12.0")]
        if qt_pdf_dll:
            pinned.append(("PySide6-Pdf", "6.12.0.140"))
        for name, expected in pinned:
            if result["distributions"][name]["version"] != expected:
                raise ValueError("Qt wheel version does not match curated terms: " + name)
    if openssl_present:
        if not (internal / "libssl-3.dll").is_file() or b"OpenSSL 3.0.16" not in openssl_path.read_bytes():
            raise ValueError("OpenSSL DLL version changed: " + openssl_path.name)
    if qt_present and not (internal / "PySide6" / "plugins" / "tls" / "qschannelbackend.dll").is_file():
        raise ValueError("Qt Schannel backend missing")
    if ffmpeg_present:
        if not all((qt_directory / name).is_file() for name in FFMPEG_DLLS):
            raise ValueError("FFmpeg DLL set changed")
        configuration = FFMPEG_CONFIGURATION.encode("ascii") + b"\0"
        if configuration not in (qt_directory / "avcodec-63.dll").read_bytes():
            raise ValueError("FFmpeg build configuration no longer matches the staged source instructions")
        result["ffmpeg"] = {
            "configuration": FFMPEG_CONFIGURATION,
            "dlls": {name: digest(qt_directory / name) for name in FFMPEG_DLLS},
        }
    root = license_root or Path(__file__).resolve().parent / "release_licenses"
    for relative, (expected_hash, url) in CURATED.items():
        group = relative.split("/", 1)[0]
        if not {"Qt": qt_present, "FFmpeg": ffmpeg_present,
                "OpenSSL": openssl_present}[group]:
            continue
        original = root / relative
        if not original.is_file() or original.is_symlink() or \
           hashlib.sha256(original.read_bytes()).hexdigest() != expected_hash:
            raise ValueError("Curated license missing or changed: " + relative)
        target = destination / "upstream" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target)
        result["curated_terms"][relative] = {
            "file": target.relative_to(package).as_posix(),
            "sha256": expected_hash, "upstream": url,
            "status": "verbatim text; component and binary review required",
        }
    if qt_present:
        result["qt_third_party"] = collect_qt_third_party(package, source=root / "Qt")
        result["runtime_attributions"] = collect_runtime_notices(package, root, python_entry)
    stage = package / SIDECAR
    if stage.exists():
        if (cef_directx is None or cef_directx.get("omitted_microsoft_sdk_dlls") != OMITTED_SDK_DLLS
                or cef_directx.get("retained_dawn_dxc") != {"file": DAWN_DXC_NAME, **DAWN_DXC}):
            raise ValueError("Missing portable CEF DirectX provenance")
        if not (stage / DAWN_DXC_NAME).is_file() or digest(stage / DAWN_DXC_NAME) != DAWN_DXC["sha256"]:
            raise ValueError("Pinned Dawn dxcompiler.dll missing or changed")
        result["chromium"] = collect_chromium_credits(package, source=root / "Chromium")
        shader_source = root / "DirectXShaderCompiler"
        shader_target = destination / "DirectXShaderCompiler"
        shader_target.mkdir()
        shader_texts = {"LICENSE.TXT": "27a49e35d1da96eba18fba54bc882667ff0ff8c0254f16f2b6e165d605ba7df8",
                        "ThirdPartyNotices.txt": "19512a5d0a015ef16d167272c164da49a604614a786206212a80ad486ed0be6d"}
        for name, expected in shader_texts.items():
            contents = (shader_source / name).read_bytes()
            if hashlib.sha256(contents).hexdigest() != expected:
                raise ValueError("DirectX Shader Compiler license changed: " + name)
            (shader_target / name).write_bytes(contents)
        result["directx_shader_compiler"] = {
            "files": ["third_party_licenses/DirectXShaderCompiler/" + n for n in shader_texts],
            "notice_source": "https://github.com/microsoft/DirectXShaderCompiler/tree/" + DAWN_DXC["source_commit"],
            "binary_origin": "Pinned official CEF 151.3.17 Windows x64 distribution",
            "dlls": {DAWN_DXC_NAME: DAWN_DXC},
            "omitted_microsoft_sdk_dlls": cef_directx["omitted_microsoft_sdk_dlls"],
        }
    (destination / "collection-index.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if qt_present:
        (package / "THIRD_PARTY_NOTICES.md").write_text(
            "# Third-party notices -- Windows portable build\n\n"
            "These notices identify the third-party components distributed with this "
            "Windows build. The license texts and additional copyright notices are in "
            "`third_party_licenses/`; the exact file hashes are in `package-manifest.json`. "
            "See `SOURCE_AND_REPLACEMENT.md` and the matching source archive for source "
            "and library-replacement information. Chi Rho Studio remains free to use.\n\n"
            "## Qt and Qt for Python\n\n"
            "Qt 6.12.0 libraries and PySide6/shiboken6 6.12.0 bindings are distributed "
            "under LGPLv3 for the packaged modules and bindings. The LGPLv3 and its "
            "incorporated GPLv3 text are at `third_party_licenses/upstream/Qt/`. "
            "Copyright The Qt Company Ltd. and "
            "contributors. Third-party code contained in the shipped Qt modules is "
            "attributed in `third_party_licenses/Qt/THIRD_PARTY.md`, with individual "
            "copyright statements and license texts. The wheel's commercial-reference "
            "file does not grant Chi Rho Studio a commercial Qt license.\n\n"
            "## Multimedia and cryptography\n\n"
            "FFmpeg 9.0.1 shared libraries are distributed under LGPL 2.1 or later, "
            "with additional third-party terms in the Qt multimedia appendix. "
            "Copyright the FFmpeg developers. License and component texts are under "
            "`third_party_licenses/upstream/FFmpeg/` and "
            "`third_party_licenses/Qt/`. Python's retained OpenSSL DLL pair identifies "
            "as 3.0.16; OpenSSL is Apache 2.0 licensed, with its full text at "
            "`third_party_licenses/upstream/OpenSSL/LICENSE.txt`. "
            "Copyright the OpenSSL Project and contributors. Qt uses the shipped "
            "Windows Schannel TLS plugin and retains the certificate-only backend. "
            "The unused Qt OpenSSL plugin is excluded. Collection origins, hashes and "
            "exclusions are in `third_party_licenses/binary-provenance.json`.\n\n"
            "## Browser and graphics runtime\n\n"
            "CEF 151.3.17 with Chromium 151.0.7922.138 is distributed under its BSD "
            "license at `cef_custom_html_runtime/stage-windows/LICENSE.txt`. "
            "Chromium's BSD license and the generated third-party credits extracted "
            "from this same CEF binary are under `third_party_licenses/Chromium/`; "
            "those credits include PDFium. The bundled `dxcompiler.dll` is the pinned "
            "Dawn build. Its matched DirectX Shader Compiler license and third-party "
            "notices are in `third_party_licenses/DirectXShaderCompiler/`. "
            "Qt also includes Mesa llvmpipe 11.2.2 with LLVM 3.6.2 as its software "
            "OpenGL fallback in `opengl32sw.dll`. Its notices are in "
            "`third_party_licenses/upstream/MesaLLVM/`.\n\n"
            "## Python and other packaged components\n\n"
            "The Windows Python 3.12.10 license, including its libffi and bzip2 notices, "
            "is in `third_party_licenses/Python/LICENSE.txt`. Additional notices from "
            "CPython 3.12.10 for bundled code, including Expat, libmpdec and HACL*, "
            "are in `third_party_licenses/upstream/CPython/`. SQLite is dedicated to the "
            "public domain (https://www.sqlite.org/copyright.html). qrcode 8.2 is "
            "covered by `third_party_licenses/qrcode/LICENSE`. The PyInstaller 6.22.3 "
            "bootloader has a GPLv2-or-later bootloader exception documented at "
            "`third_party_licenses/pyinstaller/licenses/COPYING.txt`.\n\n"
            "## Microsoft runtime files\n\n"
            "Microsoft Visual C++ runtime DLLs are not bundled. Windows users "
            "must separately install Microsoft's x64 Visual C++ v14 "
            "Redistributable (version 14.44.35211.0 or newer) before running "
            "CRS: https://aka.ms/vc14/vc_redist.x64.exe. The Windows SDK copies of "
            "`d3dcompiler_47.dll` and `dxil.dll` are omitted from this portable "
            "package. "
            "Windows 10/11 supplies the system Universal C Runtime. "
            + ucrt_notice +
            "The file inventory and collected license references are indexed in "
            "`third_party_licenses/collection-index.json`.\n",
            encoding="utf-8",
        )
    return result


if __name__ == "__main__":
    raise SystemExit("Import collect() from build_windows_exe.py")
