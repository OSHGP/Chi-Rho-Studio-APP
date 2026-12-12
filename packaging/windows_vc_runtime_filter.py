"""Omit the pinned VC++ runtime DLLs after the whole Windows folder is staged.

The accepted 855a3a4 candidate was tested on a clean Windows 11 VM both
without and with the separately installed Microsoft x64 v14 Redistributable.
If a dependency or runner changes, stop instead of silently shipping or
removing a different runtime inventory.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Mapping


EXPECTED_SHA256: dict[str, str] = {
    "_internal/VCRUNTIME140.dll": "052ad6a20d375957e82aa6a3c441ea548d89be0981516ca7eb306e063d5027f4",
    "_internal/VCRUNTIME140_1.dll": "6a99bc0128e0c7d6cbbf615fcc26909565e17d4ca3451b97f8987f9c6acbc6c8",
    "_internal/PySide6/MSVCP140.dll": "f6f1d55bfd64027820ddce48f9cd8cf46d53bfa34047e6acf4ef348d492a05cb",
    "_internal/PySide6/MSVCP140_1.dll": "2be87527c41e1ba8aff48e326e0adcd4743516e0bbcc9304986c726e27de6aca",
    "_internal/PySide6/MSVCP140_2.dll": "6a72ed8a87eae1671640bd1ca98eccb989f1772ae46ab84594e385bf6d4ac4fb",
    "_internal/PySide6/VCRUNTIME140.dll": "a36e0cb185eb89533ed96d4568138f86a1315756a8b2644c5963a8ce23e32101",
    "_internal/PySide6/VCRUNTIME140_1.dll": "302b1e160e858602490a55e32ae2e29ddfc0bec2a188e19550cb655cdaa58f9c",
    "_internal/shiboken6/MSVCP140.dll": "1ba4d7c0a95d375da138a057a57593b33510ad5bda6c5e2686afd68faa5b4231",
    "_internal/shiboken6/VCRUNTIME140.dll": "e7be9112ee9a5b9f44b44bff24cb761cca9b1ed7550b612f77b70edfcf5fdabf",
    "_internal/shiboken6/VCRUNTIME140_1.dll": "f02cd4a862b85a9a3153d27e15e5a213f5df8e3d77004ed2e87b8a7e8873d97c",
}
VC_DLL = re.compile(r"(?:vcruntime140|msvcp140)(?:_\d+)?\.dll", re.IGNORECASE)


def exclude_bundled_vc_runtime(
    package: Path, *, expected_hashes: Mapping[str, str] = EXPECTED_SHA256
) -> tuple[str, ...]:
    if not (package / "_internal").is_dir():
        raise ValueError("Portable _internal folder missing")
    found = {path.relative_to(package).as_posix() for path in package.rglob("*")
             if VC_DLL.fullmatch(path.name)}
    if found != set(expected_hashes):
        raise ValueError("VC++ runtime inventory changed; review before excluding: "
                         + repr(sorted(found ^ set(expected_hashes))))
    # Validate every byte before deleting any member.
    for relative, expected in expected_hashes.items():
        path = package / relative
        if path.is_symlink() or not path.is_file() or \
           hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("VC++ runtime bytes changed; review before excluding: " + relative)
    for relative in expected_hashes:
        (package / relative).unlink()
    return tuple(expected_hashes)
