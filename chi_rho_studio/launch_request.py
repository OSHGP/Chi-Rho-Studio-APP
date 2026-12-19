"""Validate the operator launch contract without depending on Qt."""
from __future__ import annotations

import json
import os
from pathlib import Path

MAX_REQUEST_BYTES = 256 * 1024


def plan_argument(argv: list[str]) -> tuple[Path | None, list[str]]:
    """Extract one positional .chirho path; retain unrelated restart arguments."""
    matches = [i for i, arg in enumerate(argv)
               if not arg.startswith("-") and Path(arg).suffix.lower() == ".chirho"]
    if len(matches) > 1:
        raise ValueError("Open one Service Plan at a time.")
    if not matches:
        return None, list(argv)
    index = matches[0]
    return Path(os.path.abspath(argv[index])), argv[:index] + argv[index + 1:]


def encode_request(path: Path | None) -> bytes:
    data = json.dumps({"version": 1, "path": str(path) if path is not None else None},
                      ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"
    if len(data) > MAX_REQUEST_BYTES:
        raise ValueError("Service Plan path is too long.")
    return data


def decode_request(data: bytes) -> Path | None:
    if len(data) > MAX_REQUEST_BYTES or not data.endswith(b"\n"):
        raise ValueError("Invalid launch request.")
    value = json.loads(data)
    if (not isinstance(value, dict) or set(value) != {"version", "path"}
            or type(value["version"]) is not int or value["version"] != 1):
        raise ValueError("Unsupported launch request.")
    path = value["path"]
    if path is None:
        return None
    if not isinstance(path, str) or "\x00" in path:
        raise ValueError("Invalid Service Plan path.")
    result = Path(path)
    if not result.is_absolute() or result.suffix.lower() != ".chirho":
        raise ValueError("Invalid Service Plan path.")
    return result
