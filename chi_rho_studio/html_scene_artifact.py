from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import json
import mimetypes
import re
import shutil
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from .html_scene_bake import normalize_html_scene_bake
from .html_scene_manifest import CRS_SCENE_MANIFEST_FILENAME
from .html_scene_state import build_html_scene_state
from .image_contrast import analyze_image_bytes


BAKED_SCENE_BOOTSTRAP_ATTRIBUTE = 'data-chi-rho-baked-scene="1"'
BAKED_SCENE_ASSET_DIRECTORY = "crs-bake-assets"

_IMAGE_SUFFIX_BY_MIME_TYPE = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
}

_SCENE_IMAGE_SUFFIXES = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".svg",
    }
)

_AUDIO_MIME_TYPE_BY_SUFFIX = {
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
}

_BODY_CLOSE_PATTERN = re.compile(
    r"</body\s*>",
    flags=re.IGNORECASE,
)
_HTML_CLOSE_PATTERN = re.compile(
    r"</html\s*>",
    flags=re.IGNORECASE,
)


class HtmlSceneArtifactError(ValueError):
    """Raised when a CRS HTML baked artifact cannot be constructed."""


def _church_logo_bytes(
    value: str,
    *,
    user_assets_dir: Path,
) -> tuple[bytes, str]:
    text = str(value or "").strip()

    if text.startswith("/user-assets/"):
        relative_text = unquote(
            text[len("/user-assets/"):]
        ).replace("\\", "/")
        relative = PurePosixPath(relative_text)

        if (
            not relative.parts
            or relative.is_absolute()
            or ".." in relative.parts
        ):
            raise HtmlSceneArtifactError(
                "Church logo points outside the workspace user-assets folder."
            )

        root = Path(user_assets_dir).expanduser().resolve()
        source = root.joinpath(*relative.parts).resolve()

        try:
            source.relative_to(root)
        except ValueError as error:
            raise HtmlSceneArtifactError(
                "Church logo points outside the workspace user-assets folder."
            ) from error

        if not source.is_file():
            raise HtmlSceneArtifactError(
                "Required Church logo could not be found."
            )

        mime_type = (
            mimetypes.guess_type(source.name)[0]
            or ""
        ).casefold()
        if mime_type not in _IMAGE_SUFFIX_BY_MIME_TYPE:
            raise HtmlSceneArtifactError(
                "Required Church logo is not a supported image type."
            )

        try:
            return source.read_bytes(), mime_type
        except OSError as error:
            raise HtmlSceneArtifactError(
                f"Required Church logo could not be read: {error}"
            ) from error

    if text.startswith("data:"):
        header, separator, payload = text[5:].partition(",")
        if not separator:
            raise HtmlSceneArtifactError(
                "Church logo data URL is malformed."
            )

        parts = header.split(";")
        mime_type = parts[0].strip().casefold()
        flags = [part.strip().casefold() for part in parts[1:]]

        if (
            mime_type not in _IMAGE_SUFFIX_BY_MIME_TYPE
            or flags != ["base64"]
        ):
            raise HtmlSceneArtifactError(
                "Church logo data URL must be a supported base64 image."
            )

        try:
            data = base64.b64decode(
                payload,
                validate=True,
            )
        except (ValueError, binascii.Error) as error:
            raise HtmlSceneArtifactError(
                "Church logo data URL contains invalid base64 data."
            ) from error

        if not data:
            raise HtmlSceneArtifactError(
                "Church logo data URL is empty."
            )

        return data, mime_type

    if text.startswith(("http://", "https://")):
        raise HtmlSceneArtifactError(
            "Church logo must be local before Bake; remote URLs "
            "cannot be embedded as required Bake assets."
        )

    raise HtmlSceneArtifactError(
        "Church logo must resolve to workspace user-assets or "
        "a self-contained image data URL before Bake."
    )


def _scene_image_bytes(
    value: str,
    *,
    user_assets_dir: Path,
) -> tuple[bytes, str]:
    """Resolve one CRS-managed editable scene-image URL."""

    text = str(
        value or ""
    ).strip()

    prefix = (
        "/user-assets/"
        "html-scene-assets/"
    )

    if not text.startswith(prefix):
        raise HtmlSceneArtifactError(
            "Scene image must resolve to managed "
            "/user-assets/html-scene-assets storage."
        )

    relative_text = unquote(
        text[
            len("/user-assets/"):
        ]
    ).replace(
        "\\",
        "/",
    )

    relative = PurePosixPath(
        relative_text
    )

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) != 3
        or relative.parts[0]
        != "html-scene-assets"
    ):
        raise HtmlSceneArtifactError(
            "Scene image points outside managed "
            "HTML scene asset storage."
        )

    root = Path(
        user_assets_dir
    ).expanduser().resolve()

    source = root.joinpath(
        *relative.parts
    ).resolve()

    try:
        source.relative_to(root)
    except ValueError as error:
        raise HtmlSceneArtifactError(
            "Scene image points outside the workspace "
            "user-assets folder."
        ) from error

    if not source.is_file():
        raise HtmlSceneArtifactError(
            "Required scene image could not be found."
        )

    mime_type = (
        mimetypes.guess_type(
            source.name
        )[0]
        or ""
    ).casefold()

    if mime_type not in _IMAGE_SUFFIX_BY_MIME_TYPE:
        raise HtmlSceneArtifactError(
            "Required scene image is not a supported image type."
        )

    try:
        return (
            source.read_bytes(),
            mime_type,
        )
    except OSError as error:
        raise HtmlSceneArtifactError(
            f"Required scene image could not be read: {error}"
        ) from error


def _scene_audio_bytes(
    value: str,
    *,
    user_assets_dir: Path,
) -> tuple[bytes, str]:
    """Resolve one CRS-managed editable scene-audio URL."""

    text = str(
        value or ""
    ).strip()

    prefix = (
        "/user-assets/"
        "html-scene-assets/"
    )

    if not text.startswith(prefix):
        raise HtmlSceneArtifactError(
            "Scene audio must resolve to managed "
            "/user-assets/html-scene-assets storage."
        )

    relative_text = unquote(
        text[
            len("/user-assets/"):
        ]
    ).replace(
        chr(92),
        "/",
    )

    relative = PurePosixPath(
        relative_text
    )

    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) != 3
        or relative.parts[0]
        != "html-scene-assets"
    ):
        raise HtmlSceneArtifactError(
            "Scene audio points outside managed "
            "HTML scene asset storage."
        )

    root = Path(
        user_assets_dir
    ).expanduser().resolve()

    source = root.joinpath(
        *relative.parts
    ).resolve()

    try:
        source.relative_to(root)
    except ValueError as error:
        raise HtmlSceneArtifactError(
            "Scene audio points outside the workspace "
            "user-assets folder."
        ) from error

    if not source.is_file():
        raise HtmlSceneArtifactError(
            "Required scene audio could not be found."
        )

    suffix = source.suffix.casefold()
    mime_type = _AUDIO_MIME_TYPE_BY_SUFFIX.get(
        suffix,
        "",
    )

    if not mime_type:
        raise HtmlSceneArtifactError(
            "Required scene audio is not a supported audio type."
        )

    try:
        return (
            source.read_bytes(),
            mime_type,
        )
    except OSError as error:
        raise HtmlSceneArtifactError(
            f"Required scene audio could not be read: {error}"
        ) from error


def _resolved_html_scene_bake_assets(
    bake_snapshot: dict,
    *,
    user_assets_dir: Path,
) -> tuple[dict, dict[str, bytes]]:
    """Resolve required Bake assets without writing an artifact tree."""

    bake = normalize_html_scene_bake(
        bake_snapshot
    )
    portable = copy.deepcopy(
        bake
    )
    asset_bytes: dict[
        str,
        bytes,
    ] = {}

    entry_point = PurePosixPath(
        bake["source"]["entry_point"]
    )
    entry_parent = entry_point.parent

    # --------------------------------------------------------
    # Existing passive Church-logo asset.
    # --------------------------------------------------------

    logo_value = str(
        bake["resolved_uses"].get(
            "church.logo",
            "",
        )
    ).strip()

    if logo_value:
        data, mime_type = (
            _church_logo_bytes(
                logo_value,
                user_assets_dir=Path(
                    user_assets_dir
                ),
            )
        )

        checksum = hashlib.sha256(
            data
        ).hexdigest()
        suffix = (
            _IMAGE_SUFFIX_BY_MIME_TYPE[
                mime_type
            ]
        )

        asset_relative = (
            PurePosixPath(
                BAKED_SCENE_ASSET_DIRECTORY
            )
            / (
                f"church-logo-"
                f"{checksum}{suffix}"
            )
        )

        package_path = (
            asset_relative
            if entry_parent.as_posix()
            == "."
            else (
                entry_parent
                / asset_relative
            )
        )

        portable[
            "resolved_uses"
        ]["church.logo"] = (
            asset_relative.as_posix()
        )

        portable[
            "assets"
        ]["church.logo"] = {
            "package_path": (
                package_path.as_posix()
            ),
            "checksum_sha256": (
                checksum
            ),
            "mime_type": mime_type,
        }

        asset_bytes[
            "church.logo"
        ] = data

    # --------------------------------------------------------
    # Scene-control image assets.
    #
    # /user-assets/html-scene-assets/... is a reserved CRS
    # value namespace. Any exact control value using it is an
    # operator-selected scene image and becomes content-addressed
    # portable Bake state.
    # --------------------------------------------------------

    scene_prefix = (
        "/user-assets/"
        "html-scene-assets/"
    )

    def resolve_control_value(
        value: object,
    ) -> object:
        if isinstance(
            value,
            str,
        ):
            if not value.startswith(
                scene_prefix
            ):
                return value

            source_suffix = PurePosixPath(
                unquote(value)
            ).suffix.casefold()

            if source_suffix in _AUDIO_MIME_TYPE_BY_SUFFIX:
                data, mime_type = (
                    _scene_audio_bytes(
                        value,
                        user_assets_dir=Path(
                            user_assets_dir
                        ),
                    )
                )
                asset_kind = "audio"
                suffix = source_suffix

            elif source_suffix in _SCENE_IMAGE_SUFFIXES:
                data, mime_type = (
                    _scene_image_bytes(
                        value,
                        user_assets_dir=Path(
                            user_assets_dir
                        ),
                    )
                )
                asset_kind = "image"
                suffix = (
                    _IMAGE_SUFFIX_BY_MIME_TYPE[
                        mime_type
                    ]
                )

            else:
                raise HtmlSceneArtifactError(
                    "Required scene asset is not a supported "
                    "image or audio type."
                )

            checksum = (
                hashlib.sha256(
                    data
                ).hexdigest()
            )

            asset_name = (
                f"scene.{asset_kind}.{checksum}"
            )

            asset_relative = (
                PurePosixPath(
                    BAKED_SCENE_ASSET_DIRECTORY
                )
                / (
                    f"scene-{asset_kind}-"
                    f"{checksum}{suffix}"
                )
            )

            package_path = (
                asset_relative
                if entry_parent.as_posix()
                == "."
                else (
                    entry_parent
                    / asset_relative
                )
            )

            metadata = {
                "package_path": (
                    package_path.as_posix()
                ),
                "checksum_sha256": (
                    checksum
                ),
                "mime_type": (
                    mime_type
                ),
            }

            existing = (
                portable[
                    "assets"
                ].get(
                    asset_name
                )
            )

            if (
                existing is not None
                and existing != metadata
            ):
                raise HtmlSceneArtifactError(
                    "Scene asset content identity conflicts "
                    "with another Bake asset."
                )

            existing_bytes = (
                asset_bytes.get(
                    asset_name
                )
            )
            if (
                existing_bytes is not None
                and existing_bytes != data
            ):
                raise HtmlSceneArtifactError(
                    "Scene asset content identity conflicts "
                    "with different bytes."
                )

            portable[
                "assets"
            ][asset_name] = metadata

            asset_bytes[
                asset_name
            ] = data

            if asset_kind == "image" and value in bake.get("image_contrast", {}):
                # Analyze the very bytes carried by this Bake. Never reuse a
                # stale Draft result or broaden the selected-asset resolver.
                portable["image_contrast"].pop(value, None)
                portable["image_contrast"][asset_relative.as_posix()] = analyze_image_bytes(data)
            return (
                asset_relative.as_posix()
            )

        if isinstance(
            value,
            list,
        ):
            return [
                resolve_control_value(
                    item
                )
                for item in value
            ]

        if isinstance(
            value,
            dict,
        ):
            return {
                str(key): (
                    resolve_control_value(
                        item
                    )
                )
                for key, item
                in value.items()
            }

        return value

    portable["controls"] = (
        resolve_control_value(
            portable["controls"]
        )
    )

    return (
        normalize_html_scene_bake(
            portable
        ),
        asset_bytes,
    )


def resolve_html_scene_bake_assets(
    bake_snapshot: dict,
    *,
    user_assets_dir: Path,
) -> dict:
    """Return canonical portable Bake provenance without writing files."""

    portable, _asset_bytes = _resolved_html_scene_bake_assets(
        bake_snapshot,
        user_assets_dir=Path(user_assets_dir),
    )
    return portable


def build_html_scene_bake_signature(
    source_root: Path,
    bake_snapshot: dict,
    *,
    user_assets_dir: Path,
) -> dict:
    """Resolve the current reproducible Bake state without building HTML.

    The returned value uses the same portable asset identity as a real Bake,
    including content hashes for required assets. The source tree is verified
    against the snapshot before the signature is returned.
    """

    bake = normalize_html_scene_bake(bake_snapshot)
    source_root = Path(source_root).expanduser().resolve()

    if not source_root.is_dir():
        raise HtmlSceneArtifactError(
            "CRS HTML source tree could not be found."
        )

    manifest_path = (
        source_root / CRS_SCENE_MANIFEST_FILENAME
    )
    if not manifest_path.is_file():
        raise HtmlSceneArtifactError(
            "Bake requires an editable CRS HTML source manifest."
        )

    entry_relative = PurePosixPath(
        bake["source"]["entry_point"]
    )
    source_entry = source_root.joinpath(
        *entry_relative.parts
    ).resolve()

    try:
        source_entry.relative_to(source_root)
    except ValueError as error:
        raise HtmlSceneArtifactError(
            "CRS HTML entry point escapes its source tree."
        ) from error

    if not source_entry.is_file():
        raise HtmlSceneArtifactError(
            "CRS HTML source entry point could not be found."
        )

    try:
        actual_source_checksum = _artifact_tree_sha256(
            source_root
        )
    except OSError as error:
        raise HtmlSceneArtifactError(
            f"CRS HTML source tree could not be verified: {error}"
        ) from error

    expected_source_checksum = bake["source"][
        "package_checksum_sha256"
    ]
    if actual_source_checksum != expected_source_checksum:
        raise HtmlSceneArtifactError(
            "CRS HTML source tree has changed since its Bake snapshot "
            "was assembled."
        )

    return resolve_html_scene_bake_assets(
        bake,
        user_assets_dir=Path(user_assets_dir),
    )


def materialize_html_scene_bake_assets(
    bake_snapshot: dict,
    *,
    user_assets_dir: Path,
    artifact_root: Path,
) -> dict:
    """Copy required Bake assets into an HTML artifact tree.

    The returned Bake snapshot owns portable asset paths and checksums.
    The incoming snapshot is not mutated.
    """

    portable, asset_bytes = _resolved_html_scene_bake_assets(
        bake_snapshot,
        user_assets_dir=Path(user_assets_dir),
    )
    artifact_root = Path(artifact_root).expanduser().resolve()

    if not artifact_root.is_dir():
        raise HtmlSceneArtifactError(
            "Baked HTML artifact root does not exist."
        )

    for asset_name, asset in portable[
        "assets"
    ].items():
        if not isinstance(
            asset,
            dict,
        ):
            raise HtmlSceneArtifactError(
                f"Baked asset metadata is invalid: {asset_name}"
            )

        data = asset_bytes.get(
            asset_name
        )
        if data is None:
            raise HtmlSceneArtifactError(
                f"Baked asset bytes are unavailable: {asset_name}"
            )

        package_path = PurePosixPath(
            asset["package_path"]
        )

        destination = (
            artifact_root.joinpath(
                *package_path.parts
            ).resolve()
        )

        try:
            destination.relative_to(
                artifact_root
            )
        except ValueError as error:
            raise HtmlSceneArtifactError(
                f"Baked asset path escapes the artifact tree: "
                f"{asset_name}"
            ) from error

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if destination.exists():
            if not destination.is_file():
                raise HtmlSceneArtifactError(
                    f"Baked asset path conflicts with existing "
                    f"content: {asset_name}"
                )

            try:
                existing = (
                    destination.read_bytes()
                )
            except OSError as error:
                raise HtmlSceneArtifactError(
                    f"Baked asset could not be verified "
                    f"({asset_name}): {error}"
                ) from error

            if existing != data:
                raise HtmlSceneArtifactError(
                    f"Baked asset path conflicts with existing "
                    f"content: {asset_name}"
                )

        else:
            temporary = (
                destination.with_name(
                    f".{destination.name}.tmp"
                )
            )

            try:
                temporary.write_bytes(
                    data
                )
                temporary.replace(
                    destination
                )
            except OSError as error:
                temporary.unlink(
                    missing_ok=True
                )
                raise HtmlSceneArtifactError(
                    f"Baked asset could not be written "
                    f"({asset_name}): {error}"
                ) from error

    return portable

    data = asset_bytes["church.logo"]
    package_path = PurePosixPath(
        logo_asset["package_path"]
    )

    destination = artifact_root.joinpath(*package_path.parts).resolve()
    try:
        destination.relative_to(artifact_root)
    except ValueError as error:
        raise HtmlSceneArtifactError(
            "Baked Church logo path escapes the artifact tree."
        ) from error

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if destination.exists():
        if not destination.is_file():
            raise HtmlSceneArtifactError(
                "Baked Church logo path conflicts with existing content."
            )
        try:
            existing = destination.read_bytes()
        except OSError as error:
            raise HtmlSceneArtifactError(
                f"Baked Church logo could not be verified: {error}"
            ) from error
        if existing != data:
            raise HtmlSceneArtifactError(
                "Baked Church logo path conflicts with existing content."
            )
    else:
        temporary = destination.with_name(
            f".{destination.name}.tmp"
        )
        try:
            temporary.write_bytes(data)
            temporary.replace(destination)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise HtmlSceneArtifactError(
                f"Baked Church logo could not be written: {error}"
            ) from error

    return portable


def _artifact_tree_sha256(root: Path) -> str:
    """Hash one HTML tree using the Media Library tree-checksum contract."""

    root = Path(root).resolve()
    digest = hashlib.sha256()

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue

        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)

        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)

    return digest.hexdigest()


def _copy_html_artifact_tree(
    source_root: Path,
    artifact_root: Path,
) -> None:
    """Copy an HTML source tree without unsafe development artifacts."""

    source_root = Path(source_root).resolve()
    artifact_root = Path(artifact_root).resolve()

    if (
        artifact_root == source_root
        or source_root in artifact_root.parents
        or artifact_root in source_root.parents
    ):
        raise HtmlSceneArtifactError(
            "Baked HTML artifact tree must be separate from its source tree."
        )

    def ignore_unsafe(
        directory: str,
        names: list[str],
    ) -> list[str]:
        ignored: list[str] = []

        for name in names:
            candidate = Path(directory) / name

            if (
                name in {"__pycache__", ".git", ".svn"}
                or name.endswith(".pyc")
                or candidate.is_symlink()
            ):
                ignored.append(name)

        return ignored

    try:
        shutil.copytree(
            source_root,
            artifact_root,
            symlinks=False,
            ignore=ignore_unsafe,
        )
    except OSError as error:
        raise HtmlSceneArtifactError(
            f"Baked HTML tree could not be copied: {error}"
        ) from error


def build_html_scene_baked_tree(
    source_root: Path,
    bake_snapshot: dict,
    *,
    user_assets_dir: Path,
    artifact_root: Path,
) -> dict:
    """Build one independent ordinary HTML tree from a CRS scene source.

    The editable source tree is never modified. The destination must not
    already exist. A successful result contains no CRS editing manifest,
    embeds the fixed Bake state in the copied entry document, and owns any
    required portable assets.

    The returned snapshot is the final portable Bake provenance for the
    artifact tree.
    """

    bake = normalize_html_scene_bake(bake_snapshot)

    source_root = Path(source_root).expanduser().resolve()
    artifact_root = Path(artifact_root).expanduser().resolve()

    if not source_root.is_dir():
        raise HtmlSceneArtifactError(
            "CRS HTML source tree could not be found."
        )

    if artifact_root.exists():
        raise HtmlSceneArtifactError(
            "Baked HTML artifact destination already exists."
        )

    manifest_path = source_root / CRS_SCENE_MANIFEST_FILENAME
    if not manifest_path.is_file():
        raise HtmlSceneArtifactError(
            "Bake requires an editable CRS HTML source manifest."
        )

    entry_relative = PurePosixPath(
        bake["source"]["entry_point"]
    )
    source_entry = source_root.joinpath(
        *entry_relative.parts
    ).resolve()

    try:
        source_entry.relative_to(source_root)
    except ValueError as error:
        raise HtmlSceneArtifactError(
            "CRS HTML entry point escapes its source tree."
        ) from error

    if not source_entry.is_file():
        raise HtmlSceneArtifactError(
            "CRS HTML source entry point could not be found."
        )

    try:
        actual_source_checksum = _artifact_tree_sha256(
            source_root
        )
    except OSError as error:
        raise HtmlSceneArtifactError(
            f"CRS HTML source tree could not be verified: {error}"
        ) from error

    expected_source_checksum = bake["source"][
        "package_checksum_sha256"
    ]
    if actual_source_checksum != expected_source_checksum:
        raise HtmlSceneArtifactError(
            "CRS HTML source tree has changed since its Bake snapshot "
            "was assembled."
        )

    try:
        _copy_html_artifact_tree(
            source_root,
            artifact_root,
        )

        baked_manifest = (
            artifact_root / CRS_SCENE_MANIFEST_FILENAME
        )
        try:
            baked_manifest.unlink()
        except OSError as error:
            raise HtmlSceneArtifactError(
                f"CRS HTML editing manifest could not be removed "
                f"from the baked tree: {error}"
            ) from error

        portable_bake = materialize_html_scene_bake_assets(
            bake,
            user_assets_dir=Path(user_assets_dir),
            artifact_root=artifact_root,
        )

        artifact_entry = artifact_root.joinpath(
            *entry_relative.parts
        ).resolve()

        try:
            artifact_entry.relative_to(artifact_root)
        except ValueError as error:
            raise HtmlSceneArtifactError(
                "Baked HTML entry point escapes the artifact tree."
            ) from error

        if not artifact_entry.is_file():
            raise HtmlSceneArtifactError(
                "Baked HTML entry point was not copied."
            )

        try:
            source_html = artifact_entry.read_text(
                encoding="utf-8-sig"
            )
        except UnicodeDecodeError as error:
            raise HtmlSceneArtifactError(
                "CRS HTML entry point must be UTF-8 text to Bake."
            ) from error
        except OSError as error:
            raise HtmlSceneArtifactError(
                f"Baked HTML entry point could not be read: {error}"
            ) from error

        baked_html = build_html_scene_baked_entry(
            source_html,
            portable_bake,
        )

        temporary_entry = artifact_entry.with_name(
            f".{artifact_entry.name}.crs-bake.tmp"
        )

        try:
            temporary_entry.write_text(
                baked_html,
                encoding="utf-8",
            )
            temporary_entry.replace(artifact_entry)
        except OSError as error:
            temporary_entry.unlink(missing_ok=True)
            raise HtmlSceneArtifactError(
                f"Baked HTML entry point could not be written: {error}"
            ) from error

        return portable_bake

    except Exception:
        shutil.rmtree(
            artifact_root,
            ignore_errors=True,
        )
        raise


def _script_safe_json(value: object) -> str:
    """Serialize JSON safely for embedding inside an inline script."""

    rendered = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    # Prevent scene-controlled text from terminating the bootstrap script or
    # introducing HTML parsing ambiguities.
    return (
        rendered
        .replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def _baked_scene_bootstrap(
    scene_state: dict,
    *,
    asset_uses: tuple[str, ...] = (),
) -> str:
    payload = _script_safe_json(scene_state)
    asset_names = _script_safe_json(list(asset_uses))

    return (
        f'<script {BAKED_SCENE_BOOTSTRAP_ATTRIBUTE}>\n'
        "(() => {\n"
        f"  const sceneState = {payload};\n"
        f"  const assetUses = {asset_names};\n"
        "  for (const useName of assetUses) {\n"
        "    const value = sceneState.resolved_uses?.[useName];\n"
        "    if (typeof value !== \"string\" || !value) continue;\n"
        "    try {\n"
        "      sceneState.resolved_uses[useName] = "
        "new URL(value, document.location.href).href;\n"
        "    } catch (error) {}\n"
        "  }\n"
        "  const deliverSceneState = () => {\n"
        '    try { window.postMessage(sceneState, "*"); } catch (error) {}\n'
        "  };\n"
        "  const deliverAfterLoad = () => {\n"
        "    setTimeout(deliverSceneState, 0);\n"
        "  };\n"
        '  if (document.readyState === "complete") {\n'
        "    deliverAfterLoad();\n"
        "  } else {\n"
        '    window.addEventListener("load", deliverAfterLoad, {once: true});\n'
        "  }\n"
        "})();\n"
        "</script>"
    )


def build_html_scene_baked_entry(
    source_html: str,
    bake_snapshot: dict,
) -> str:
    """Return HTML with fixed Bake state delivered through the scene protocol.

    The source scene's own JavaScript continues to consume the public
    ``chi-rho-scene-state`` window-message contract. The baked document
    supplies that state to itself after page load, so playback does not depend
    on a live CRS Theme, Church Identity, Settings preview, or renderer-side
    scene-state transport.

    This helper is intentionally pure. ``build_html_scene_baked_tree``
    owns tree copying, manifest removal, required asset materialization, and
    entry rewriting. Media Library record creation remains a later artifact
    step.
    """

    if not isinstance(source_html, str):
        raise HtmlSceneArtifactError(
            "Baked HTML entry source must be text."
        )

    bake = normalize_html_scene_bake(bake_snapshot)

    scene_state = build_html_scene_state(
        controls=bake["controls"],
        resolved_uses=bake["resolved_uses"],
        resolved_theme_overrides=bake.get("resolved_theme_overrides"),
        image_contrast=bake.get("image_contrast"),
    )

    bootstrap = _baked_scene_bootstrap(
        scene_state,
        asset_uses=tuple(sorted(bake["assets"])),
    )

    body_matches = list(_BODY_CLOSE_PATTERN.finditer(source_html))
    if body_matches:
        body_match = body_matches[-1]
        return (
            source_html[:body_match.start()]
            + bootstrap
            + "\n"
            + source_html[body_match.start():]
        )

    html_matches = list(_HTML_CLOSE_PATTERN.finditer(source_html))
    if html_matches:
        html_match = html_matches[-1]
        return (
            source_html[:html_match.start()]
            + bootstrap
            + "\n"
            + source_html[html_match.start():]
        )

    separator = "" if not source_html or source_html.endswith("\n") else "\n"
    return source_html + separator + bootstrap + "\n"
