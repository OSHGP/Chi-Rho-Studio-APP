"""Read the shared About document without requiring an internet connection."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path


_SECTION = re.compile(
    r"<!-- i18n:(app\.about_[a-z_]+) -->\s*\n(.*?)\n<!-- /i18n -->",
    re.DOTALL,
)


def load_about_markdown(root: Path, tr: Callable[..., str]) -> str:
    """Keep GitHub's English Markdown and localize marked sections in the app."""
    try:
        source = (root / "ABOUT.md").read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        # An incomplete application update must not prevent About from opening.
        return "# Chi Rho Studio\n\n" + tr(
            "app.about_summary",
            "Bible passages, hymns, media, service queues, presentation displays, "
            "and OBS browser output.",
        ) + "\n\n" + tr(
            "app.about_independence",
            "Chi Rho Studio is an independent project. It is not affiliated with, "
            "sponsored by, or endorsed by the OBS Project, eBible.org, or the "
            "OpenLyrics project.",
        )
    return _SECTION.sub(lambda match: tr(match[1], match[2]), source)
