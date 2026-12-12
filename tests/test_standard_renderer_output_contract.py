"""Preserve Presentation Idle centering and embedded transition ownership."""
from pathlib import Path
import unittest


class StandardRendererOutputTests(unittest.TestCase):
    def test_presentation_transparent_blank_idle_keeps_centered_flex_layout(self):
        project_root = Path(__file__).resolve().parents[1]
        source = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
        selector = "body.presentation.transparent-active.presentation-blank-idle .idle-view"
        start = source.index(selector)
        block = source[start:source.index("}", start) + 1]
        assert "display: flex !important;" in block
        assert "flex-direction: column;" in block
        assert "justify-content: center;" in block
        assert "align-items: center;" in block
        assert "display: block" not in block

    def test_embedded_output_has_single_transition_owner(self):
        project_root = Path(__file__).resolve().parents[1]
        source = (project_root / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
        assert "body.embedded-output .design-layer" in source
        assert "body.embedded-output .background-dim-layer" in source
        assert "body.embedded-output .content-window" in source
        embedded_css = source[source.index("body.embedded-output .design-layer"):source.index("/* Theme palettes own card", source.index("body.embedded-output .design-layer"))]
        assert "transition: none !important;" in embedded_css
        assert "animation: none" not in embedded_css
        assert "animation-play-state: paused" not in embedded_css


if __name__ == "__main__":
    unittest.main()
