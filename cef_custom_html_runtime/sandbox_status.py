#!/usr/bin/env python3
"""
Inspect the live CRS CEF helper process family using /proc.

v1.13 matching rule:
- Identify CEF helper processes primarily by /proc/<pid>/exe (and inode when
  the helper path exists), not by argv[0] and not by an arbitrary command-line
  mention of the helper path.
- Then parse Chromium's real command line to report browser/renderer/GPU/
  utility/zygote type and utility subtype.

This avoids the two failure modes seen in the earlier inspector:
- v1.11 was too broad and could match the Python probe/inspector merely because
  their command lines mentioned --helper ./stage/crs_cef_osr_helper.
- v1.12 was too strict because Chromium/CEF may rewrite argv[0], so a real CEF
  subprocess can stop looking like the helper if argv[0] alone is trusted.

This tool is diagnostic only. It does not modify CEF or any process.
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path


def read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except (OSError, PermissionError):
        return b""


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return ""


def parse_status(pid: int) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in read_text(Path(f"/proc/{pid}/status")).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        result[key.strip()] = value.strip()
    return result


def cmdline(pid: int) -> list[str]:
    raw = read_bytes(Path(f"/proc/{pid}/cmdline"))
    return [
        part.decode("utf-8", "replace")
        for part in raw.split(b"\0")
        if part
    ]


def proc_exe(pid: int) -> str:
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except (OSError, PermissionError):
        return ""


def stat_identity(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_dev, st.st_ino)
    except (OSError, PermissionError):
        return None


def proc_exe_identity(pid: int) -> tuple[int, int] | None:
    try:
        st = os.stat(f"/proc/{pid}/exe")
        return (st.st_dev, st.st_ino)
    except (OSError, PermissionError):
        return None


def switch_value(argv: list[str], switch: str) -> str | None:
    """Return a Chromium switch value from normal or rewritten argv forms."""
    prefix = switch + "="

    # Normal Chromium forms: --type=renderer or --type renderer.
    for index, arg in enumerate(argv):
        if arg.startswith(prefix):
            value = arg[len(prefix):].strip()
            return value or None
        if arg == switch and index + 1 < len(argv):
            value = argv[index + 1].strip()
            if value and not value.startswith("--"):
                return value

    # Some process-title rewriting can leave multiple switches inside one argv
    # string. Search every argument as text as a defensive fallback.
    pattern = re.compile(rf"(?:^|\s){re.escape(switch)}(?:=|\s+)([^\s]+)")
    for arg in argv:
        match = pattern.search(arg)
        if match:
            return match.group(1)

    return None


def proc_type(argv: list[str]) -> str:
    return switch_value(argv, "--type") or "browser"


def utility_subtype(argv: list[str]) -> str:
    return switch_value(argv, "--utility-sub-type") or "-"


def has_switch(argv: list[str], switch: str) -> bool:
    """Return True when a Chromium boolean/valueless switch is enabled."""
    false_values = {"0", "false", "no", "off"}
    for arg in argv:
        if arg == switch:
            return True
        if arg.startswith(switch + "="):
            value = arg.split("=", 1)[1].strip().lower()
            return value not in false_values

        # Defensive support for a rewritten process title containing multiple
        # switches in one argv string.
        match = re.search(
            rf"(?:^|\s){re.escape(switch)}(?:=([^\s]+))?(?=\s|$)", arg
        )
        if match:
            value = (match.group(1) or "").strip().lower()
            return not value or value not in false_values
    return False


def executable_matches(
    pid: int,
    needle: str,
    helper_identity: tuple[int, int] | None,
) -> bool:
    """Match the actual executable behind /proc/<pid>/exe.

    Prefer device+inode equality when the supplied helper path exists.  Fall
    back to the executable basename so invocation with only
    'crs_cef_osr_helper' still works.
    """
    if helper_identity is not None:
        pid_identity = proc_exe_identity(pid)
        if pid_identity == helper_identity:
            return True

    exe = proc_exe(pid)
    if not exe:
        return False

    # /proc may append " (deleted)" when a running binary has been replaced.
    if exe.endswith(" (deleted)"):
        exe = exe[:-10]
    return Path(exe).name == needle


def mention_candidates(needle: str, own_pid: int) -> list[tuple[int, str, str]]:
    """Small diagnostic fallback used only when direct executable matching fails."""
    found: list[tuple[int, str, str]] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == own_pid:
            continue
        argv = cmdline(pid)
        if not argv:
            continue
        joined = " ".join(argv)
        if needle not in joined:
            continue
        found.append((pid, proc_exe(pid) or "?", joined))
    return found[:12]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "helper",
        nargs="?",
        default="crs_cef_osr_helper",
        help="helper executable name or path",
    )
    ap.add_argument(
        "--commands",
        action="store_true",
        help="also print each matched /proc command line for diagnostics",
    )
    args = ap.parse_args()

    helper_path = Path(args.helper).expanduser()
    needle = helper_path.name
    helper_identity = stat_identity(helper_path) if helper_path.exists() else None
    rows = []

    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if not executable_matches(pid, needle, helper_identity):
            continue

        argv = cmdline(pid)
        st = parse_status(pid)
        ptype = proc_type(argv)
        rows.append(
            {
                "pid": pid,
                "type": ptype,
                "subtype": utility_subtype(argv) if ptype == "utility" else "-",
                "no_sandbox": has_switch(argv, "--no-sandbox"),
                "seccomp": st.get("Seccomp", "?"),
                "filters": st.get("Seccomp_filters", "?"),
                "nnp": st.get("NoNewPrivs", "?"),
                "nspid": st.get("NSpid", "?"),
                "exe": proc_exe(pid) or "?",
                "cmd": " ".join(argv) if argv else "<empty cmdline>",
            }
        )

    rows.sort(key=lambda r: (r["type"], r["subtype"], r["pid"]))

    if not rows:
        print(f"No live CEF executable found matching: {needle}")
        print("Matched by /proc/<pid>/exe, not by arbitrary command-line text.")
        candidates = mention_candidates(needle, os.getpid())
        if candidates:
            print()
            print("Processes that mention the helper path (diagnostic only):")
            for pid, exe, cmd in candidates:
                print(f"  PID {pid}  EXE={exe}")
                print(f"      CMD={cmd}")
        return 1

    print(
        "PID      TYPE           UTILITY SUBTYPE                              "
        "--no-sandbox  Seccomp  Filters  NoNewPrivs  NSpid"
    )
    print("-" * 142)
    for r in rows:
        print(
            f'{r["pid"]:<8} '
            f'{r["type"][:14]:<14} '
            f'{r["subtype"][:44]:<44} '
            f'{str(r["no_sandbox"]):<13} '
            f'{r["seccomp"]:<8} '
            f'{r["filters"]:<8} '
            f'{r["nnp"]:<11} '
            f'{r["nspid"]}'
        )
        if args.commands:
            print(f'         EXE: {r["exe"]}')
            print(f'         CMD: {r["cmd"]}')

    print()
    print("Interpretation:")
    print("  --no-sandbox=False is required for this test.")
    print("  Seccomp=2 means seccomp filter mode is active for that process.")
    print("  Renderer/utility/GPU policies differ, so fields need not be identical.")
    print("  Browser process itself is not expected to look like a renderer sandbox.")
    print("  Utility subtype is shown only for --type=utility processes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
