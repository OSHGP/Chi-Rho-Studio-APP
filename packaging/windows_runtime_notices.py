"""Collect reviewed Qt software OpenGL and CPython runtime attributions."""
from __future__ import annotations

from pathlib import Path
import shutil

from windows_cef_payload import digest


PYTHON_VERSION = "3.12.10"
PYTHON_SOURCE = "https://github.com/python/cpython/tree/v" + PYTHON_VERSION
MESA_BINARY = "PySide6/opengl32sw.dll"
MESA_ARCHIVE = ("https://download.qt.io/development_releases/prebuilt/llvmpipe/windows/"
                "opengl32sw-64-mesa_11_2_2-signed_sha256.7z")
RUNTIME_BINARIES = {
    MESA_BINARY: "18aedc7a4b610f53bcc7b7a5c5ed9293c7e86f030e3273ad54ed3bb1ebd36702",
    "python312.dll": "9a0e3435aaa680d868150f87ab3e388ad2eebc22f87e036155c7b4eda8cd2120",
    "pyexpat.pyd": "d615e193d1affcdbfe504e90d3621cbdcff94bf72b79d899126534507fd6d27a",
    "_decimal.pyd": "aeacfead2befcc0768063a037bb64bd32109ae09cb144e5f571b04dd7965db9d",
    "_lzma.pyd": "e3deecc1f59a3b811c608861decd84de1e8df8bafd5e2b39188861318c5a38cf",
}
LLVM = "https://github.com/llvm/llvm-project/blob/llvmorg-3.6.2/llvm/"
CPYTHON = "https://github.com/python/cpython/blob/v" + PYTHON_VERSION + "/"
MESA_NOTICES = {
    "Mesa-Qt-Llvmpipe.txt": (
        "ca4eeeb4f8adc83e5cbef7c0cf802b1321f7fce102a9d8f0af7014822085a108",
        "https://doc.qt.io/qt-6.5/qt-attribution-llvmpipe.html"),
    "LLVM-LICENSE.TXT": (
        "e3bc36440fc927c62d5cc24efeefe225a14d4e34ffeb0c92e430625cce9ee444",
        LLVM + "LICENSE.TXT"),
    "LLVM-COPYRIGHT.regex": (
        "0424e57d4303164dc59a8509c20dae0518b853692e5c2b0e98b11816fdbc97c7",
        LLVM + "lib/Support/COPYRIGHT.regex"),
    "LLVM-MD5-NOTICE.txt": (
        "59a0d2fd71bea59e37b3284f962d2a5a7a0cb63290df174801a18212695b2130",
        LLVM + "lib/Support/MD5.cpp"),
}
PYTHON_NOTICES = {
    "INCORPORATED-NOTICES.rst": (
        "252a02e184352fe94346668944fc31f6721b37099694d14af5bbab246298ad6d",
        CPYTHON + "Doc/license.rst#licenses-and-acknowledgements-for-incorporated-software"),
    "EXPAT-COPYING.txt": (
        "122f2c27000472a201d337b9b31f7eb2b52d091b02857061a8880371612d9534",
        CPYTHON + "Modules/expat/COPYING"),
    "HACL-MIT-NOTICE.txt": (
        "998ce04fb8ad9dedb0bc1b44938f8c3dcf1089780fa105ce1c8c30fb5554d78c",
        CPYTHON + "Modules/_hacl/Hacl_Hash_SHA2.c"),
    "HACL-KREMLIN-NOTICE.txt": (
        "6b7cb4bd5441f287eeb8b745073c11bc5d2974252bec3b6d8c101ff67f918a26",
        CPYTHON + "Modules/_hacl/include/krml/lowstar_endianness.h"),
    "Apache-2.0.txt": (
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
        "https://www.apache.org/licenses/LICENSE-2.0.txt"),
}


def _matches(path: Path, expected: str) -> bool:
    return path.is_file() and not path.is_symlink() and digest(path) == expected


def _copy_notices(package: Path, root: Path, group: str,
                  notices: dict[str, tuple[str, str]]) -> dict:
    destination = package / "third_party_licenses" / "upstream" / group
    destination.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, (sha256, upstream) in notices.items():
        source = root / group / name
        if not _matches(source, sha256):
            raise ValueError(f"Runtime notice missing or changed: {group}/{name}")
        target = destination / name
        shutil.copyfile(source, target)
        files[name] = {"file": target.relative_to(package).as_posix(),
                       "sha256": sha256, "upstream": upstream}
    return files


def collect(package: Path, root: Path, python_entry: dict) -> dict:
    """Bind the checked-in attributions to the reviewed Windows runtime files."""
    if python_entry["version"] != PYTHON_VERSION:
        raise ValueError("CPython version changed; review the pinned runtime notices")
    if "file" not in python_entry:
        raise ValueError("Installed CPython license missing")
    python_license = package / python_entry["file"]
    for name, expected in RUNTIME_BINARIES.items():
        if not _matches(package / "_internal" / name, expected):
            raise ValueError("Reviewed Windows runtime binary missing or changed: " + name)

    return {
        "mesa_llvm": {
            "mesa_version": "11.2.2",
            "llvm_version": "3.6.2",
            "binary": "_internal/" + MESA_BINARY,
            "sha256": RUNTIME_BINARIES[MESA_BINARY],
            "qt_reference_archive": MESA_ARCHIVE,
            "qt_reference_archive_sha256": "c61f801c1760aa24b02c7a8354323cddf368b86f8f5c34b50b3b224f7d728afd",
            "reference_comparison": "PE bytes match after excluding checksum and Authenticode data",
            "notices": _copy_notices(package, root, "MesaLLVM", MESA_NOTICES),
        },
        "cpython": {
            "version": PYTHON_VERSION,
            "source": PYTHON_SOURCE,
            "installed_license_sha256": digest(python_license),
            "binaries": {name: sha for name, sha in RUNTIME_BINARIES.items() if name != MESA_BINARY},
            "notices": _copy_notices(package, root, "CPython", PYTHON_NOTICES),
        },
    }
