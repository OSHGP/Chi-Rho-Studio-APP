from __future__ import annotations

import math
import re
from urllib.parse import unquote
from pathlib import PurePosixPath

from .html_scene_contrast import contrast_image_values, normalize_image_contrast

from .html_scene_church_identity import (
    HtmlSceneChurchIdentityReferenceError,
    resolve_html_scene_control_church_identity_references,
)
from .html_scene_manifest import (
    CRS_SCENE_SUPPORTED_USES,
    partition_html_scene_uses,
    resolve_html_scene_church_uses,
    resolve_html_scene_theme_uses,
    resolve_html_scene_theme_overrides,
)
from .html_scene_state import (
    HtmlSceneStateError,
    normalize_html_scene_theme_overrides,
)
from .html_scene_values import (
    HtmlSceneValueError,
    resolve_html_scene_control_values,
)


CRS_SCENE_BAKE_SCHEMA = "chi-rho-studio.scene-bake"
CRS_SCENE_BAKE_VERSION = 1
CRS_SCENE_BAKE_ASSET_USES = frozenset({"church.logo"})

_SHA256_PATTERN = re.compile(r"^[0-9A-Fa-f]{64}$")
_CONTROL_ID_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9._-]{0,63}$"
)
_SCENE_IMAGE_ASSET_PATTERN = re.compile(
    r"^scene\.image\.([0-9a-f]{64})$"
)
_SCENE_AUDIO_ASSET_PATTERN = re.compile(
    r"^scene\.audio\.([0-9a-f]{64})$"
)


class HtmlSceneBakeError(ValueError):
    """Raised when a CRS HTML scene Bake snapshot is invalid."""


def _entry_point(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HtmlSceneBakeError(
            "Bake source entry_point must be a non-empty string."
        )

    text = value.strip().replace("\\", "/")
    path = PurePosixPath(text)

    if (
        path.is_absolute()
        or ".." in path.parts
        or (
            path.parts
            and ":" in path.parts[0]
        )
    ):
        raise HtmlSceneBakeError(
            "Bake source entry_point must be a portable relative path."
        )

    normalized = path.as_posix()
    if normalized in {"", "."}:
        raise HtmlSceneBakeError(
            "Bake source entry_point must identify an HTML file."
        )

    if path.suffix.casefold() not in {".html", ".htm"}:
        raise HtmlSceneBakeError(
            "Bake source entry_point must identify an HTML or HTM file."
        )

    return normalized


def _checksum(value: object) -> str:
    if (
        not isinstance(value, str)
        or not _SHA256_PATTERN.fullmatch(value.strip())
    ):
        raise HtmlSceneBakeError(
            "Bake source package_checksum_sha256 must be a SHA-256 hex digest."
        )

    return value.strip().lower()


def _asset_package_path(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HtmlSceneBakeError(
            "Bake asset package_path must be a non-empty string."
        )

    text = value.strip().replace("\\", "/")
    path = PurePosixPath(text)

    if (
        path.is_absolute()
        or ".." in path.parts
        or (
            path.parts
            and ":" in path.parts[0]
        )
        or path.as_posix() in {"", "."}
    ):
        raise HtmlSceneBakeError(
            "Bake asset package_path must be a portable relative path."
        )

    return path.as_posix()


def _asset_checksum(value: object) -> str:
    if (
        not isinstance(value, str)
        or not _SHA256_PATTERN.fullmatch(value.strip())
    ):
        raise HtmlSceneBakeError(
            "Bake asset checksum_sha256 must be a SHA-256 hex digest."
        )

    return value.strip().lower()


def _asset_mime_type(value: object) -> str:
    text = str(value or "").strip().casefold()
    if not (
        text.startswith("image/")
        or text.startswith("audio/")
    ):
        raise HtmlSceneBakeError(
            "Bake asset mime_type must identify "
            "an image or audio type."
        )
    return text


def _control_references_asset_path(
    value: object,
    asset_path: str,
) -> bool:
    """Return whether a resolved control tree references one asset path."""

    if isinstance(value, str):
        return value == asset_path

    if isinstance(value, list):
        return any(
            _control_references_asset_path(
                item,
                asset_path,
            )
            for item in value
        )

    if isinstance(value, dict):
        return any(
            _control_references_asset_path(
                item,
                asset_path,
            )
            for item in value.values()
        )

    return False


def _control_value(control_id: str, value: object):
    if isinstance(value, (str, bool)):
        return value

    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    ):
        return value

    if isinstance(value, list):
        normalized_rows: list[dict[str, object]] = []

        for index, row in enumerate(value):
            if not isinstance(row, dict):
                raise HtmlSceneBakeError(
                    f"Bake repeatable control {control_id} "
                    f"item {index + 1} must be an object."
                )

            normalized_row: dict[str, object] = {}

            for raw_id, raw_value in row.items():
                if (
                    not isinstance(raw_id, str)
                    or not _CONTROL_ID_PATTERN.fullmatch(raw_id)
                ):
                    raise HtmlSceneBakeError(
                        f"Bake repeatable control {control_id} "
                        "contains an invalid child ID."
                    )

                if isinstance(raw_value, (str, bool)):
                    normalized_row[raw_id] = raw_value
                    continue

                if (
                    isinstance(raw_value, (int, float))
                    and not isinstance(raw_value, bool)
                    and math.isfinite(float(raw_value))
                ):
                    normalized_row[raw_id] = raw_value
                    continue

                raise HtmlSceneBakeError(
                    f"Bake repeatable control {control_id} "
                    f"child {raw_id} must contain a JSON scalar "
                    "supported by the CRS scene-control contract."
                )

            normalized_rows.append(
                normalized_row
            )

        return normalized_rows

    raise HtmlSceneBakeError(
        f"Bake control {control_id} must contain a JSON scalar "
        "or repeatable array supported by the CRS "
        "scene-control contract."
    )


def assemble_html_scene_bake(
    media_record: dict,
    *,
    church_identity: dict | None = None,
    effective_theme: dict | None = None,
    media_theme: dict | None = None,
    theme_profiles: dict | None = None,
) -> dict:
    """Purely assemble one reproducible Media-artifact Bake snapshot.

    The caller supplies the already-selected effective Theme. For HTML Media,
    the UI/runtime caller will later provide the Theme assigned to the
    ``announcement`` scene role.
    """

    if not isinstance(media_record, dict):
        raise HtmlSceneBakeError(
            "Bake requires an HTML Media record."
        )

    if str(media_record.get("kind", "")).casefold() != "html":
        raise HtmlSceneBakeError(
            "Bake applies only to HTML Media."
        )

    manifest = media_record.get("crs_scene_manifest")
    if not isinstance(manifest, dict):
        raise HtmlSceneBakeError(
            "HTML Media does not declare a CRS scene manifest."
        )

    supported_uses, unsupported_uses = partition_html_scene_uses(
        manifest
    )
    if unsupported_uses:
        names = ", ".join(sorted(set(unsupported_uses)))
        raise HtmlSceneBakeError(
            f"HTML scene declares unsupported Bake capabilities: {names}"
        )

    try:
        controls = resolve_html_scene_control_values(
            manifest,
            media_record.get("crs_scene_values"),
        )
    except HtmlSceneValueError as error:
        raise HtmlSceneBakeError(
            f"Bake could not resolve scene controls: {error}"
        ) from error

    try:
        controls = (
            resolve_html_scene_control_church_identity_references(
                manifest,
                controls,
                church_identity,
            )
        )
    except HtmlSceneChurchIdentityReferenceError as error:
        raise HtmlSceneBakeError(
            "Bake could not resolve Church Identity references: "
            f"{error}"
        ) from error

    resolved_uses: dict[str, str] = {}
    resolved_uses.update(
        resolve_html_scene_church_uses(
            manifest,
            church_identity,
        )
    )
    resolved_uses.update(
        resolve_html_scene_theme_uses(
            manifest,
            effective_theme,
        )
    )

    missing_uses = [
        use_name
        for use_name in supported_uses
        if use_name not in resolved_uses
    ]
    if missing_uses:
        names = ", ".join(dict.fromkeys(missing_uses))
        raise HtmlSceneBakeError(
            f"HTML scene is missing required Bake values: {names}"
        )

    source = media_record.get("source")
    if not isinstance(source, dict):
        raise HtmlSceneBakeError(
            "HTML Media is missing its source information."
        )

    try:
        image_contrast = {url: None for url in contrast_image_values(manifest, controls)}
        for url in image_contrast:
            parts = PurePosixPath(unquote(url)).parts
            if len(parts) != 5 or parts[3] != str(media_record.get("id", "")):
                raise ValueError("Image contrast asset belongs to another Media item.")
    except ValueError as error:
        raise HtmlSceneBakeError(str(error)) from error
    return build_html_scene_bake_snapshot(
        image_contrast=image_contrast,
        package_checksum_sha256=str(
            media_record.get("package_checksum_sha256", "")
        ),
        entry_point=str(source.get("entry_point", "")),
        controls=controls,
        resolved_uses=resolved_uses,
        resolved_theme_overrides=resolve_html_scene_theme_overrides(
            manifest,
            controls,
            media_theme=(
                media_theme if isinstance(media_theme, dict)
                else effective_theme
            ),
            theme_profiles=theme_profiles,
        ),
    )


def normalize_html_scene_bake(value: object) -> dict:
    """Validate and canonicalize one Media-artifact Bake snapshot."""

    if not isinstance(value, dict):
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake snapshot must be an object."
        )

    allowed_top_level = {
        "schema",
        "version",
        "source",
        "controls",
        "resolved_uses",
        "resolved_theme_overrides",
        "image_contrast",
        "assets",
    }
    unknown_top_level = set(value) - allowed_top_level
    if unknown_top_level:
        names = ", ".join(sorted(str(key) for key in unknown_top_level))
        raise HtmlSceneBakeError(
            f"Unsupported CRS HTML scene Bake properties: {names}"
        )

    if value.get("schema") != CRS_SCENE_BAKE_SCHEMA:
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake snapshot has an unsupported schema."
        )

    version = value.get("version")
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != CRS_SCENE_BAKE_VERSION
    ):
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake snapshot has an unsupported version."
        )

    source = value.get("source")
    if not isinstance(source, dict):
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake source must be an object."
        )

    allowed_source = {
        "package_checksum_sha256",
        "entry_point",
    }
    unknown_source = set(source) - allowed_source
    if unknown_source:
        names = ", ".join(sorted(str(key) for key in unknown_source))
        raise HtmlSceneBakeError(
            f"Unsupported CRS HTML scene Bake source properties: {names}"
        )

    normalized_source = {
        "package_checksum_sha256": _checksum(
            source.get("package_checksum_sha256")
        ),
        "entry_point": _entry_point(
            source.get("entry_point")
        ),
    }

    controls = value.get("controls")
    if not isinstance(controls, dict):
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake controls must be an object."
        )

    normalized_controls = {}
    for raw_id, control_value in controls.items():
        if (
            not isinstance(raw_id, str)
            or not _CONTROL_ID_PATTERN.fullmatch(raw_id)
        ):
            raise HtmlSceneBakeError(
                "CRS HTML scene Bake contains an invalid control ID."
            )

        normalized_controls[raw_id] = _control_value(
            raw_id,
            control_value,
        )

    resolved_uses = value.get("resolved_uses")
    if not isinstance(resolved_uses, dict):
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake resolved_uses must be an object."
        )

    normalized_uses: dict[str, str] = {}
    for raw_name, raw_value in resolved_uses.items():
        if (
            not isinstance(raw_name, str)
            or raw_name not in CRS_SCENE_SUPPORTED_USES
        ):
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake contains unsupported resolved use: "
                f"{raw_name}"
            )

        if not isinstance(raw_value, str) or not raw_value.strip():
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake resolved use {raw_name} "
                "must be a non-empty string."
            )

        normalized_uses[raw_name] = raw_value.strip()

    assets = value.get("assets", {})
    if not isinstance(assets, dict):
        raise HtmlSceneBakeError(
            "CRS HTML scene Bake assets must be an object."
        )

    normalized_assets: dict[str, dict[str, str]] = {}
    for raw_name, raw_asset in assets.items():
        scene_image_match = (
            _SCENE_IMAGE_ASSET_PATTERN.fullmatch(
                raw_name
            )
            if isinstance(raw_name, str)
            else None
        )
        scene_audio_match = (
            _SCENE_AUDIO_ASSET_PATTERN.fullmatch(
                raw_name
            )
            if isinstance(raw_name, str)
            else None
        )
        passive_use_asset = (
            isinstance(raw_name, str)
            and raw_name in CRS_SCENE_BAKE_ASSET_USES
        )

        if (
            not isinstance(raw_name, str)
            or (
                not passive_use_asset
                and scene_image_match is None
                and scene_audio_match is None
            )
        ):
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake contains unsupported asset use: "
                f"{raw_name}"
            )

        if not isinstance(raw_asset, dict):
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake asset {raw_name} must be an object."
            )

        allowed_asset = {
            "package_path",
            "checksum_sha256",
            "mime_type",
        }
        unknown_asset = set(raw_asset) - allowed_asset
        if unknown_asset:
            names = ", ".join(
                sorted(
                    str(key)
                    for key in unknown_asset
                )
            )
            raise HtmlSceneBakeError(
                f"Unsupported CRS HTML scene Bake asset properties "
                f"for {raw_name}: {names}"
            )

        if (
            passive_use_asset
            and raw_name not in normalized_uses
        ):
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake asset {raw_name} has no resolved use."
            )

        normalized_asset = {
            "package_path": _asset_package_path(
                raw_asset.get("package_path")
            ),
            "checksum_sha256": _asset_checksum(
                raw_asset.get(
                    "checksum_sha256"
                )
            ),
            "mime_type": _asset_mime_type(
                raw_asset.get("mime_type")
            ),
        }

        mime_type = normalized_asset["mime_type"]

        if (
            (
                passive_use_asset
                or scene_image_match is not None
            )
            and not mime_type.startswith("image/")
        ):
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake image asset {raw_name} "
                "must use an image MIME type."
            )

        if (
            scene_audio_match is not None
            and not mime_type.startswith("audio/")
        ):
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake audio asset {raw_name} "
                "must use an audio MIME type."
            )

        entry_parent = PurePosixPath(
            normalized_source["entry_point"]
        ).parent
        package_path = PurePosixPath(
            normalized_asset["package_path"]
        )

        try:
            expected_resolved_path = (
                package_path.relative_to(
                    entry_parent
                ).as_posix()
            )
        except ValueError as error:
            raise HtmlSceneBakeError(
                f"CRS HTML scene Bake asset {raw_name} must live under "
                "the HTML entry-point directory."
            ) from error

        if passive_use_asset:
            # Passive-use assets, such as church.logo, are referenced
            # through resolved_uses.
            try:
                resolved_asset_path = (
                    _asset_package_path(
                        normalized_uses[
                            raw_name
                        ]
                    )
                )
            except HtmlSceneBakeError as error:
                raise HtmlSceneBakeError(
                    f"CRS HTML scene Bake asset use {raw_name} "
                    "must resolve to a portable relative path."
                ) from error

            if (
                resolved_asset_path
                != expected_resolved_path
            ):
                raise HtmlSceneBakeError(
                    f"CRS HTML scene Bake asset {raw_name} "
                    "resolved use does not match its package_path."
                )

        else:
            # Scene-control assets are content-addressed and are
            # referenced from the controls tree rather than resolved_uses.
            scene_asset_match = (
                scene_image_match
                if scene_image_match is not None
                else scene_audio_match
            )

            expected_checksum = (
                scene_asset_match.group(1)
            )

            if (
                normalized_asset[
                    "checksum_sha256"
                ]
                != expected_checksum
            ):
                raise HtmlSceneBakeError(
                    f"CRS HTML scene Bake asset {raw_name} "
                    "does not match its content checksum."
                )

            if not _control_references_asset_path(
                normalized_controls,
                expected_resolved_path,
            ):
                raise HtmlSceneBakeError(
                    f"CRS HTML scene Bake asset {raw_name} "
                    "is not referenced by scene controls."
                )

        normalized_assets[
            raw_name
        ] = normalized_asset

    result = {
        "schema": CRS_SCENE_BAKE_SCHEMA,
        "version": CRS_SCENE_BAKE_VERSION,
        "source": normalized_source,
        "controls": normalized_controls,
        "resolved_uses": normalized_uses,
        "assets": normalized_assets,
    }
    if "resolved_theme_overrides" in value:
        try:
            result["resolved_theme_overrides"] = (
                normalize_html_scene_theme_overrides(
                    value["resolved_theme_overrides"]
                )
            )
        except HtmlSceneStateError as error:
            raise HtmlSceneBakeError(str(error)) from error
    if "image_contrast" in value:
        try:
            result["image_contrast"] = normalize_image_contrast(value["image_contrast"], normalized_controls)
            for url, grid in result["image_contrast"].items():
                if grid is not None and url.startswith("crs-bake-assets/"):
                    name = "scene.image." + grid["checksum_sha256"]
                    asset = normalized_assets.get(name, {})
                    if not str(asset.get("package_path", "")).endswith("/" + url) and asset.get("package_path") != url:
                        raise ValueError("Image contrast checksum does not match the baked asset.")
        except ValueError as error:
            raise HtmlSceneBakeError(str(error)) from error
    return result


def build_html_scene_bake_snapshot(
    *,
    package_checksum_sha256: str,
    entry_point: str,
    controls: dict | None = None,
    resolved_uses: dict | None = None,
    resolved_theme_overrides: dict | None = None,
    assets: dict | None = None,
    image_contrast: dict | None = None,
) -> dict:
    """Build one validated, portable Media-artifact Bake snapshot."""

    payload = {
        "schema": CRS_SCENE_BAKE_SCHEMA,
        "version": CRS_SCENE_BAKE_VERSION,
        "source": {
            "package_checksum_sha256": package_checksum_sha256,
            "entry_point": entry_point,
        },
        "controls": controls if isinstance(controls, dict) else {},
        "resolved_uses": resolved_uses if isinstance(resolved_uses, dict) else {},
        "assets": assets if isinstance(assets, dict) else {},
    }
    if resolved_theme_overrides:
        payload["resolved_theme_overrides"] = resolved_theme_overrides
    if image_contrast:
        payload["image_contrast"] = image_contrast
    return normalize_html_scene_bake(payload)
