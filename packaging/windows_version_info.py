"""Generate and validate Windows version resources for CRS-owned binaries."""
from __future__ import annotations

import base64
from datetime import date
import json
import os
from pathlib import Path
import re
import subprocess


_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-b\.([1-9][0-9]*))?")
PUBLISHER = "OSHGP"


def metadata(version_file: Path) -> dict:
    data = json.loads(version_file.read_text(encoding="utf-8"))
    version = data["version"]
    match = _VERSION.fullmatch(version)
    if not match:
        raise ValueError(f"Unsupported Windows release version: {version}")
    major, minor, patch = map(int, match.groups()[:3])
    beta = int(match[4]) if match[4] else None
    if any(n > 65535 for n in (major, minor, patch)) or (beta is not None and beta >= 65535):
        raise ValueError("Release version exceeds Windows version resource limits")
    if data["channel"] != ("beta" if beta is not None else "stable"):
        raise ValueError("Release version and channel disagree")
    if data["name"] != "Chi Rho Studio":
        raise ValueError("Unexpected application name")
    year = date.fromisoformat(data["build_date"]).year
    # Preserve the existing Beta 2 numbering convention. Reserve 65535
    # for the matching stable version so that it sorts above all its betas.
    numeric = (major, minor, patch, beta if beta is not None else 65535)
    strings = {
        "CompanyName": PUBLISHER,
        "FileDescription": data["name"],
        "FileVersion": version,
        "InternalName": "ChiRhoStudio",
        "LegalCopyright": f"Copyright (c) {year} OSHGP and contributors",
        "OriginalFilename": "ChiRhoStudio.exe",
        "ProductName": data["name"],
        "ProductVersion": version,
        "Comments": "Original CRS application source: MPL 2.0. See licenses and notices.",
    }
    return {"numeric": numeric, "prerelease": beta is not None, "strings": strings}


def render_resource(info: dict) -> str:
    """Render PyInstaller's documented VSVersionInfo input format."""
    entries = ",\n".join(
        f"          StringStruct({name!r}, {value!r})"
        for name, value in info["strings"].items()
    )
    numeric = info["numeric"]
    flags = 0x2 if info["prerelease"] else 0
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={numeric!r},
    prodvers={numeric!r},
    mask=0x3f,
    flags={flags},
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904b0', [
{entries}
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ])
"""


def verify_values(actual: dict, info: dict) -> None:
    expected = dict(info["strings"])
    numeric = ".".join(str(n) for n in info["numeric"])
    expected.update(FileVersionRaw=numeric, ProductVersionRaw=numeric,
                    IsPreRelease=info["prerelease"])
    for name, value in expected.items():
        if actual.get(name) != value:
            raise ValueError(f"Windows executable metadata mismatch for {name}: "
                             f"{actual.get(name)!r} != {value!r}")


def verify_executable(executable: Path, info: dict) -> None:
    """Read back the embedded resource using Windows' FileVersionInfo API."""
    if not executable.is_file():
        raise ValueError("Windows executable missing")
    # Pass the path as data through the environment, not as PowerShell code.
    # Explicit UTF-8 output also works with Windows PowerShell 5.1.
    command = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$v = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($env:CRS_VERSION_CHECK_EXE)
$result = [ordered]@{}
foreach ($field in @('CompanyName', 'FileDescription', 'FileVersion',
    'InternalName', 'LegalCopyright', 'OriginalFilename', 'ProductName',
    'ProductVersion', 'Comments', 'IsPreRelease')) {
    $result[$field] = $v.$field
}
$result['FileVersionRaw'] = @($v.FileMajorPart, $v.FileMinorPart,
    $v.FileBuildPart, $v.FilePrivatePart) -join '.'
$result['ProductVersionRaw'] = @($v.ProductMajorPart, $v.ProductMinorPart,
    $v.ProductBuildPart, $v.ProductPrivatePart) -join '.'
$result | ConvertTo-Json -Compress
"""
    encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        env={**os.environ, "CRS_VERSION_CHECK_EXE": str(executable.resolve())},
        check=True, capture_output=True, encoding="utf-8",
    )
    verify_values(json.loads(result.stdout.lstrip("\ufeff")), info)
