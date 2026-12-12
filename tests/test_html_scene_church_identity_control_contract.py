from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_church_identity import (
    HtmlSceneChurchIdentityReferenceError,
    resolve_html_scene_control_church_identity_references,
    resolve_html_scene_control_church_identity_references_for_preview,
)
from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_values import (
    resolve_html_scene_control_values,
)
from chi_rho_studio.media_library import MediaLibrary


def write_scene(
    root: Path,
    controls: list[dict],
) -> Path:
    root.mkdir(parents=True, exist_ok=True)

    entry = root / "index.html"
    entry.write_text(
        "<!doctype html><title>Church Identity control test</title>",
        encoding="utf-8",
    )

    (root / CRS_SCENE_MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "schema": CRS_SCENE_SCHEMA,
                "version": CRS_SCENE_VERSION,
                "uses": [],
                "controls": controls,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return entry


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    scene_root = root / "scene"
    entry = write_scene(
        scene_root,
        [
            {
                "id": "tile_heading",
                "type": "text",
                "label": "Heading",
                "default": "Online",
                "church_identity": True,
            },
            {
                "id": "tile_line",
                "type": "multiline",
                "label": "Line",
                "church_identity": True,
            },
            {
                "id": "tile_notes",
                "type": "markdown",
                "label": "Notes",
                "church_identity": True,
            },
        ],
    )

    manifest = load_html_scene_manifest(scene_root)
    assert manifest is not None

    assert manifest["controls"] == [
        {
            "id": "tile_heading",
            "type": "text",
            "label": "Heading",
            "default": "Online",
            "church_identity": True,
        },
        {
            "id": "tile_line",
            "type": "multiline",
            "label": "Line",
            "church_identity": True,
        },
        {
            "id": "tile_notes",
            "type": "markdown",
            "label": "Notes",
            "church_identity": True,
        },
    ]

    # Stored/effective values remain ordinary raw strings. CID
    # substitution is a separate pure projection step.
    custom_values = {
        "tile_heading": "Welcome to {CID.Name}",
        "tile_line": "Call {CID.Phone} for more information.",
        "tile_notes": "**Visit us:** {CID.Address.1}",
    }

    effective_values = resolve_html_scene_control_values(
        manifest,
        custom_values,
    )
    assert effective_values == custom_values

    assert resolve_html_scene_control_values(
        manifest,
        {},
    ) == {
        "tile_heading": "Online",
        "tile_line": "",
        "tile_notes": "",
    }

    church_identity = {
        "name": "Smalltown Church",
        "phone": "(555) 555-1234",
        "address": (
            "123 Main Street\n"
            "Smalltown, ND 58000"
        ),
    }

    effective_before = copy.deepcopy(
        effective_values
    )

    resolved_values = (
        resolve_html_scene_control_church_identity_references(
            manifest,
            effective_values,
            church_identity,
        )
    )

    assert resolved_values == {
        "tile_heading": "Welcome to Smalltown Church",
        "tile_line": (
            "Call (555) 555-1234 for more information."
        ),
        "tile_notes": "**Visit us:** 123 Main Street",
    }

    # CID projection is pure. The already-effective raw values are untouched.
    assert effective_values == effective_before
    assert custom_values == {
        "tile_heading": "Welcome to {CID.Name}",
        "tile_line": "Call {CID.Phone} for more information.",
        "tile_notes": "**Visit us:** {CID.Address.1}",
    }

    # The existing Media Library scalar-value path needs no special storage
    # format. Raw CID tokens remain the editable persisted values.
    library = MediaLibrary(root / "library")
    media = library.import_html(
        entry,
        "Church Identity Aware Scene",
    )

    assert (
        media["crs_scene_manifest"]["controls"][0]["church_identity"]
        is True
    )

    updated = library.update_html_scene_values(
        media["id"],
        custom_values,
    )
    assert updated["crs_scene_values"] == custom_values

    # Only explicitly opted-in text-like controls are transformed. Groups
    # recurse; non-opted controls and non-string values remain untouched.
    projection_manifest = {
        "controls": [
            {
                "id": "aware_text",
                "type": "text",
                "church_identity": True,
            },
            {
                "id": "literal_text",
                "type": "text",
            },
            {
                "id": "ordinary_note",
                "type": "multiline",
                "church_identity": True,
            },
            {
                "id": "show_item",
                "type": "checkbox",
            },
            {
                "id": "section",
                "type": "group",
                "controls": [
                    {
                        "id": "nested_markdown",
                        "type": "markdown",
                        "church_identity": True,
                    },
                    {
                        "id": "unexpected_value",
                        "type": "text",
                        "church_identity": True,
                    },
                ],
            },
        ],
    }

    projection_values = {
        "aware_text": "{CID.Name}",
        "literal_text": "{CID.Name}",
        "ordinary_note": "No reference here.",
        "show_item": True,
        "nested_markdown": "**Phone:** {CID.Phone}",
        "unexpected_value": 42,
    }
    projection_before = copy.deepcopy(
        projection_values
    )

    projected = (
        resolve_html_scene_control_church_identity_references(
            projection_manifest,
            projection_values,
            church_identity,
        )
    )

    assert projected == {
        "aware_text": "Smalltown Church",
        "literal_text": "{CID.Name}",
        "ordinary_note": "No reference here.",
        "show_item": True,
        "nested_markdown": (
            "**Phone:** (555) 555-1234"
        ),
        "unexpected_value": 42,
    }
    assert projection_values == projection_before

    # A malformed token in a non-opted control remains literal because that
    # control did not grant CRS permission to interpret Church Identity.
    assert (
        resolve_html_scene_control_church_identity_references(
            {
                "controls": [
                    {
                        "id": "literal",
                        "type": "text",
                    }
                ]
            },
            {
                "literal": "{CID.SomethingElse}",
            },
            church_identity,
        )
        == {
            "literal": "{CID.SomethingElse}",
        }
    )

    # Draft Preview is tolerant per control: valid references still resolve,
    # while a failing control retains its raw token and reports an error.
    error_control_ids: list[str] = []
    preview_projection, preview_errors = (
        resolve_html_scene_control_church_identity_references_for_preview(
            {
                "controls": [
                    {
                        "id": "good",
                        "type": "text",
                        "label": "Good",
                        "church_identity": True,
                    },
                    {
                        "id": "stale",
                        "type": "text",
                        "label": "Stale Link",
                        "church_identity": True,
                    },
                ]
            },
            {
                "good": "Welcome to {CID.Name}",
                "stale": "{CID.Link.Website.Missing}",
            },
            church_identity,
            error_control_ids=error_control_ids,
        )
    )

    assert preview_projection == {
        "good": "Welcome to Smalltown Church",
        "stale": "{CID.Link.Website.Missing}",
    }
    assert len(preview_errors) == 1
    assert preview_errors[0].startswith("Stale Link:")
    assert "does not match a saved link" in preview_errors[0]
    assert error_control_ids == ["stale"]

    # Repeatable fields resolve per row without changing saved raw values.
    repeatable_entry = write_scene(
        root / "repeatable-cid",
        [{"type": "group", "label": "Layout", "controls": [
            {"id": "style", "type": "choice", "options": ["Tiles", "Tables"],
             "default": "Tiles"},
        ]}, {
            "id": "methods", "type": "repeatable", "label": "Methods",
            "min_items": 1, "max_items": 4,
            "max_items_by": {"control": "style", "values": {"Tiles": 4, "Tables": 3}},
            "controls": [
                {"id": "details", "type": "multiline", "label": "Details",
                 "church_identity": True,
                 "placeholder": "Try {CID.Name}"},
                {"id": "note", "type": "text", "label": "Note"},
            ],
        }],
    )
    repeatable_manifest = load_html_scene_manifest(repeatable_entry.parent)
    assert repeatable_manifest is not None
    assert repeatable_manifest["controls"][1]["controls"][0]["placeholder"] == "Try {CID.Name}"
    empty_values = resolve_html_scene_control_values(repeatable_manifest, {})
    assert empty_values["style"] == "Tiles"
    assert "Try {CID.Name}" not in repr(empty_values)
    for name, bad_control in [
        ("bad-placeholder", {"id": "note", "type": "text", "placeholder": 5}),
        ("bad-limit", {"id": "rows", "type": "repeatable", "max_items": 4,
                       "max_items_by": {"control": "style", "values": {"Tables": 5}},
                       "controls": [{"id": "note", "type": "text"}]}),
    ]:
        bad_root = root / name
        write_scene(bad_root, [bad_control])
        try:
            load_html_scene_manifest(bad_root)
        except HtmlSceneManifestError:
            pass
        else:
            raise AssertionError(f"Manifest accepted {name}")
    rows = {"style": "Tiles", "methods": [
        {"details": "Hello {CID.Name}", "note": "{CID.Name}"},
        {"details": "{CID.Link.Giving.Missing}", "note": "literal"},
    ]}
    before_rows = copy.deepcopy(rows)
    row_errors: list[str] = []
    row_preview, messages = resolve_html_scene_control_church_identity_references_for_preview(
        repeatable_manifest, rows, church_identity, error_control_ids=row_errors,
    )
    assert row_preview["methods"][0] == {
        "details": "Hello Smalltown Church", "note": "{CID.Name}",
    }
    assert row_preview["methods"][1] == rows["methods"][1]
    assert len(messages) == 1 and messages[0].startswith("Methods 2 / Details:")
    assert row_errors == ["methods[1].details"]
    assert rows == before_rows

    too_many = {"style": "Tables", "methods": [
        {"details": "", "note": ""} for _ in range(4)
    ]}
    _projected, limit_messages = resolve_html_scene_control_church_identity_references_for_preview(
        repeatable_manifest, too_many, church_identity,
    )
    assert len(limit_messages) == 1 and "3 allowed for Tables" in limit_messages[0]
    try:
        resolve_html_scene_control_church_identity_references(
            repeatable_manifest, too_many, church_identity,
        )
    except HtmlSceneChurchIdentityReferenceError as error:
        assert "3 allowed for Tables" in str(error)
    else:
        raise AssertionError("Bake accepted too many table rows")
    try:
        resolve_html_scene_control_church_identity_references(
            repeatable_manifest, rows, church_identity,
        )
    except HtmlSceneChurchIdentityReferenceError as error:
        assert "Methods 2 / Details" in str(error)
    else:
        raise AssertionError("Bake accepted a stale repeatable CID reference")

    # The strict resolver keeps explicit failure semantics for deterministic
    # operations such as the later Bake integration.
    try:
        resolve_html_scene_control_church_identity_references(
            {
                "controls": [
                    {
                        "id": "aware",
                        "type": "text",
                        "church_identity": True,
                    }
                ]
            },
            {
                "aware": "{CID.SomethingElse}",
            },
            church_identity,
        )
    except HtmlSceneChurchIdentityReferenceError:
        pass
    else:
        raise AssertionError(
            "Malformed CID token in an opted-in control was silently accepted."
        )

    try:
        resolve_html_scene_control_church_identity_references(
            {
                "controls": [
                    {
                        "id": "aware",
                        "type": "text",
                        "church_identity": True,
                    }
                ]
            },
            {
                "aware": "{CID.Saying}",
            },
            church_identity,
        )
    except HtmlSceneChurchIdentityReferenceError as error:
        assert "has no value" in str(error)
    else:
        raise AssertionError(
            "Missing Church Identity value became a silent blank."
        )

    # The opt-in property is strictly boolean.
    invalid_root = root / "invalid-type"
    write_scene(
        invalid_root,
        [
            {
                "id": "line",
                "type": "text",
                "church_identity": "yes",
            }
        ],
    )

    try:
        load_html_scene_manifest(invalid_root)
    except HtmlSceneManifestError as error:
        assert "church_identity must be true or false" in str(error)
    else:
        raise AssertionError(
            "Non-boolean church_identity metadata was accepted."
        )

    # Church Identity assistance belongs only to text-like controls.
    invalid_control_root = root / "invalid-control"
    write_scene(
        invalid_control_root,
        [
            {
                "id": "mode",
                "type": "choice",
                "options": ["Online", "In Person"],
                "church_identity": True,
            }
        ],
    )

    try:
        load_html_scene_manifest(invalid_control_root)
    except HtmlSceneManifestError as error:
        assert "unsupported properties: church_identity" in str(error)
    else:
        raise AssertionError(
            "church_identity metadata was accepted on a choice control."
        )


print("CRS HTML Church Identity control contract tests passed.")
