from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT
    / "chi_rho_studio"
    / "cef_custom_html.py"
).read_text(
    encoding="utf-8"
)

start = source.split(
    "    def _start(self, url: str, package_root_url: str = \"\") -> None:",
    1,
)[1].split(
    "    def _process_started",
    1,
)[0]

assert (
    '"--autoplay-policy=no-user-gesture-required"'
    in start
)

print(
    "CEF HTML audio autoplay contract tests passed."
)
