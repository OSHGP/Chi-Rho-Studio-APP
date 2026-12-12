"""Derive the portable Windows sidecar from the verified CEF 151 build."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil


SIDECAR = "cef_custom_html_runtime/stage-windows"
MANIFEST = "runtime-manifest.json"
HOSTED_CHECK = "hosted-check.json"
OMITTED_SDK_DLLS = {
    "d3dcompiler_47.dll": "a05f99734f7c4822fefc12b367af21fd0976ed6608752fb1e1e80b6ece7ecbbb",
    "dxil.dll": "0850398076e9e30cd9ac28fc7d56a7d350ea755b0f3b6b2fc8f35a930888c845",
}
DAWN_DXC = {
    "sha256": "b38c27a078e3479324a63c306610cdd443504ab4a84a876976cd489c38965089",
    "file_version": "1.9.2602.0",
    "identity": "Google Dawn custom DirectX Compiler build",
    "source_commit": "02e491eb019766b866bcf09c427365713353841b",
}
DAWN_DXC_NAME = "dxcompiler.dll"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def file_hashes(root: Path) -> dict[str, str]:
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Linked path in Windows payload: {path.relative_to(root)}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = digest(path)
    return files


def _write_manifest(stage: Path, manifest: dict) -> None:
    (stage / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def stage_portable_runtime(runtime: Path, stage: Path, manifest: dict) -> dict:
    """Copy retained files after checking the complete upstream runtime output."""
    if runtime.resolve() == stage.resolve() or stage.resolve().is_relative_to(runtime.resolve()):
        raise ValueError("Portable sidecar must be separate from the input CEF runtime")
    actual = file_hashes(runtime)
    source_manifest_hash = actual.pop(MANIFEST)
    actual.pop(HOSTED_CHECK, None)  # A standalone result belongs to its original payload.
    if actual != manifest["files_sha256"]:
        raise ValueError("Input CEF runtime inventory or hashes changed")
    pinned = {**OMITTED_SDK_DLLS, DAWN_DXC_NAME: DAWN_DXC["sha256"]}
    if any(actual.get(name) != expected for name, expected in pinned.items()):
        raise ValueError("Pinned input CEF DirectX binaries changed")

    def skip_input_files(directory: str, names: list[str]) -> set[str]:
        if Path(directory) != runtime:
            return set()
        return set(names) & {MANIFEST, HOSTED_CHECK, *OMITTED_SDK_DLLS}

    shutil.copytree(runtime, stage, ignore=skip_input_files)
    manifest = {**manifest, "files_sha256": {
        name: sha for name, sha in actual.items() if name not in OMITTED_SDK_DLLS
    }}
    manifest["directx_payload"] = {
        "input_runtime_manifest_sha256": source_manifest_hash,
        "omitted_microsoft_sdk_dlls": OMITTED_SDK_DLLS,
        "retained_dawn_dxc": {"file": DAWN_DXC_NAME, **DAWN_DXC},
    }
    _write_manifest(stage, manifest)
    return manifest["directx_payload"]


def record_hosted_check(stage: Path) -> None:
    manifest = json.loads((stage / MANIFEST).read_text(encoding="utf-8"))
    manifest["files_sha256"][HOSTED_CHECK] = digest(stage / HOSTED_CHECK)
    _write_manifest(stage, manifest)


def _reject_omitted_members(files: dict[str, str]) -> None:
    excluded_hashes = set(OMITTED_SDK_DLLS.values())
    for member, sha in files.items():
        if Path(member).name.rstrip(" .").casefold() in OMITTED_SDK_DLLS or sha in excluded_hashes:
            raise ValueError(f"Excluded Microsoft DirectX DLL found in portable package: {member}")


def verify_source_sidecar(stage: Path, staged: dict[str, str], *, require_hosted_check=False) -> dict:
    """Verify the staged file inventory and the Windows DirectX exclusion policy."""
    _reject_omitted_members(staged)
    if MANIFEST not in staged:
        raise ValueError("Portable CEF runtime manifest missing")
    actual = {name: sha for name, sha in staged.items() if name != MANIFEST}
    manifest = json.loads((stage / MANIFEST).read_text(encoding="utf-8"))
    if actual != manifest["files_sha256"] or require_hosted_check and HOSTED_CHECK not in actual:
        raise ValueError("Portable CEF inventory or hosted check does not match the manifest")
    if actual.get(DAWN_DXC_NAME) != DAWN_DXC["sha256"]:
        raise ValueError("Pinned Dawn dxcompiler.dll missing or changed")
    payload = manifest["directx_payload"]
    if (payload["omitted_microsoft_sdk_dlls"] != OMITTED_SDK_DLLS or
            payload["retained_dawn_dxc"] != {"file": DAWN_DXC_NAME, **DAWN_DXC}):
        raise ValueError("Portable CEF DirectX provenance does not match the payload policy")
    return payload


def verify_portable_runtime(package: Path, files: dict[str, str]) -> dict:
    """Check the complete staged package before the builder exposes it for upload."""
    _reject_omitted_members(files)
    prefix = SIDECAR + "/"
    staged = {name[len(prefix):]: sha for name, sha in files.items() if name.startswith(prefix)}
    return verify_source_sidecar(package / SIDECAR, staged, require_hosted_check=True)
