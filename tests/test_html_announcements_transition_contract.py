from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = (
    ROOT
    / "manual-tests"
    / "html-announcements-v1"
)
MANIFEST_PATH = PACKAGE / "crs-scene.json"
HTML_PATH = PACKAGE / "index.html"


def method_body(source: str, name: str) -> str:
    marker = f"function {name}("
    start = source.index(marker)

    next_function = source.find(
        "\n  function ",
        start + len(marker),
    )

    if next_function < 0:
        return source[start:]

    return source[start:next_function]


def test_transition_manifest_contract() -> None:
    manifest = json.loads(
        MANIFEST_PATH.read_text(encoding="utf-8")
    )

    controls = []

    for control in manifest["controls"]:
        if control.get("type") == "group":
            controls.extend(control.get("controls", []))
        else:
            controls.append(control)

    transition = next(
        control
        for control in controls
        if control.get("id") == "transition"
    )

    assert transition["type"] == "choice"

    assert transition["options"] == [
        "Cut",
        "Fade",
    ]

    assert transition["default"] == "Cut"


def test_transition_renderer_contract() -> None:
    html = HTML_PATH.read_text(encoding="utf-8")

    # This package intentionally offers only the
    # simple Cut and Fade presentation choices.
    assert "HTML_CONTROLLED_TRANSITION" not in html
    assert "SLIDE_PHASE_MS" not in html

    # Fade timing is package-owned and independent
    # from slide display Duration.
    assert (
        "const FADE_PHASE_MS = 250;"
        in html
    )

    assert "let transitionTimer = null;" in html
    assert "let transitionSerial = 0;" in html

    for function_name in (
        "stopSlideTransition",
        "resolvedSlideTransition",
        "scheduleTransitionStep",
        "finishSlideTransition",
        "runSlideTransition",
    ):
        assert (
            f"function {function_name}("
            in html
        )

    resolver = method_body(
        html,
        "resolvedSlideTransition",
    )

    assert '"Cut"' in resolver
    assert '"Fade"' in resolver
    assert '"HTML Controlled"' not in resolver
    assert '"Slide"' not in resolver

    runner = method_body(
        html,
        "runSlideTransition",
    )

    # Cut is immediate.
    assert '"Cut"' in runner
    assert "renderCurrentSlide();" in runner

    # Fade hides the old slide, replaces it while
    # hidden, then reveals the new slide.
    assert 'stage.style.opacity = "0";' in runner
    assert 'stage.style.opacity = "1";' in runner

    # Fade forces style realization before the
    # incoming phase so the animation starts from
    # the intended hidden state.
    assert "void stage.offsetWidth;" in runner
    assert "FADE_PHASE_MS" in runner

    # This basic package does not implement a
    # horizontal Slide transition.
    assert "translateX(" not in runner
    assert "SLIDE_PHASE_MS" not in runner

    advance = method_body(
        html,
        "advanceSlide",
    )

    assert "runSlideTransition();" in advance

    # Normal playback must not schedule the next
    # slide until its transition has completed.
    finish = method_body(
        html,
        "finishSlideTransition",
    )

    assert "scheduleNextSlide();" in finish

    # Fresh CRS scene state interrupts/reset any
    # transient animation before rendering.
    apply_state = method_body(
        html,
        "applySceneState",
    )

    assert "stopSlideTimer();" in apply_state
    assert "stopSlideTransition();" in apply_state

    # Authoring focus remains an immediate render,
    # not a slideshow transition.
    assert (
        "renderSlide(\n"
        "        slides[focusIndex]\n"
        "      );"
        in apply_state
    )


def main() -> None:
    test_transition_manifest_contract()
    test_transition_renderer_contract()

    print(
        "CRS HTML Announcements transition "
        "contract passed."
    )


if __name__ == "__main__":
    main()
