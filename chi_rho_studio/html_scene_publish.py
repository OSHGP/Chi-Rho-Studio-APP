from __future__ import annotations

import tempfile
from pathlib import Path

from .html_scene_artifact import (
    HtmlSceneArtifactError,
    build_html_scene_bake_signature,
    build_html_scene_baked_tree,
)
from .html_scene_bake import (
    HtmlSceneBakeError,
    assemble_html_scene_bake,
    normalize_html_scene_bake,
)
from .media_library import MediaLibrary, MediaLibraryError


def _managed_html_source_root(
    media_library: MediaLibrary,
    media_record: dict,
) -> Path:
    """Resolve one Media Library HTML root without escaping its workspace."""

    source = media_record.get("source")
    if (
        not isinstance(source, dict)
        or source.get("type") != "local_html"
    ):
        raise MediaLibraryError(
            "CRS scene Bake requires managed local HTML media"
        )

    relative_root = str(source.get("root", "")).strip()
    if not relative_root:
        raise MediaLibraryError(
            "CRS HTML source media is missing its managed root"
        )

    source_root = (
        media_library.root / relative_root
    ).resolve()

    try:
        source_root.relative_to(media_library.root)
    except ValueError as error:
        raise MediaLibraryError(
            "CRS HTML source root escapes the Media library"
        ) from error

    if not source_root.is_dir():
        raise MediaLibraryError(
            "CRS HTML source tree could not be found"
        )

    return source_root


HTML_SCENE_BAKE_STATUS_UNBAKED = "unbaked"
HTML_SCENE_BAKE_STATUS_CURRENT = "current"
HTML_SCENE_BAKE_STATUS_STALE = "stale"


def html_scene_bake_status(
    media_library: MediaLibrary,
    media_id: str,
    *,
    user_assets_dir: Path,
    church_identity: dict | None = None,
    effective_theme: dict | None = None,
    media_theme: dict | None = None,
    theme_profiles: dict | None = None,
) -> str:
    """Classify one editable CRS scene against its published Bake."""

    logical = media_library.editable_source_for(
        str(media_id).strip()
    )
    if logical is None:
        raise MediaLibraryError(
            "CRS HTML source media was not found"
        )

    if (
        logical.get("kind") != "html"
        or not isinstance(
            logical.get("crs_scene_manifest"),
            dict,
        )
    ):
        raise MediaLibraryError(
            "Media item is not an editable CRS HTML scene"
        )

    baked_id = str(
        logical.get(
            "crs_scene_baked_media_id",
            "",
        )
    ).strip()

    if not baked_id:
        return HTML_SCENE_BAKE_STATUS_UNBAKED

    baked = media_library.get(baked_id)
    if (
        baked is None
        or baked.get("kind") != "html"
        or not isinstance(
            baked.get("crs_scene_bake"),
            dict,
        )
    ):
        # A source that still owns a published-Bake link is not unbaked.
        # Its expected presentation artifact is broken and requires Re-Bake.
        return HTML_SCENE_BAKE_STATUS_STALE

    try:
        snapshot = assemble_html_scene_bake(
            logical,
            church_identity=church_identity,
            effective_theme=effective_theme,
            media_theme=media_theme,
            theme_profiles=theme_profiles,
        )
        source_root = _managed_html_source_root(
            media_library,
            logical,
        )
        current_signature = build_html_scene_bake_signature(
            source_root,
            snapshot,
            user_assets_dir=Path(user_assets_dir),
        )
        published_signature = normalize_html_scene_bake(
            baked["crs_scene_bake"]
        )
    except (
        HtmlSceneBakeError,
        HtmlSceneArtifactError,
        MediaLibraryError,
    ):
        return HTML_SCENE_BAKE_STATUS_STALE

    return (
        HTML_SCENE_BAKE_STATUS_CURRENT
        if current_signature == published_signature
        else HTML_SCENE_BAKE_STATUS_STALE
    )


def bake_html_scene_media(
    media_library: MediaLibrary,
    source_media_id: str,
    *,
    user_assets_dir: Path,
    church_identity: dict | None = None,
    effective_theme: dict | None = None,
    media_theme: dict | None = None,
    theme_profiles: dict | None = None,
) -> dict:
    """Bake and publish one editable CRS HTML Media scene.

    This is the orchestration boundary between the established Bake layers:

    1. Assemble a reproducible snapshot from editable Media state.
    2. Build an independent ordinary HTML artifact tree.
    3. Publish that artifact to the source scene's stable baked Media item.

    Temporary construction files are removed before this function returns.
    """

    source_media_id = str(source_media_id).strip()
    source_media = media_library.get(source_media_id)

    if source_media is None:
        raise MediaLibraryError(
            "CRS HTML source media was not found"
        )

    snapshot = assemble_html_scene_bake(
        source_media,
        church_identity=church_identity,
        effective_theme=effective_theme,
        media_theme=media_theme,
        theme_profiles=theme_profiles,
    )

    source_root = _managed_html_source_root(
        media_library,
        source_media,
    )

    with tempfile.TemporaryDirectory(
        prefix="chi-rho-html-bake-"
    ) as temporary:
        artifact_root = (
            Path(temporary) / "artifact"
        )

        portable_snapshot = build_html_scene_baked_tree(
            source_root,
            snapshot,
            user_assets_dir=Path(user_assets_dir),
            artifact_root=artifact_root,
        )

        return media_library.publish_html_scene_bake(
            source_media_id,
            artifact_root,
            portable_snapshot,
        )
