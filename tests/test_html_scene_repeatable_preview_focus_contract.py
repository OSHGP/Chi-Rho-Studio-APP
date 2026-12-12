import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault(
    "QT_QPA_PLATFORM",
    "offscreen",
)

from PySide6.QtWidgets import QApplication

from chi_rho_studio.html_scene_manifest import (
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.main_window import (
    _HtmlSceneRepeatableEditor,
)


ROOT = Path(__file__).resolve().parents[1]


class _Translator:
    def tr(
        self,
        _key,
        fallback,
        **kwargs,
    ):
        return str(fallback).format(**kwargs)


def _app():
    return QApplication.instance() or QApplication([])


def _repeatable_control():
    return {
        "id": "slides",
        "type": "repeatable",
        "label": "Slides",
        "item_label": "Slide",
        "min_items": 0,
        "max_items": 10,
        "preview_focus": True,
        "controls": [
            {
                "id": "title",
                "type": "text",
                "label": "Title",
                "default": "",
            }
        ],
    }


def test_repeatable_preview_focus_manifest_contract():
    source = json.loads(
        (
            ROOT
            / "manual-tests"
            / "html-announcements-v1"
            / "crs-scene.json"
        ).read_text()
    )

    repeatable = next(
        control
        for control in source["controls"]
        if control.get("type") == "repeatable"
    )

    repeatable["preview_focus"] = True

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)

        (root / "crs-scene.json").write_text(
            json.dumps(source),
            encoding="utf-8",
        )

        manifest = load_html_scene_manifest(root)

        normalized = next(
            control
            for control in manifest["controls"]
            if control.get("type") == "repeatable"
        )

        assert (
            normalized["preview_focus"]
            is True
        )

        repeatable["preview_focus"] = "yes"

        (root / "crs-scene.json").write_text(
            json.dumps(source),
            encoding="utf-8",
        )

        try:
            load_html_scene_manifest(root)
        except HtmlSceneManifestError:
            pass
        else:
            raise AssertionError(
                "repeatable preview_focus "
                "must reject non-boolean values"
            )


def test_repeatable_preview_focus_is_transient_and_follows_row():
    _app()

    preview_updates = []

    editor = _HtmlSceneRepeatableEditor(
        _repeatable_control(),
        [
            {"title": "One"},
            {"title": "Two"},
            {"title": "Three"},
        ],
        translator=_Translator(),
        changed_callback=lambda: None,
        preview_focus_callback=(
            lambda:
                preview_updates.append(True)
        ),
    )

    assert (
        editor.preview_focus_index()
        is None
    )

    second = editor.rows[1]

    button = second["preview_button"]

    assert (
        button.text()
        == "Show in Preview"
    )
    assert button.isCheckable()
    assert not button.isChecked()

    button.click()

    assert (
        editor.preview_focus_index()
        == 1
    )
    assert button.isChecked()

    assert preview_updates == [True]

    focused_widget = second["widget"]

    assert (
        "palette(highlight)"
        in focused_widget.styleSheet()
    )

    # Authoring focus must never become
    # persistent scene-control data.
    assert editor.values() == [
        {"title": "One"},
        {"title": "Two"},
        {"title": "Three"},
    ]

    # The same row record moves, so focus
    # must follow the slide rather than its
    # former numeric index.
    editor._reorder_item(1, 0)

    assert (
        editor.preview_focus_index()
        == 0
    )

    assert editor.rows[0] is second

    # Clicking the focused row releases it.
    editor.rows[0][
        "preview_button"
    ].click()

    assert (
        editor.preview_focus_index()
        is None
    )

    # Focus again, then remove that row.
    editor.rows[0][
        "preview_button"
    ].click()

    assert (
        editor.preview_focus_index()
        == 0
    )

    focused_widget = (
        editor.rows[0]["widget"]
    )

    editor._remove_item(
        focused_widget
    )

    assert (
        editor.preview_focus_index()
        is None
    )


def test_repeatable_preview_focus_can_be_cleared_quietly():
    preview_updates = []

    editor = _HtmlSceneRepeatableEditor(
        _repeatable_control(),
        [
            {"title": "One"},
            {"title": "Two"},
        ],
        translator=_Translator(),
        changed_callback=lambda: None,
        preview_focus_callback=(
            lambda:
                preview_updates.append(True)
        ),
    )

    second = editor.rows[1]
    second["preview_button"].click()

    assert editor.preview_focus_index() == 1
    assert second["preview_button"].isChecked()
    assert preview_updates == [True]

    focused_widget = second["widget"]

    assert (
        "palette(highlight)"
        in focused_widget.styleSheet()
    )

    editor.clear_preview_focus()

    assert editor.preview_focus_index() is None
    assert not second["preview_button"].isChecked()

    # Clearing because the operator chose Baked
    # must not behave like another authoring click.
    assert preview_updates == [True]

    assert (
        "palette(highlight)"
        not in focused_widget.styleSheet()
    )


def test_baked_view_clears_repeatable_preview_focus_contract():
    source = (
        ROOT
        / "chi_rho_studio"
        / "main_window.py"
    ).read_text()

    assert (
        "def clear_preview_focus("
        in source
    )

    assert (
        "def _clear_scene_repeatable_preview_focus("
        in source
    )

    toggle = source.split(
        "def _draft_view_toggled(",
        1,
    )[1].split(
        "def _restart_scene_preview(",
        1,
    )[0]

    assert (
        "self._clear_scene_repeatable_preview_focus()"
        in toggle
    )

    # Focus is cleared only when Baked really
    # exists; a rejected Baked switch preserves it.
    assert "else:" in toggle
    assert (
        toggle.index(
            "self._baked_preview_media() is None"
        )
        <
        toggle.index(
            "self._clear_scene_repeatable_preview_focus()"
        )
    )


def test_media_details_draft_preview_focus_contract():
    source = (
        ROOT
        / "chi_rho_studio"
        / "main_window.py"
    ).read_text()

    assert '"authoring"' in source
    assert '"repeatable_focus"' in source
    assert "preview_focus_index()" in source

    assert (
        "media.repeatable_show_in_preview"
        in source
    )

    assert "Show in Preview" in source

    authoring_method = source.split(
        "def _schedule_scene_authoring_preview_update",
        1,
    )[1].split(
        "def _schedule_scene_preview_update",
        1,
    )[0]

    assert (
        "if not self.draft_view_check.isChecked():"
        in authoring_method
    )
    assert (
        "self.draft_view_check.setChecked(True)"
        in authoring_method
    )


def test_announcements_opts_into_preview_focus():
    manifest = json.loads(
        (
            ROOT
            / "manual-tests"
            / "html-announcements-v1"
            / "crs-scene.json"
        ).read_text()
    )

    repeatable = next(
        control
        for control in manifest["controls"]
        if control.get("id") == "slides"
    )

    assert (
        repeatable["preview_focus"]
        is True
    )

    html = (
        ROOT
        / "manual-tests"
        / "html-announcements-v1"
        / "index.html"
    ).read_text()

    assert "repeatable_focus" in html
    assert "authoring" in html


def main():
    test_repeatable_preview_focus_manifest_contract()
    test_repeatable_preview_focus_is_transient_and_follows_row()
    test_repeatable_preview_focus_can_be_cleared_quietly()
    test_baked_view_clears_repeatable_preview_focus_contract()
    test_media_details_draft_preview_focus_contract()
    test_announcements_opts_into_preview_focus()

    print(
        "CRS HTML repeatable preview focus "
        "contract passed."
    )


if __name__ == "__main__":
    main()
