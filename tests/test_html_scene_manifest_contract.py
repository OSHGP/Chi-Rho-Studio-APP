from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_MANIFEST_FILENAME,
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


def write_scene(
    root: Path,
    *,
    manifest: object | None = None,
    raw_manifest: str | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)

    entry = root / "index.html"
    entry.write_text(
        "<!doctype html><title>CRS scene test</title>",
        encoding="utf-8",
    )

    manifest_path = root / CRS_SCENE_MANIFEST_FILENAME

    if raw_manifest is not None:
        manifest_path.write_text(
            raw_manifest,
            encoding="utf-8",
        )
    elif manifest is not None:
        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    return entry


def valid_manifest(
    *,
    uses: list[str] | None = None,
    controls: list | None = None,
) -> dict:
    return {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": list(uses or []),
        "controls": list(controls or []),
    }


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    library = MediaLibrary(root / "library")

    # Ordinary Custom HTML remains ordinary.
    plain_entry = write_scene(root / "plain")
    plain = library.import_html(
        plain_entry,
        "Plain HTML",
    )

    assert plain["kind"] == "html"
    assert "crs_scene_manifest" not in plain

    # Valid root-level CRS manifest.
    crs_entry = write_scene(
        root / "crs",
        manifest=valid_manifest(
            uses=[
                " church.name ",
                "church.logo",
            ],
            controls=[
                {
                    "id": "headline",
                    "type": "text",
                }
            ],
        ),
    )

    crs = library.import_html(
        crs_entry,
        "CRS HTML",
    )

    assert crs["crs_scene_manifest"] == {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": [
            "church.name",
            "church.logo",
        ],
        "controls": [
            {
                "id": "headline",
                "type": "text",
            }
        ],
    }

    # CRS manifest metadata survives a normal Media Library save/reload.
    reloaded_library = MediaLibrary(root / "library")
    reloaded_crs = reloaded_library.get(crs["id"])

    assert reloaded_crs is not None
    assert (
        reloaded_crs["crs_scene_manifest"]
        == crs["crs_scene_manifest"]
    )

    # Unknown capability names remain preserved for later validation.
    future_entry = write_scene(
        root / "future",
        manifest=valid_manifest(
            uses=["future.capability"],
        ),
    )

    future = library.import_html(
        future_entry,
        "Future CRS HTML",
    )

    assert future["crs_scene_manifest"]["uses"] == [
        "future.capability"
    ]

    # Malformed JSON must not silently become plain HTML.
    malformed_entry = write_scene(
        root / "malformed",
        raw_manifest="{ definitely not json",
    )

    try:
        library.import_html(
            malformed_entry,
            "Malformed CRS HTML",
        )
    except MediaLibraryError as error:
        assert CRS_SCENE_MANIFEST_FILENAME in str(error)
    else:
        raise AssertionError(
            "Malformed CRS manifest was accepted."
        )

    # Wrong schema.
    wrong_schema = valid_manifest()
    wrong_schema["schema"] = "something-else"

    wrong_schema_entry = write_scene(
        root / "wrong-schema",
        manifest=wrong_schema,
    )

    try:
        library.import_html(
            wrong_schema_entry,
            "Wrong Schema",
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Unsupported CRS scene schema was accepted."
        )

    # Unsupported version.
    wrong_version = valid_manifest()
    wrong_version["version"] = 2

    wrong_version_entry = write_scene(
        root / "wrong-version",
        manifest=wrong_version,
    )

    try:
        library.import_html(
            wrong_version_entry,
            "Wrong Version",
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Unsupported CRS scene version was accepted."
        )

    # Uses must be unique.
    duplicate_entry = write_scene(
        root / "duplicate-uses",
        manifest=valid_manifest(
            uses=[
                "church.name",
                "church.name",
            ],
        ),
    )

    try:
        library.import_html(
            duplicate_entry,
            "Duplicate Uses",
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Duplicate manifest uses were accepted."
        )

    # Controls must at least be an array in Checkpoint 2A.
    bad_controls = valid_manifest()
    bad_controls["controls"] = {}

    bad_controls_entry = write_scene(
        root / "bad-controls",
        manifest=bad_controls,
    )

    try:
        library.import_html(
            bad_controls_entry,
            "Bad Controls",
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Non-array controls were accepted."
        )

    # CRS -> plain relink removes stale manifest metadata.
    relinked_plain = library.relink(
        crs["id"],
        plain_entry,
    )

    assert "crs_scene_manifest" not in relinked_plain

    # Plain -> CRS relink adds current manifest metadata.
    relinked_crs = library.relink(
        plain["id"],
        crs_entry,
    )

    assert relinked_crs["crs_scene_manifest"]["uses"] == [
        "church.name",
        "church.logo",
    ]

    # Actual packaged tree wins over stale record metadata.
    restored_plain = library.import_packaged_html(
        plain_entry,
        metadata={
            "title": "Packaged Plain",
            "crs_scene_manifest": valid_manifest(
                uses=["should.not.survive"],
            ),
        },
        preferred_id="packaged-plain",
        title="Packaged Plain",
    )

    assert "crs_scene_manifest" not in restored_plain

    restored_crs = library.import_packaged_html(
        crs_entry,
        metadata={
            "title": "Packaged CRS",
            "crs_scene_manifest": valid_manifest(
                uses=["wrong.metadata"],
            ),
        },
        preferred_id="packaged-crs",
        title="Packaged CRS",
    )

    assert restored_crs["crs_scene_manifest"]["uses"] == [
        "church.name",
        "church.logo",
    ]


print("CRS HTML scene manifest contract tests passed.")
