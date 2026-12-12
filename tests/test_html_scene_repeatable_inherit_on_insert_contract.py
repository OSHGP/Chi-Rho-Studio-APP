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


def _control():
    return {
        "id": "slides",
        "type": "repeatable",
        "label": "Slides",
        "item_label": "Slide",
        "min_items": 0,
        "max_items": 10,
        "inherit_on_insert": [
            "type"
        ],
        "controls": [
            {
                "id": "enabled",
                "type": "checkbox",
                "label": "Enabled",
                "default": True,
            },
            {
                "id": "type",
                "type": "choice",
                "label": "Type",
                "options": [
                    "Plain Text",
                    "Markdown",
                    "Image",
                ],
                "default": "Plain Text",
            },
            {
                "id": "title",
                "type": "text",
                "label": "Title",
                "default": "",
            },
            {
                "id": "override_duration",
                "type": "checkbox",
                "label": "Override Duration",
                "default": False,
            },
        ],
    }


def test_manifest_contract():
    source = json.loads(
        (
            ROOT
            / "manual-tests"
            / "html-announcements-v1"
            / "crs-scene.json"
        ).read_text()
    )

    slides = next(
        control
        for control in source["controls"]
        if control.get("id") == "slides"
    )

    slides["inherit_on_insert"] = [
        "type"
    ]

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
            if control.get("id") == "slides"
        )

        assert normalized[
            "inherit_on_insert"
        ] == ["type"]

        slides["inherit_on_insert"] = [
            "does_not_exist"
        ]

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
                "inherit_on_insert must reject "
                "unknown repeatable child IDs"
            )

        slides["inherit_on_insert"] = "type"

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
                "inherit_on_insert must be an array"
            )


def test_insert_inherits_only_declared_fields():
    _app()

    editor = _HtmlSceneRepeatableEditor(
        _control(),
        [
            {
                "enabled": True,
                "type": "Markdown",
                "title": "Original text",
                "override_duration": True,
            },
            {
                "enabled": True,
                "type": "Image",
                "title": "",
                "override_duration": False,
            },
        ],
        translator=_Translator(),
        changed_callback=lambda: None,
    )

    source_widget = (
        editor.rows[0]["widget"]
    )

    editor._insert_after(
        source_widget
    )

    values = editor.values()

    assert len(values) == 3

    inserted = values[1]

    assert (
        inserted["type"]
        == "Markdown"
    )

    # Everything not explicitly inherited
    # must come from normal row defaults.
    assert inserted["enabled"] is True
    assert inserted["title"] == ""
    assert (
        inserted["override_duration"]
        is False
    )

    # Existing following row remains unchanged.
    assert values[2]["type"] == "Image"


def test_announcements_declares_type_inheritance():
    manifest = json.loads(
        (
            ROOT
            / "manual-tests"
            / "html-announcements-v1"
            / "crs-scene.json"
        ).read_text()
    )

    slides = next(
        control
        for control in manifest["controls"]
        if control.get("id") == "slides"
    )

    assert slides[
        "inherit_on_insert"
    ] == ["type"]


def main():
    test_manifest_contract()
    test_insert_inherits_only_declared_fields()
    test_announcements_declares_type_inheritance()

    print(
        "CRS HTML repeatable inherit-on-insert "
        "contract passed."
    )


if __name__ == "__main__":
    main()
