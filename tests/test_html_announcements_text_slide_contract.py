import json
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    load_html_scene_manifest,
)


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = (
    ROOT
    / "manual-tests"
    / "html-announcements-v1"
)


def _slides_control():
    manifest = load_html_scene_manifest(
        PACKAGE
    )

    return next(
        control
        for control in manifest["controls"]
        if control.get("id") == "slides"
    )


def _children_by_id():
    slides = _slides_control()

    return {
        control["id"]: control
        for control in slides["controls"]
    }


def test_text_slide_manifest_contract():
    children = _children_by_id()

    slide_type = children["type"]

    assert slide_type["options"] == [
        "Text",
        "Image",
    ]
    assert slide_type["default"] == "Text"

    title = children["title"]

    assert title["type"] == "text"
    assert title["default"] == ""
    assert title["visible_when"] == {
        "control": "type",
        "equals": "Text",
    }

    underline = children[
        "title_underline"
    ]

    assert underline["type"] == "checkbox"
    assert underline["default"] is True
    assert underline["visible_when"] == {
        "control": "type",
        "equals": "Text",
    }

    text = children["text"]

    assert text["type"] == "markdown"
    assert text["default"] == ""
    assert text["visible_when"] == {
        "control": "type",
        "equals": "Text",
    }

    alignment = children[
        "body_alignment"
    ]

    assert alignment["type"] == "choice"
    assert alignment["presentation"] == "radio"
    assert alignment["options"] == [
        "Left",
        "Center",
        "Right",
    ]
    assert alignment["default"] == "Center"
    assert alignment["visible_when"] == {
        "control": "type",
        "equals": "Text",
    }


def test_text_and_image_visibility_contract():
    children = _children_by_id()

    assert children[
        "background"
    ]["visible_when"] == {
        "control": "type",
        "equals": "Text",
    }

    assert children[
        "image"
    ]["visible_when"] == {
        "control": "type",
        "equals": "Image",
    }


def test_announcements_renderer_contract():
    html = (
        PACKAGE / "index.html"
    ).read_text()

    # Plain Text and Markdown are now one
    # package-level Text slide type.
    assert 'slide.type || "Text"' in html
    assert 'if (type === "Text")' in html
    assert 'if (type === "Image")' in html

    assert "Plain Text" not in html
    assert 'type === "Markdown"' not in html
    assert "slide.markdown" not in html

    # The Text field is Markdown-capable.
    assert "renderMarkdown(" in html
    assert 'slide.text || ""' in html

    # Body alignment is independent of Title.
    assert "slide.body_alignment" in html
    assert '$("text").style.textAlign' in html

    # Title underline requires both a Title
    # and the per-slide checkbox.
    assert "slide.title_underline !== false" in html
    assert (
        '$("accent").style.display'
        in html
    )

    # Background images are no longer
    # automatically darkened.
    assert 'id="scrim"' not in html
    assert "#scrim" not in html
    assert "with-background" not in html

    # Old separate Markdown output element
    # has also been removed.
    assert 'id="markdown"' not in html
    assert "#markdown" not in html


def test_markdown_escape_contract():
    html = (
        PACKAGE / "index.html"
    ).read_text()

    assert "MARKDOWN_ESCAPE_TOKENS" in html
    assert "protectMarkdownEscapes" in html
    assert "restoreMarkdownEscapes" in html

    # CRS Announcements intentionally supports
    # these package-level escape characters:
    #
    #   \#
    #   \*
    #   \-
    #   1\.
    #   \\
    #
    assert '"#": "\\uE001"' in html
    assert '"*": "\\uE002"' in html
    assert '"-": "\\uE003"' in html
    assert '".": "\\uE004"' in html


def main():
    test_text_slide_manifest_contract()
    test_text_and_image_visibility_contract()
    test_announcements_renderer_contract()
    test_markdown_escape_contract()

    print(
        "CRS HTML Announcements text-slide "
        "contract passed."
    )


if __name__ == "__main__":
    main()
