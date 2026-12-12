import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def class_source(name: str) -> str:
    tree = ast.parse(SOURCE)

    node = next(
        item
        for item in tree.body
        if isinstance(item, ast.ClassDef)
        and item.name == name
    )

    lines = SOURCE.splitlines()

    return "\n".join(
        lines[
            node.lineno - 1:
            node.end_lineno
        ]
    )


presentation = class_source(
    "PresentationAppearanceEditor"
)

settings = class_source(
    "SettingsDialog"
)

main = class_source(
    "MainWindow"
)


# Presentation has its own Details resolver.
assert (
    "def _presentation_appearance_with_background_visual_defaults("
    in SOURCE
)

resolver_start = SOURCE.index(
    "def _presentation_appearance_with_background_visual_defaults("
)
resolver_end = SOURCE.index(
    "\n\nclass ",
    resolver_start,
)
resolver = SOURCE[
    resolver_start:resolver_end
]

assert '"background_mode"' in resolver
assert '"fixed"' in resolver
assert '"background_source"' in resolver
assert '"component"' in resolver
assert '"visual_defaults"' in resolver
assert (
    "BACKGROUND_VISUAL_DEFAULT_STYLE_KEYS.items()"
    in resolver
)


# Presentation no longer exposes duplicate motion/intensity.
refresh_start = presentation.index(
    "    def _refresh_controls("
)
refresh_end = presentation.index(
    "\n    def ",
    refresh_start + 8,
)
refresh = presentation[
    refresh_start:refresh_end
]

assert (
    "self.background_motion_group.setVisible(\n"
    "            False"
    in refresh
)

assert (
    "self.background_intensity_slider.setVisible(\n"
    "            False"
    in refresh
)

assert (
    "self.intensity_label.setVisible(False)"
    in refresh
)


# Presentation still owns text dimming for Fixed packaged Backgrounds.
assert "automatic_dimming" in refresh
assert (
    "self.background_text_group.setVisible("
    in refresh
)
assert (
    "self.background_auto_dim_check.setEnabled("
    in refresh
)


# Presentation values resolve the selected Fixed Background's Details.
values_start = presentation.index(
    "    def values("
)
values_end = presentation.find(
    "\n    def ",
    values_start + 8,
)
values = (
    presentation[values_start:]
    if values_end < 0
    else presentation[
        values_start:values_end
    ]
)

assert (
    "_presentation_appearance_with_background_visual_defaults("
    in values
)


# Appearance preview uses the same resolved ownership.
preview_start = settings.index(
    "    def _apply_presentation_preview_appearance("
)
preview_end = settings.index(
    "\n    def ",
    preview_start + 8,
)
preview = settings[
    preview_start:preview_end
]

assert (
    "_presentation_appearance_with_background_visual_defaults("
    in preview
)


# Real Presentation output resolves current Details too.
apply_start = main.index(
    "    def _apply_output_settings("
)
apply_end = main.index(
    "\n    def ",
    apply_start + 8,
)
apply_output = main[
    apply_start:apply_end
]

assert (
    "self.presentation_appearance = (\n"
    "            _presentation_appearance_with_background_visual_defaults("
    in apply_output
)


print(
    "Presentation Background Details ownership "
    "contract passed."
)
