"""Choose Windows packaging after lightweight checks on a branch push."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
BUILD_ROOTS = ("chi_rho_studio/", "cef_custom_html_runtime/", "packaging/",
               "assets/", "locales/", "templates/", "examples/")
BUILD_FILES = {"app.py", "requirements.txt", "version.json",
               "tests/test_cef_portable_runtime.py",
               "tests/test_cef_shared_framebuffer.cpp"}
VALIDATION_FILES = {"packaging/windows_build_changes.py"}
NOTICE_NAME = re.compile(r"^(LICENSE|LICENCE|COPYING|NOTICE|AUTHORS|COPYRIGHT)([.-].*)?$", re.I)
CXX_HEADER = re.compile(r"\A(?:\s*(?://[^\n]*(?:\n|$)|/\*.*?\*/))*\s*", re.S)
HASH_HEADER = re.compile(r"\A(?:[ \t]*\#[^\n]*(?:\n|$)|[ \t]*\n)*")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def build_input(path: str) -> bool:
    file = Path(path)
    if (file.suffix.lower() == ".md" or NOTICE_NAME.fullmatch(file.name)
            or path.startswith("packaging/release_licenses/")
            or path in VALIDATION_FILES):
        return False
    return path in BUILD_FILES or path.startswith(BUILD_ROOTS)


def without_header(path: str, content: bytes) -> bytes:
    """Ignore only leading comments, never comments embedded in code or strings."""
    if Path(path).suffix in {".cpp", ".h"}:
        pattern = CXX_HEADER
    elif Path(path).suffix == ".py" or Path(path).name == "CMakeLists.txt":
        pattern = HASH_HEADER
    else:
        return content
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return content
    header = pattern.match(text).group()
    # C++ line splicing and CMake bracket comments can change where code starts.
    if ("\\" in header or "??/" in header
            or (Path(path).name == "CMakeLists.txt" and re.search(r"#\[=*\[", header))
            or (Path(path).suffix in {".cpp", ".h"}
                and ("__LINE__" in text or "source_location" in text))):
        return content
    # An encoding declaration can change Python's interpretation of its bytes.
    if Path(path).suffix == ".py" and re.search(r"coding\s*[:=]", header):
        return content
    return text[len(header):].encode("utf-8")


def changed_build_inputs(root: Path, before: str, after: str) -> list[str]:
    paths = git(root, "diff", "--name-only", "--no-renames", "-z", before, after).split(b"\0")
    changed = []
    for raw in filter(None, paths):
        path = os.fsdecode(raw)
        if not build_input(path):
            continue
        versions = []
        for ref in (before, after):
            result = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{path}"],
                                    capture_output=True)
            versions.append(result.stdout if result.returncode == 0 else None)
        if None in versions or without_header(path, versions[0]) != without_header(path, versions[1]):
            changed.append(path)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", default=os.environ.get("CRS_BEFORE", ""))
    parser.add_argument("--after", default=os.environ.get("GITHUB_SHA", "HEAD"))
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", "push"))
    args = parser.parse_args()
    if args.event == "workflow_dispatch":
        reasons = ["deliberately requested portable candidate"]
    elif not args.before or set(args.before) == {"0"}:
        reasons = ["new branch has no previous commit to compare"]
    elif subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", args.before + "^{commit}"],
                        capture_output=True).returncode:
        reasons = ["previous commit unavailable; build conservatively"]
    else:
        reasons = changed_build_inputs(ROOT, args.before, args.after)
    build = bool(reasons)
    print("Windows candidate requested" if build else "Release-material checks only")
    for reason in reasons:
        print("  " + reason)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(f"build={str(build).lower()}\n")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write("Windows candidate requested.\n" if build else
                         "Release-material checks only. Existing artifacts retain their original commit and notices.\n")


if __name__ == "__main__":
    main()
