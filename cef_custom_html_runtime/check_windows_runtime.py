"""Candidate-only OSR and Windows sandbox check, without Qt or CRS user data."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import mmap
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

HEADER = struct.Struct("<6I2Q24s")


def renderer_restrictions(pid: int) -> dict:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                          ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.POINTER(wintypes.DWORD)]
    advapi.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    process = kernel.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not process:
        raise ctypes.WinError(ctypes.get_last_error())
    token = wintypes.HANDLE()
    try:
        if not advapi.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        size = wintypes.DWORD()
        advapi.GetTokenInformation(token, 25, None, 0, ctypes.byref(size))
        label = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 25, label, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.c_void_p.from_buffer(label).value
        count = advapi.GetSidSubAuthorityCount(sid)[0]
        integrity = advapi.GetSidSubAuthority(sid, count - 1)[0]
        app_container = wintypes.DWORD()
        if not advapi.GetTokenInformation(token, 29, ctypes.byref(app_container),
                                          ctypes.sizeof(app_container), ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        if integrity > 0x1000 and not app_container.value:
            raise RuntimeError(f"Renderer {pid} has no observed low-integrity/AppContainer restriction")
        return {"pid": pid, "integrity_rid": integrity,
                "app_container": bool(app_container.value)}
    finally:
        if token:
            kernel.CloseHandle(token)
        kernel.CloseHandle(process)


def check_renderers(parent_pid: int) -> list[dict]:
    command = (
        "[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
        "Get-CimInstance Win32_Process -Filter \"Name = 'crs_cef_osr_helper.exe'\" | "
        "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    raw = subprocess.check_output(["powershell", "-NoProfile", "-Command", command],
                                  encoding="utf-8", timeout=20)
    rows = json.loads(raw) if raw.strip() else []
    if isinstance(rows, dict):
        rows = [rows]
    family = {parent_pid}
    while True:
        children = {r["ProcessId"] for r in rows if r["ParentProcessId"] in family}
        if children <= family:
            break
        family.update(children)
    renderers = [r for r in rows if r["ProcessId"] in family and
                 "--type=renderer" in str(r.get("CommandLine") or "")]
    if not renderers:
        raise RuntimeError("No renderer from this helper process family was observed")
    return [renderer_restrictions(r["ProcessId"]) for r in renderers]


def await_pixel(process: subprocess.Popen, frame: Path, expected: bytes) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"CEF exited before rendering: {process.returncode}")
        try:
            with frame.open("rb") as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as view:
                magic, version, width, height, stride, fmt, seq, _stamp, _reserved = HEADER.unpack(view[:64])
                if (magic, version, width, height, stride, fmt) == (
                    0x46535243, 2, 160, 90, 640, 1,
                ) and seq and not seq & 1:
                    offset = 64 + 45 * stride + 80 * 4
                    pixel = view[offset:offset + 4]
                    if pixel == expected and HEADER.unpack(view[:64])[6] == seq:
                        return
        except (OSError, ValueError, struct.error):
            pass
        time.sleep(0.05)
    raise RuntimeError(f"No complete OSR frame with BGRA pixel {expected.hex()}")


def main() -> int:
    # Hosted Windows shells may default to cp1252 even when CEF logs Unicode paths.
    # Preserve diagnostics from the candidate process without hiding test failures.
    sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--local-build", action="store_true")
    parser.add_argument("--no-report", action="store_true",
                        help="Print the result without changing the verified runtime directory")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This runtime check requires Windows")
    runtime = args.runtime.resolve()
    manifest = json.loads((runtime / "runtime-manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files_sha256"].items():
        target = (runtime / name).resolve()
        if not target.is_relative_to(runtime) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Runtime integrity mismatch: {name}")
    with tempfile.TemporaryDirectory(prefix="CRS CEF ") as temp:
        workspace = Path(temp) / "workspace-Δ"
        workspace.mkdir()
        first = workspace / "first.html"
        second = workspace / "second.html"
        first.write_text('<html><body style="background:#12ab34"></body></html>', encoding="utf-8")
        second.write_text('<html><body style="background:#c14265"></body></html>', encoding="utf-8")
        frame = workspace / "frame.bin"
        process = subprocess.Popen([
            str(runtime / "crs_cef_osr_helper.exe"), f"--url={first.as_uri()}",
            f"--frame-file={frame}", f"--root-cache-path={workspace / 'cache'}",
            "--width=160", "--height=90", "--fps=10", "--disable-gpu",
            "--html-package-only", f"--package-root={workspace.as_uri()}",
        ], cwd=runtime, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        output = ""
        try:
            await_pixel(process, frame, bytes.fromhex("34ab12ff"))
            restrictions = check_renderers(process.pid)
            process.stdin.write(f"load-package {workspace.as_uri()} {second.as_uri()}\n")
            process.stdin.flush()
            await_pixel(process, frame, bytes.fromhex("6542c1ff"))
            process.stdin.write("close\n")
            process.stdin.flush()
            output, _ = process.communicate(timeout=15)
            if process.returncode != 0:
                raise RuntimeError(f"CEF shutdown failed ({process.returncode}): {output}")
        finally:
            if process.poll() is None:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               check=False, capture_output=True)
            if not process.stdout.closed:
                output, _ = process.communicate(timeout=10)
            if output:
                print(output)
    environment = "local Windows build" if args.local_build else "hosted"
    report = {"osr_two_documents": "passed", "unicode_workspace": "passed",
              "renderer_restrictions": restrictions, "clean_shutdown": "passed",
              "coverage": f"{environment} software rendering; CRS VM acceptance remains pending"}
    if not args.no_report:
        (runtime / "hosted-check.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
