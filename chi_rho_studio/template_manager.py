from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
import uuid
import stat
from pathlib import Path

from .package_origin import make_package_origin, normalize_package_origin
from .package_storage import staged_package_directory
from .gradient_timeline import normalize_gradient_phase
from .component_security import validate_component_resources
from .two_color_gradient import normalize_two_color_gradient
from .scene_styles import normalize_background_color

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
PACKAGE_TYPES = {"background", "card"}
IMAGE_LIBRARY_TYPES = {"background_image", "card_image"}
IMAGE_COLLECTION_FIELDS = ("content_source", "license", "attribution", "collection_id",
                          "collection_title", "collection_version", "built_by", "width", "height", "published_title")
IMAGE_ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}

DEFAULT_BACKGROUND_VISUAL_DEFAULTS = {
    "animate": True,
    "motion_mode": "scroll",
    "motion_direction": "right_to_left",
    "motion_angle": 15,
    "motion_speed": 25,
    "motion_travel": 50,
    "reduced_motion": False,
    "intensity": 45,
    "flare_intensity": 60,
    "rotation": 0,
    "opening_size": 60,
}

ALLOWED_ASSET_SUFFIXES = {
    ".css", ".html", ".htm", ".js", ".json",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg",
    ".woff", ".woff2", ".ttf", ".otf",
}
FORBIDDEN_SUFFIXES = {
    ".py", ".pyc", ".exe", ".dll", ".so", ".dylib", ".app",
    ".bat", ".cmd", ".ps1", ".sh", ".com", ".msi",
}

OFFICIAL_THEME_VARIABLES = {
    "--crs-primary", "--crs-secondary", "--crs-accent",
    "--crs-accent-secondary", "--crs-accent-secondary-rgb",
    "--crs-background", "--crs-background-alt", "--crs-single-color",
    "--crs-card-background", "--crs-card-border",
    "--crs-text-primary", "--crs-text-secondary", "--crs-text-outline",
    "--crs-shadow", "--crs-font-family", "--crs-display-font-family",
    "--crs-background-intensity", "--crs-background-dim",
    "--crs-background-flare-intensity", "--crs-background-rotation", "--crs-background-opening-size",
    "--crs-card-blur", "--crs-card-frost", "--crs-card-ice-coverage",
    "--crs-primary-rgb", "--crs-secondary-rgb", "--crs-accent-rgb",
    "--crs-background-rgb", "--crs-background-alt-rgb",
    "--crs-card-background-rgb", "--crs-card-border-rgb",
    "--crs-text-primary-rgb", "--crs-text-secondary-rgb", "--crs-shadow-rgb",
    "--crs-motion-speed", "--crs-motion-angle", "--crs-motion-direction",
    "--crs-motion-travel", "--crs-motion-travel-fraction",
    "--crs-motion-travel-distance",
}


class TemplateManager:
    """Manage bundled and portable background/card packages.

    Official application packages live below ``component_packages/bundled``.
    User-installed packages live in the active workspace below
    ``component_packages/installed``. Both locations use the same manifest and
    asset contract. Renderer-native bundled packages may set
    ``native_renderer: true`` and omit a separate stylesheet.
    """

    def __init__(self, installed_root: Path, bundled_root: Path | None = None):
        self.installed_root = Path(installed_root)
        self.root = self.installed_root  # Compatibility for older callers.
        self.bundled_root = Path(bundled_root) if bundled_root else (
            Path(__file__).resolve().parent / "component_packages" / "bundled"
        )
        self.backgrounds_root = self.installed_root / "backgrounds"
        self.cards_root = self.installed_root / "cards"
        self.bundled_backgrounds_root = self.bundled_root / "backgrounds"
        self.bundled_cards_root = self.bundled_root / "cards"
        self.image_assets_root = self.installed_root / "image_assets"
        self.image_library_path = self.installed_root / "image_library.json"
        self.library_metadata_path = self.installed_root / "scene_library_metadata.json"

        # Full Guest Service may temporarily overlay portable scene resources.
        # This root is never part of the permanent church visual library.
        self.guest_root: Path | None = None

        self.backgrounds_root.mkdir(parents=True, exist_ok=True)
        self.cards_root.mkdir(parents=True, exist_ok=True)
        self.image_assets_root.mkdir(parents=True, exist_ok=True)

    def set_guest_root(self, root: Path | None) -> None:
        """Mount or unmount a temporary Guest visual-library overlay."""
        self.guest_root = (
            Path(root).expanduser().resolve()
            if root is not None
            else None
        )

    def _guest_type_root(self, package_type: str) -> Path | None:
        if self.guest_root is None:
            return None
        if package_type == "background":
            return self.guest_root / "backgrounds"
        if package_type == "card":
            return self.guest_root / "cards"
        raise ValueError(
            "Scene component type must be background or card."
        )

    @staticmethod
    def _read_image_library_path(path: Path) -> dict:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return {"format_version": 1, "items": []}
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("items"), list)
        ):
            return {"format_version": 1, "items": []}
        return payload

    def _guest_image_library(self) -> dict:
        if self.guest_root is None:
            return {"format_version": 1, "items": []}
        return self._read_image_library_path(
            self.guest_root / "image_library.json"
        )

    @staticmethod
    def normalize_keywords(value: object) -> list[str]:
        """Normalize creator/user keyword metadata while preserving display case."""

        if isinstance(value, str):
            candidates = value.split(",")
        elif isinstance(value, (list, tuple, set)):
            candidates = [str(item) for item in value]
        else:
            candidates = []
        result: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            cleaned = " ".join(str(candidate).strip().split())[:60]
            folded = cleaned.casefold()
            if not cleaned or folded in seen:
                continue
            seen.add(folded)
            result.append(cleaned)
            if len(result) >= 40:
                break
        return result

    @staticmethod
    def graphics_demand(component: dict) -> str:
        """Return the author's advisory rating, never a security decision."""
        performance = component.get("performance")
        if not isinstance(performance, dict):
            return "unknown"
        demand = performance.get("graphics_demand")
        if not isinstance(demand, str):
            return "unknown"
        demand = demand.strip().lower()
        return demand if demand in {"low", "moderate", "high", "unknown"} else "unknown"

    @staticmethod
    def _library_metadata_key(package_type: str, component_id: str) -> str:
        return f"{package_type}:{component_id}"

    def _read_library_metadata(self) -> dict:
        try:
            payload = json.loads(self.library_metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return {"format_version": 1, "items": {}}
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), dict):
            return {"format_version": 1, "items": {}}
        return payload

    def _write_library_metadata(self, payload: dict) -> None:
        self.library_metadata_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.library_metadata_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.library_metadata_path)

    def _commit_library_metadata(self, payload: dict) -> None:
        """Commit local metadata, restoring old bytes on a handled write failure."""
        path = self.library_metadata_path
        before = path.read_bytes() if path.exists() else None
        if before is not None:
            try:
                previous = json.loads(before)
                if not isinstance(previous, dict) or not isinstance(previous.get("items"), dict):
                    raise ValueError("Invalid metadata shape")
            except (ValueError, TypeError) as error:
                raise ValueError("Existing scene library metadata is unreadable; it was left unchanged.") from error
        try:
            self._write_library_metadata(payload)
        except BaseException:
            if before is None:
                path.unlink(missing_ok=True)
            else:
                handle, name = tempfile.mkstemp(prefix=".scene-metadata-recovery-", dir=path.parent)
                import os
                with os.fdopen(handle, "wb") as stream:
                    stream.write(before)
                # Retain this recovery file if replacement itself fails.
                try:
                    Path(name).replace(path)
                except OSError as error:
                    raise OSError(f"Previous scene metadata retained at {name}") from error
            raise

    @staticmethod
    def _normalize_background_visual_defaults(
        component: dict,
        values: object | None = None,
    ) -> dict:
        """Return capability-safe local defaults for one background."""

        capabilities = component.get("capabilities", {})
        if not isinstance(capabilities, dict):
            capabilities = {}

        raw = dict(values) if isinstance(values, dict) else {}

        def bounded_int(key, fallback, minimum, maximum):
            try:
                value = int(raw.get(key, fallback))
            except (TypeError, ValueError):
                value = fallback
            return max(minimum, min(maximum, value))

        supports_animation = bool(capabilities.get("animation", False))
        supports_static = bool(capabilities.get("static_mode", True))

        if not supports_animation:
            animate = False
        elif not supports_static:
            animate = True
        else:
            animate = bool(
                raw.get(
                    "animate",
                    DEFAULT_BACKGROUND_VISUAL_DEFAULTS["animate"],
                )
            )

        modes = [
            str(value)
            for value in capabilities.get("motion_modes", [])
            if str(value) in {"scroll", "orbital"}
        ]
        requested_mode = str(
            raw.get(
                "motion_mode",
                DEFAULT_BACKGROUND_VISUAL_DEFAULTS["motion_mode"],
            )
            or ""
        )
        if requested_mode not in {"scroll", "orbital"}:
            requested_mode = "scroll"

        motion_mode = requested_mode
        if modes and motion_mode not in modes:
            motion_mode = modes[0]

        direction_options = (
            ["clockwise", "counterclockwise"]
            if motion_mode == "orbital"
            else [
                "left_to_right",
                "right_to_left",
                "up_to_down",
                "down_to_up",
            ]
        )

        declared = [
            str(value)
            for value in capabilities.get("directions", [])
            if str(value).strip()
        ]

        allowed = (
            [
                value
                for value in direction_options
                if value in declared
            ]
            if declared
            else direction_options
        )

        requested_direction = str(
            raw.get(
                "motion_direction",
                DEFAULT_BACKGROUND_VISUAL_DEFAULTS[
                    "motion_direction"
                ],
            )
            or ""
        )

        motion_direction = (
            requested_direction
            if requested_direction in allowed
            else (allowed[0] if allowed else "")
        )

        result = {
            "animate": animate,
            "motion_mode": motion_mode,
            "motion_direction": motion_direction,
            "motion_angle": bounded_int(
                "motion_angle", 15, 0, capabilities.get("angle_max", 45)
            ),
            "motion_speed": bounded_int(
                "motion_speed", 25, 1, 100
            ),
            "motion_travel": bounded_int(
                "motion_travel", 50, 1, 100
            ),
            "reduced_motion": bool(
                raw.get("reduced_motion", False)
            ),
            "flare_intensity": bounded_int(
                "flare_intensity", 60, 0, 100
            ) if capabilities.get("flare_intensity") else 0,
            "rotation": bounded_int(
                "rotation", 0, 0, 100
            ) if capabilities.get("rotation") else 0,
            "opening_size": bounded_int(
                "opening_size", 60, 0, 100
            ) if capabilities.get("opening_size") else 0,
            "intensity": bounded_int(
                "intensity", 45, 0, 100
            ),
        }
        if component.get("built_in") and component.get("id") == "gradient":
            result["gradient_phase"] = normalize_gradient_phase(raw.get("gradient_phase", 0))
        if capabilities.get("slant"):
            result["motion_slant"] = "right" if raw.get("motion_slant") == "right" else "left"
        if component.get("built_in") and component.get("id") == "two_color_gradient":
            result.update(normalize_two_color_gradient(raw))
        if capabilities.get("color"):
            result.update(normalize_background_color(raw))
        return result

    @staticmethod
    def _normalize_card_visual_defaults(component: dict, values: object = None) -> dict:
        raw = values if isinstance(values, dict) else {}
        capabilities = component.get("capabilities", {})
        result = {}
        for key, default in (("blur", 50), ("frost", 20), ("ice_coverage", 50)):
            if not capabilities.get(key):
                continue
            try:
                value = int(raw.get(key, default))
            except (TypeError, ValueError):
                value = default
            result[key] = max(0, min(100, value))
        return result

    def _apply_library_metadata(self, component: dict) -> dict:
        result = dict(component)
        package_type = str(result.get("package_type", ""))
        component_id = str(result.get("id", ""))
        defaults = self.normalize_keywords(result.get("keywords", []))

        if package_type in PACKAGE_TYPES:
            result["enabled"] = True

        if package_type in PACKAGE_TYPES:
            creator_defaults = (
                dict(result.get("visual_defaults", {}))
                if isinstance(result.get("visual_defaults"), dict)
                else {}
            )
            result["visual_defaults"] = (
                (self._normalize_background_visual_defaults if package_type == "background"
                 else self._normalize_card_visual_defaults)(result, creator_defaults)
            )

        metadata = self._read_library_metadata().get("items", {})
        override = metadata.get(
            self._library_metadata_key(
                package_type,
                component_id,
            )
        )

        if isinstance(override, dict) and "keywords" in override:
            result["keywords"] = self.normalize_keywords(
                override.get("keywords", [])
            )
        else:
            result["keywords"] = defaults

        if isinstance(override, dict):
            if package_type in PACKAGE_TYPES and "enabled" in override:
                result["enabled"] = bool(
                    override.get("enabled")
                )

            if (
                package_type in PACKAGE_TYPES
                and isinstance(
                    override.get("visual_defaults"),
                    dict,
                )
            ):
                merged = dict(
                    result.get("visual_defaults", {})
                )
                merged.update(
                    override.get("visual_defaults", {})
                )
                result["visual_defaults"] = (
                    (self._normalize_background_visual_defaults if package_type == "background"
                     else self._normalize_card_visual_defaults)(result, merged)
                )

            if "author" in override:
                result["author"] = str(
                    override.get("author", "")
                ).strip()[:160]

            if "name" in override:
                result["name"] = str(
                    override.get("name", "")
                ).strip()[:160]

            if "description" in override:
                result["description"] = str(
                    override.get("description", "")
                ).strip()[:1000]

        return result

    def update_component_keywords(
        self, package_type: str, component_id: str, keywords: object
    ) -> dict:
        if package_type not in PACKAGE_TYPES | IMAGE_LIBRARY_TYPES:
            raise ValueError("Invalid scene library item type.")
        # Validate that the component exists before creating metadata for it.
        if package_type == "background":
            self.get_background(component_id)
        elif package_type == "card":
            self.get_card(component_id)
        else:
            self.get_scene_image(package_type, component_id)
        payload = self._read_library_metadata()
        items = payload.setdefault("items", {})
        key = self._library_metadata_key(package_type, component_id)
        entry = items.get(key) if isinstance(items.get(key), dict) else {}
        entry = dict(entry)
        entry["keywords"] = self.normalize_keywords(keywords)
        items[key] = entry
        self._write_library_metadata(payload)
        if package_type == "background":
            return self.get_background(component_id)
        if package_type == "card":
            return self.get_card(component_id)
        return self.get_scene_image(package_type, component_id)

    def update_component_enabled(
        self, package_type: str, component_id: str, enabled: bool
    ) -> dict:
        """Set workspace-local Random eligibility for one scene visual."""

        if package_type not in PACKAGE_TYPES | IMAGE_LIBRARY_TYPES:
            raise ValueError("Invalid scene library item type.")

        if package_type in IMAGE_LIBRARY_TYPES:
            return self.update_scene_image(
                package_type,
                component_id,
                enabled=bool(enabled),
            )

        if package_type == "background":
            self.get_background(component_id)
        else:
            self.get_card(component_id)

        payload = self._read_library_metadata()
        items = payload.setdefault("items", {})
        key = self._library_metadata_key(package_type, component_id)
        entry = items.get(key) if isinstance(items.get(key), dict) else {}
        entry = dict(entry)
        entry["enabled"] = bool(enabled)
        items[key] = entry
        self._write_library_metadata(payload)

        if package_type == "background":
            return self.get_background(component_id)
        return self.get_card(component_id)

    def update_component_visual_defaults(
        self,
        package_type: str,
        component_id: str,
        values: object,
    ) -> dict:
        """Store operator-owned defaults without modifying package files."""

        if package_type not in PACKAGE_TYPES:
            raise ValueError("Visual defaults apply to backgrounds and cards.")

        if not isinstance(values, dict):
            raise ValueError(
                "Visual defaults must be a dictionary."
            )

        component = self._get(package_type, component_id)

        merged = dict(
            component.get("visual_defaults", {})
            if isinstance(
                component.get("visual_defaults"),
                dict,
            )
            else {}
        )
        merged.update(values)

        normalized = (
            (self._normalize_background_visual_defaults if package_type == "background"
             else self._normalize_card_visual_defaults)(component, merged)
        )

        payload = self._read_library_metadata()
        items = payload.setdefault("items", {})

        key = self._library_metadata_key(
            package_type,
            component_id,
        )

        entry = (
            items.get(key)
            if isinstance(items.get(key), dict)
            else {}
        )
        entry = dict(entry)
        entry["visual_defaults"] = normalized
        items[key] = entry

        self._write_library_metadata(payload)

        return self._get(package_type, component_id)

    def update_component_metadata(
        self,
        package_type: str,
        component_id: str,
        *,
        name: object | None = None,
        author: object | None = None,
        description: object | None = None,
        keywords: object | None = None,
        enabled: bool | None = None,
    ) -> dict:
        """Update workspace-owned metadata for an installed scene-library item.

        Installed package manifests and imported image files remain untouched.
        Built-in components are intentionally read-only.
        """

        if package_type not in PACKAGE_TYPES | IMAGE_LIBRARY_TYPES:
            raise ValueError("Invalid scene library item type.")
        if package_type == "background":
            component = self.get_background(component_id)
        elif package_type == "card":
            component = self.get_card(component_id)
        else:
            component = self.get_scene_image(package_type, component_id)
        if bool(component.get("built_in")):
            raise ValueError("Built-in scene components are read-only.")

        cleaned_name = None
        if name is not None:
            cleaned_name = str(name or "").strip()
            if not cleaned_name:
                raise ValueError("Title cannot be empty.")
            cleaned_name = cleaned_name[:160]

        # Image title/enable are native image-library fields; package title and
        # description are local metadata overrides so installed manifests stay
        # creator-owned and unchanged on disk.
        if package_type in IMAGE_LIBRARY_TYPES and (cleaned_name is not None or enabled is not None):
            self.update_scene_image(
                package_type,
                component_id,
                name=cleaned_name,
                enabled=enabled,
            )

        payload = self._read_library_metadata()
        items = payload.setdefault("items", {})
        key = self._library_metadata_key(package_type, component_id)
        entry = items.get(key) if isinstance(items.get(key), dict) else {}
        entry = dict(entry)
        if package_type in PACKAGE_TYPES and cleaned_name is not None:
            entry["name"] = cleaned_name
        if author is not None:
            entry["author"] = str(author or "").strip()[:160]
        if description is not None:
            entry["description"] = str(description or "").strip()[:1000]
        if keywords is not None:
            entry["keywords"] = self.normalize_keywords(keywords)
        if package_type in PACKAGE_TYPES and enabled is not None:
            entry["enabled"] = bool(enabled)
        if entry:
            items[key] = entry
            self._write_library_metadata(payload)

        if package_type == "background":
            return self.get_background(component_id)
        if package_type == "card":
            return self.get_card(component_id)
        return self.get_scene_image(package_type, component_id)

    def update_component_author(
        self, package_type: str, component_id: str, author: object
    ) -> dict:
        """Override author metadata for an installed scene-library item.

        The package/image source stays untouched. Bundled components remain
        read-only, while installed packages and imported images may correct or
        customize their local attribution after installation.
        """

        if package_type not in PACKAGE_TYPES | IMAGE_LIBRARY_TYPES:
            raise ValueError("Invalid scene library item type.")
        if package_type == "background":
            component = self.get_background(component_id)
        elif package_type == "card":
            component = self.get_card(component_id)
        else:
            component = self.get_scene_image(package_type, component_id)
        if bool(component.get("built_in")):
            raise ValueError("Built-in scene components are read-only.")

        payload = self._read_library_metadata()
        items = payload.setdefault("items", {})
        key = self._library_metadata_key(package_type, component_id)
        entry = items.get(key) if isinstance(items.get(key), dict) else {}
        entry = dict(entry)
        entry["author"] = str(author or "").strip()[:160]
        items[key] = entry
        self._write_library_metadata(payload)

        if package_type == "background":
            return self.get_background(component_id)
        if package_type == "card":
            return self.get_card(component_id)
        return self.get_scene_image(package_type, component_id)

    def _remove_library_metadata(self, package_type: str, component_id: str) -> None:
        payload = self._read_library_metadata()
        items = payload.get("items", {})
        if not isinstance(items, dict):
            return
        key = self._library_metadata_key(package_type, component_id)
        if key not in items:
            return
        items.pop(key, None)
        self._write_library_metadata(payload)


    def list_scene_images(
        self,
        image_type: str | None = None,
        *,
        enabled_only: bool = False,
        keyword: str = "",
    ) -> list[dict]:
        if (
            image_type is not None
            and image_type not in IMAGE_LIBRARY_TYPES
        ):
            raise ValueError(
                "Image type must be background_image or card_image."
            )

        items: list[dict] = []
        seen_ids: set[str] = set()

        def add_payload(
            payload: dict,
            *,
            root: Path,
            source: str,
            apply_host_metadata: bool,
        ) -> None:
            for raw in payload.get("items", []):
                if not isinstance(raw, dict):
                    continue

                item = self._normalize_image_item_from_root(
                    raw,
                    root,
                    source,
                )
                if item is None:
                    continue

                item_id = str(item.get("id", ""))
                if not item_id or item_id in seen_ids:
                    continue

                if (
                    image_type is not None
                    and item["package_type"] != image_type
                ):
                    continue

                if enabled_only and not item["enabled"]:
                    continue

                if apply_host_metadata:
                    item = self._apply_library_metadata(item)

                requested_keyword = " ".join(
                    str(keyword or "").strip().split()
                ).casefold()

                if requested_keyword:
                    keywords = {
                        str(value).strip().casefold()
                        for value in item.get("keywords", [])
                        if str(value).strip()
                    }
                    if requested_keyword not in keywords:
                        continue

                seen_ids.add(item_id)
                items.append(item)

        # Guest wins over Host installed. There are no bundled scene-image
        # records; bundled component packages are handled separately below.
        if self.guest_root is not None:
            add_payload(
                self._guest_image_library(),
                root=self.guest_root,
                source="guest",
                apply_host_metadata=False,
            )

        add_payload(
            self._read_image_library(),
            root=self.installed_root,
            source="installed",
            apply_host_metadata=True,
        )

        return sorted(
            items,
            key=lambda item: (
                int(item.get("order", 1000)),
                str(item.get("name", "")).casefold(),
                str(item.get("id", "")),
            ),
        )

    def list_scene_image_keywords(self, image_type: str | None = None) -> list[str]:
        """Return unique scene-image keywords for filter dropdowns."""

        values: dict[str, str] = {}
        for item in self.list_scene_images(image_type):
            for keyword in item.get("keywords", []):
                cleaned = " ".join(str(keyword).strip().split())
                if cleaned:
                    values.setdefault(cleaned.casefold(), cleaned)
        return sorted(values.values(), key=str.casefold)

    def list_scene_visuals(
        self,
        role: str,
        *,
        enabled_only: bool = False,
        keyword: str = "",
    ) -> list[dict]:
        """Return package and image visuals compatible with one scene role."""

        if role not in PACKAGE_TYPES:
            raise ValueError("Visual role must be background or card.")

        packages = (
            self.list_backgrounds()
            if role == "background"
            else self.list_cards()
        )
        image_type = f"{role}_image"
        images = self.list_scene_images(image_type)

        requested_keyword = (
            " ".join(str(keyword or "").strip().split()).casefold()
        )

        visuals: list[dict] = []
        for raw in [*packages, *images]:
            item = dict(raw)

            if enabled_only and not bool(item.get("enabled", True)):
                continue

            if requested_keyword:
                keywords = {
                    str(value).strip().casefold()
                    for value in item.get("keywords", [])
                    if str(value).strip()
                }
                if requested_keyword not in keywords:
                    continue

            item["visual_role"] = role
            item["visual_kind"] = (
                "image"
                if str(item.get("package_type", "")) in IMAGE_LIBRARY_TYPES
                else "package"
            )
            visuals.append(item)

        return sorted(
            visuals,
            key=lambda item: (
                str(item.get("name", "")).casefold(),
                str(item.get("package_type", "")),
                str(item.get("id", "")),
            ),
        )

    def list_scene_visual_keywords(self, role: str) -> list[str]:
        """Return the combined package/image keyword pool for one role."""

        values: dict[str, str] = {}
        for item in self.list_scene_visuals(role):
            for keyword in item.get("keywords", []):
                cleaned = " ".join(str(keyword).strip().split())
                if cleaned:
                    values.setdefault(cleaned.casefold(), cleaned)
        return sorted(values.values(), key=str.casefold)

    def get_scene_image(self, image_type: str, image_id: str) -> dict:
        for item in self.list_scene_images(image_type):
            if item["id"] == image_id:
                return item
        raise KeyError(image_id)

    def scene_image_url(
        self,
        image_type: str,
        image_id: str,
    ) -> str:
        item = self.get_scene_image(
            image_type,
            image_id,
        )
        source = str(item.get("source", "installed"))
        if source not in {"guest", "installed"}:
            source = "installed"
        return (
            f"/component-assets/{source}/"
            f"{item['image_file']}"
        )

    def inspect_image_collection(self, archive_path: Path) -> dict:
        from .image_collections import read_collection
        with tempfile.TemporaryDirectory(prefix="crs-image-collection-") as folder:
            return read_collection(archive_path, Path(folder))

    def install_image_collection(self, archive_path: Path, *, replace_existing: bool = False) -> list[dict]:
        """Validate all images, then commit one batch; preserve local overrides."""
        from .image_collections import read_collection
        with tempfile.TemporaryDirectory(prefix="crs-image-collection-") as folder:
            staging = Path(folder)
            manifest = read_collection(archive_path, staging / "input")
            payload = self._read_image_library()
            items = [dict(raw) for raw in payload.get("items", []) if isinstance(raw, dict)]
            existing = {(raw.get("package_type"), raw.get("id")): raw for raw in items}
            changes = []
            imported = []
            root = self.installed_root.resolve()
            for incoming in manifest["items"]:
                role = incoming["type"] + "_image"
                key = (role, incoming["id"])
                previous = existing.get(key)
                if previous and not replace_existing:
                    continue
                relative = f"image_assets/{role}/{incoming['id']}{Path(incoming['image_file']).suffix.lower()}"
                target = self.installed_root / relative
                if not target.resolve().is_relative_to(root) or target.is_symlink():
                    raise ValueError("Image destination escapes the installed library.")
                if target.exists() and not previous:
                    raise FileExistsError(f"An image asset already exists for {incoming['id']}.")
                raw = {"id": incoming["id"], "package_type": role,
                       "name": (previous["name"] if previous and previous.get("name") != previous.get("published_title", previous.get("name")) else incoming["title"]),
                       "published_title": incoming["title"], "author": incoming["author"],
                       "description": incoming["description"], "keywords": incoming["keywords"],
                       "image_file": relative, "content_source": incoming["source"],
                       "license": incoming["license"], "attribution": incoming["attribution"],
                       "collection_id": manifest["id"], "collection_title": manifest["title"],
                       "collection_version": manifest["version"], "built_by": manifest["built_by"],
                       "width": incoming["width"], "height": incoming["height"],
                       "enabled": previous.get("enabled", False) if previous else False,
                       "order": previous.get("order", 1000) if previous else
                           1 + max((int(item.get("order", 0)) for item in items if item.get("package_type") == role), default=0)}
                if previous:
                    items[items.index(previous)] = raw
                else:
                    items.append(raw)
                imported.append(raw)
                changes.append((target, staging / "input" / incoming["image_file"]))
            backups = []
            try:
                for index, (target, source) in enumerate(changes):
                    backup = staging / f"backup-{index}" if target.exists() else None
                    if backup:
                        shutil.copyfile(target, backup)
                    backups.append((target, backup))
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target.with_suffix(target.suffix + ".tmp")
                    try:
                        shutil.copyfile(source, temporary)
                        temporary.replace(target)
                    finally:
                        temporary.unlink(missing_ok=True)
                if imported:
                    self._write_image_library({**payload, "items": items})
            except Exception:
                for target, backup in reversed(backups):
                    if backup:
                        shutil.copyfile(backup, target)
                    else:
                        target.unlink(missing_ok=True)
                raise
            return [self._apply_library_metadata(self._normalize_image_item(raw)) for raw in imported]

    def import_scene_image(
        self,
        source_path: Path,
        image_type: str,
        *,
        author: str = "",
        image_id_override: str | None = None,
        collection_metadata: dict | None = None,
    ) -> dict:
        if image_type not in IMAGE_LIBRARY_TYPES:
            raise ValueError("Image type must be background_image or card_image.")
        source_path = Path(source_path)
        if not source_path.is_file() or source_path.suffix.lower() not in IMAGE_ASSET_SUFFIXES:
            raise ValueError("Choose a PNG, JPG, JPEG, or WebP image.")
        if source_path.stat().st_size > 50 * 1024 * 1024:
            raise ValueError("Image files may not exceed 50 MB.")

        # Use the same pixel/format validation as image collections, before
        # creating a destination or changing library metadata.
        from .image_collections import image_dimensions
        with source_path.open("rb") as source:
            data = source.read(50 * 1024 * 1024 + 1)
        image_dimensions(data, source_path.suffix)

        role_folder = self.image_assets_root / image_type
        role_folder.mkdir(parents=True, exist_ok=True)

        if image_id_override is not None:
            image_id = str(
                image_id_override or ""
            ).strip().lower()
            if not ID_RE.fullmatch(image_id):
                raise ValueError(
                    "The imported image id is invalid."
                )

            existing_ids = {
                str(raw.get("id", ""))
                for raw in self._read_image_library().get(
                    "items",
                    [],
                )
                if (
                    isinstance(raw, dict)
                    and str(
                        raw.get("package_type", "")
                    ) == image_type
                )
            }
            if image_id in existing_ids:
                raise FileExistsError(
                    f"A scene image with id {image_id} "
                    "is already installed."
                )
        else:
            slug = re.sub(
                r"[^a-z0-9]+",
                "_",
                source_path.stem.casefold(),
            ).strip("_")
            slug = slug[:36] or "image"
            image_id = (
                f"{image_type}.{slug}."
                f"{uuid.uuid4().hex[:8]}"
            )

        target_name = (
            f"{image_id}{source_path.suffix.lower()}"
        )
        target = role_folder / target_name

        if target.exists():
            raise FileExistsError(
                f"A scene image with id {image_id} "
                "is already installed."
            )

        # Install the bytes we validated, even if the source changes meanwhile.
        target.write_bytes(data)

        current = self.list_scene_images(image_type)
        next_order = len(current) + 1
        item = {
            "id": image_id,
            "package_type": image_type,
            "name": source_path.stem,
            "author": str(author or "").strip(),
            "description": "",
            "keywords": [],
            "order": next_order,
            "enabled": True,
            "image_file": str(target.relative_to(self.installed_root).as_posix()),
            "image_path": str(target),
            "preview": str(target),
            "built_in": False,
            "source": "installed",
        }
        item.update({key: collection_metadata[key] for key in IMAGE_COLLECTION_FIELDS
                     if collection_metadata and key in collection_metadata})
        payload = self._read_image_library()
        raw_items = [raw for raw in payload.get("items", []) if isinstance(raw, dict)]
        raw_items.append({key: item.get(key, "") for key in (
            "id", "package_type", "name", "author", "description",
            "keywords", "order", "enabled", "image_file", *IMAGE_COLLECTION_FIELDS
        )})
        self._write_image_library({"format_version": 1, "items": raw_items})
        return item

    def update_scene_image(
        self, image_type: str, image_id: str, *, name: str | None = None,
        order: int | None = None, enabled: bool | None = None
    ) -> dict:
        if image_type not in IMAGE_LIBRARY_TYPES:
            raise ValueError("Image type must be background_image or card_image.")
        payload = self._read_image_library()
        found = False
        target_raw: dict | None = None
        for raw in payload.get("items", []):
            if not isinstance(raw, dict):
                continue
            if str(raw.get("package_type")) != image_type or str(raw.get("id")) != image_id:
                continue
            target_raw = raw
            if name is not None:
                cleaned_name = str(name).strip()
                if not cleaned_name:
                    raise ValueError("Image title cannot be empty.")
                raw["name"] = cleaned_name[:160]
            if enabled is not None:
                raw["enabled"] = bool(enabled)
            found = True
            break
        if not found or target_raw is None:
            raise KeyError(image_id)

        if order is not None:
            requested = max(1, min(9999, int(order)))
            self._compact_scene_image_orders(payload, image_type)
            peers = [
                raw for raw in payload.get("items", [])
                if isinstance(raw, dict) and str(raw.get("package_type")) == image_type
            ]
            peers.sort(
                key=lambda raw: (
                    max(1, min(9999, int(raw.get("order", 9999) or 9999))),
                    str(raw.get("name", "")).casefold(),
                    str(raw.get("id", "")),
                )
            )
            peers = [raw for raw in peers if str(raw.get("id")) != image_id]
            insert_at = max(0, min(requested - 1, len(peers)))
            peers.insert(insert_at, target_raw)
            for index, raw in enumerate(peers, start=1):
                raw["order"] = index
        else:
            self._compact_scene_image_orders(payload, image_type)

        self._write_image_library(payload)
        return self.get_scene_image(image_type, image_id)

    @staticmethod
    def _compact_scene_image_orders(payload: dict, image_type: str) -> None:
        peers = [
            raw for raw in payload.get("items", [])
            if isinstance(raw, dict) and str(raw.get("package_type")) == image_type
        ]
        def _order(raw: dict) -> int:
            try:
                return max(1, min(9999, int(raw.get("order", 9999))))
            except (TypeError, ValueError):
                return 9999
        peers.sort(
            key=lambda raw: (
                _order(raw),
                str(raw.get("name", "")).casefold(),
                str(raw.get("id", "")),
            )
        )
        for index, raw in enumerate(peers, start=1):
            raw["order"] = index

    def remove_scene_image(self, image_type: str, image_id: str) -> None:
        if image_type not in IMAGE_LIBRARY_TYPES:
            raise ValueError("Image type must be background_image or card_image.")
        payload = self._read_image_library()
        kept: list[dict] = []
        removed: dict | None = None
        for raw in payload.get("items", []):
            if (
                isinstance(raw, dict)
                and str(raw.get("package_type")) == image_type
                and str(raw.get("id")) == image_id
            ):
                removed = raw
                continue
            if isinstance(raw, dict):
                kept.append(raw)
        if removed is None:
            return
        relative = Path(str(removed.get("image_file", "")))
        if not relative.is_absolute() and ".." not in relative.parts:
            try:
                (self.installed_root / relative).unlink(missing_ok=True)
            except OSError:
                pass
        payload = {"format_version": 1, "items": kept}
        self._compact_scene_image_orders(payload, image_type)
        self._write_image_library(payload)
        self._remove_library_metadata(image_type, image_id)

    def _read_image_library(self) -> dict:
        return self._read_image_library_path(
            self.image_library_path
        )

    def _write_image_library(self, payload: dict) -> None:
        self.image_library_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.image_library_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.image_library_path)

    def _normalize_image_item_from_root(
        self,
        raw: dict,
        root: Path,
        source: str,
    ) -> dict | None:
        image_type = str(raw.get("package_type", "")).strip()
        image_id = str(raw.get("id", "")).strip()

        if image_type not in IMAGE_LIBRARY_TYPES or not image_id:
            return None

        relative = Path(str(raw.get("image_file", "")))
        if relative.is_absolute() or ".." in relative.parts:
            return None

        image_path = Path(root) / relative
        if (
            image_path.suffix.lower() not in IMAGE_ASSET_SUFFIXES
            or not image_path.is_file()
        ):
            return None

        try:
            order = max(
                1,
                min(9999, int(raw.get("order", 1000))),
            )
        except (TypeError, ValueError):
            order = 1000

        return {
            "id": image_id,
            "package_type": image_type,
            "name": (
                str(
                    raw.get(
                        "name",
                        image_path.stem,
                    )
                ).strip()
                or image_path.stem
            ),
            "author": str(raw.get("author", "")).strip(),
            "description": str(raw.get("description", "")).strip(),
            "keywords": self.normalize_keywords(
                raw.get("keywords", [])
            ),
            "order": order,
            "enabled": bool(raw.get("enabled", True)),
            "image_file": relative.as_posix(),
            "image_path": str(image_path),
            "preview": str(image_path),
            "built_in": False,
            "source": str(source),
            "guest": str(source) == "guest",
            **{key: raw[key] for key in IMAGE_COLLECTION_FIELDS if key in raw},
        }

    def _normalize_image_item(
        self,
        raw: dict,
    ) -> dict | None:
        return self._normalize_image_item_from_root(
            raw,
            self.installed_root,
            "installed",
        )

    def list_backgrounds(self) -> list[dict]:
        return self._list("background")

    def list_cards(self) -> list[dict]:
        return self._list("card")

    def _list(
        self,
        package_type: str,
    ) -> list[dict]:
        items: list[dict] = []
        seen_ids: set[str] = set()

        # Bundled CRS components can never be shadowed.
        for manifest_path in sorted(
            self._bundled_type_root(
                package_type
            ).glob("*/manifest.json")
        ):
            try:
                component = self._read_manifest(
                    manifest_path,
                    package_type,
                    built_in=True,
                )
                component = self._apply_library_metadata(
                    component
                )
                items.append(component)
                seen_ids.add(component["id"])
            except (
                OSError,
                ValueError,
                json.JSONDecodeError,
            ):
                continue

        # Temporary Guest packages shadow user-installed Host packages.
        guest_root = self._guest_type_root(package_type)
        if guest_root is not None:
            for manifest_path in sorted(
                guest_root.glob("*/manifest.json")
            ):
                try:
                    component = self._read_manifest(
                        manifest_path,
                        package_type,
                        built_in=False,
                    )
                    component["source"] = "guest"
                    component["guest"] = True

                    if component["id"] in seen_ids:
                        continue

                    items.append(component)
                    seen_ids.add(component["id"])
                except (
                    OSError,
                    ValueError,
                    json.JSONDecodeError,
                ):
                    continue

        for manifest_path in sorted(
            self._type_root(
                package_type
            ).glob("*/manifest.json")
        ):
            try:
                component = self._read_manifest(
                    manifest_path,
                    package_type,
                    built_in=False,
                )

                if component["id"] in seen_ids:
                    continue

                items.append(
                    self._apply_library_metadata(
                        component
                    )
                )
                seen_ids.add(component["id"])
            except (
                OSError,
                ValueError,
                json.JSONDecodeError,
            ):
                continue

        source_rank = {
            "bundled": 0,
            "guest": 1,
            "installed": 2,
        }

        return sorted(
            items,
            key=lambda item: (
                source_rank.get(
                    str(item.get("source", "")),
                    9,
                ),
                int(item.get("order", 1000)),
                str(item.get("name", "")).casefold(),
            ),
        )

    def get_background(self, component_id: str) -> dict:
        return self._get("background", component_id)

    def get_card(self, component_id: str) -> dict:
        return self._get("card", component_id)

    def _get(
        self,
        package_type: str,
        component_id: str,
    ) -> dict:
        # Bundled CRS IDs are reserved and always win.
        bundled_manifest = (
            self._bundled_type_root(package_type)
            / component_id
            / "manifest.json"
        )
        if bundled_manifest.is_file():
            return self._apply_library_metadata(
                self._read_manifest(
                    bundled_manifest,
                    package_type,
                    built_in=True,
                )
            )

        guest_root = self._guest_type_root(package_type)
        if guest_root is not None:
            guest_manifest = (
                guest_root
                / component_id
                / "manifest.json"
            )
            if guest_manifest.is_file():
                component = self._read_manifest(
                    guest_manifest,
                    package_type,
                    built_in=False,
                )
                component["source"] = "guest"
                component["guest"] = True
                return component

        installed_manifest = (
            self._type_root(package_type)
            / component_id
            / "manifest.json"
        )
        if installed_manifest.is_file():
            return self._apply_library_metadata(
                self._read_manifest(
                    installed_manifest,
                    package_type,
                    built_in=False,
                )
            )

        raise KeyError(component_id)

    def _read_manifest(self, manifest_path: Path, package_type: str, *, built_in: bool) -> dict:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        component = self._validate_manifest(
            manifest,
            manifest_path.parent,
            package_type,
            built_in=built_in,
            allow_native=built_in,
        )
        if not built_in:
            origin = normalize_package_origin(manifest.get("_crs_package_origin"), kind=package_type)
            if origin is not None:
                component["package_origin"] = origin
        return component

    def _bundled_ids(self, package_type: str) -> set[str]:
        return {
            item["id"]
            for item in self._list(package_type)
            if item.get("built_in")
        }

    def install(
        self,
        package_path: Path,
        expected_type: str | None = None,
        *,
        component_id_override: str | None = None,
        replace: bool = False,
        install_copy: bool = False,
        display_name: str | None = None,
    ) -> dict:
        if install_copy and (replace or component_id_override):
            raise ValueError("Install a copy cannot also replace or override an installed id.")
        if (install_copy or display_name is not None) and self.guest_root is not None:
            raise ValueError("Close the Guest service before installing Host package copies.")
        if display_name is not None:
            display_name = str(display_name).strip()
            if not display_name or len(display_name) > 160:
                raise ValueError("Copy names must contain 1 to 160 characters.")
        package_path = Path(package_path)
        if not package_path.is_file():
            raise ValueError("The selected scene component package does not exist.")
        if package_path.stat().st_size > 50 * 1024 * 1024:
            raise ValueError("Scene component packages may not exceed 50 MB.")

        with tempfile.TemporaryDirectory(prefix="chi-rho-scene-component-") as temp_dir:
            extracted = Path(temp_dir) / "package"
            extracted.mkdir()
            with zipfile.ZipFile(package_path) as archive:
                total_size = 0
                for info in archive.infolist():
                    relative = Path(info.filename)
                    if (relative.is_absolute() or ".." in relative.parts
                            or "\\" in info.filename or ":" in info.filename
                            or stat.S_ISLNK(info.external_attr >> 16)):
                        raise ValueError("The package contains an unsafe path.")
                    total_size += int(info.file_size)
                    if total_size > 100 * 1024 * 1024:
                        raise ValueError("The expanded package may not exceed 100 MB.")
                    if relative.parts and relative.parts[0].startswith("."):
                        raise ValueError("Hidden top-level package paths are not allowed.")
                    if not info.is_dir():
                        suffix = relative.suffix.lower()
                        if suffix in FORBIDDEN_SUFFIXES:
                            raise ValueError(f"Executable or native-code files are not allowed: {relative}")
                        is_readme = relative.name.casefold() in {"readme.md", "readme.txt"}
                        is_rights_doc = (
                            relative.name.casefold() in {"license.md", "notice.md"}
                            and len(relative.parts) <= 2
                        )
                        if is_rights_doc and info.file_size > 2 * 1024 * 1024:
                            raise ValueError(f"Package rights document is too large: {relative}")
                        if suffix and suffix not in ALLOWED_ASSET_SUFFIXES and not is_readme and not is_rights_doc:
                            raise ValueError(f"Unsupported package asset type: {relative}")
                archive.extractall(extracted)

            manifest_path = extracted / "manifest.json"
            if not manifest_path.is_file():
                candidates = list(extracted.glob("*/manifest.json"))
                if len(candidates) != 1:
                    raise ValueError("The package must contain manifest.json.")
                manifest_path = candidates[0]
                extracted = manifest_path.parent

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            package_type = str(manifest.get("package_type", "")).strip().lower()
            if expected_type and package_type != expected_type:
                raise ValueError(
                    f"This is a {package_type or 'unknown'} package, not a {expected_type} package."
                )
            validated = self._validate_manifest(manifest, extracted, expected_type)
            # Always derive origin from the validated incoming manifest, never
            # from package-authored host installation metadata.
            origin = make_package_origin(validated["package_type"], validated["id"],
                                         validated["version"], validated["name"])
            reserved_ids = self._bundled_ids(validated["package_type"])
            if install_copy:
                stem = validated["id"][:25].rstrip(".-_")
                component_id_override = f"{stem}.copy.{uuid.uuid4().hex}"
            if component_id_override:
                overridden = str(component_id_override).strip().lower()
                if not ID_RE.fullmatch(overridden) or overridden in reserved_ids:
                    raise ValueError(
                        "The new package id must use lowercase letters, numbers, dots, dashes, or underscores and must not match a bundled id."
                    )
                validated["id"] = overridden
            elif validated["id"] in reserved_ids:
                raise ValueError("A user-installed package cannot replace a bundled component id.")

            target_root = self._type_root(validated["package_type"])
            target = target_root / validated["id"]
            if target.exists() and not replace:
                raise FileExistsError(
                    f"A scene component with id {validated['id']} is already installed."
                )
            metadata = None
            if display_name is not None:
                metadata = self._read_library_metadata()
                key = self._library_metadata_key(validated["package_type"], validated["id"])
                entry = metadata.setdefault("items", {}).get(key, {})
                entry = dict(entry) if isinstance(entry, dict) else {}
                entry["name"] = display_name
                metadata["items"][key] = entry
            commit = (lambda: self._commit_library_metadata(metadata)) if metadata is not None else None
            with staged_package_directory(target, replace=replace, on_commit=commit) as staging:
                shutil.copytree(extracted, staging, dirs_exist_ok=True)
                installed_manifest = dict(manifest)
                installed_manifest["id"] = validated["id"]
                installed_manifest.pop("built_in", None)
                installed_manifest["_crs_package_origin"] = origin
                (staging / "manifest.json").write_text(
                    json.dumps(installed_manifest, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                self._read_manifest(staging / "manifest.json", validated["package_type"], built_in=False)
            return self._get(validated["package_type"], validated["id"])

    def adopt_portable_visual_root(
        self,
        source_root: Path,
        *,
        required_ids: dict[str, set[str]] | None = None,
    ) -> dict:
        """Adopt selected portable Service Plan visuals into Host storage.

        Existing Host/bundled IDs always win. Local adoption never replaces
        an installed visual. Guest mode remains the path that intentionally
        permits a foreign visual to shadow a Host ID temporarily.
        """
        source_root = Path(
            source_root
        ).expanduser().resolve()

        warnings: list[str] = []
        conflicts: list[dict] = []
        imported = 0

        if not source_root.is_dir():
            return {
                "imported": 0,
                "warnings": [],
            }

        visual_types = {
            "background",
            "card",
            "background_image",
            "card_image",
        }

        requested: dict[str, set[str]] | None

        if required_ids is None:
            requested = None
        else:
            requested = {
                package_type: {
                    str(value).strip()
                    for value in required_ids.get(
                        package_type,
                        set(),
                    )
                    if str(value).strip()
                }
                for package_type in visual_types
            }

        def wanted(
            package_type: str,
            visual_id: str,
        ) -> bool:
            return (
                requested is None
                or visual_id
                in requested.get(package_type, set())
            )

        component_metadata: dict[
            tuple[str, str], dict
        ] = {}

        metadata_path = (
            source_root
            / "guest_component_metadata.json"
        )

        if metadata_path.is_file():
            try:
                metadata_payload = json.loads(
                    metadata_path.read_text(
                        encoding="utf-8"
                    )
                )
                raw_items = (
                    metadata_payload.get("items", [])
                    if isinstance(
                        metadata_payload,
                        dict,
                    )
                    else []
                )
                if isinstance(raw_items, list):
                    for raw in raw_items:
                        if not isinstance(raw, dict):
                            continue
                        package_type = str(
                            raw.get(
                                "package_type",
                                "",
                            )
                        ).strip().casefold()
                        visual_id = str(
                            raw.get("id", "")
                        ).strip()
                        metadata = raw.get(
                            "metadata",
                            {},
                        )
                        if (
                            package_type
                            in {"background", "card"}
                            and visual_id
                            and isinstance(
                                metadata,
                                dict,
                            )
                        ):
                            component_metadata[
                                (
                                    package_type,
                                    visual_id,
                                )
                            ] = dict(metadata)
            except (
                OSError,
                ValueError,
                json.JSONDecodeError,
            ) as error:
                warnings.append(
                    "Could not read packaged visual "
                    f"metadata: {error}"
                )

        def local_component_exists(
            package_type: str,
            visual_id: str,
        ) -> bool:
            return (
                (
                    self._bundled_type_root(
                        package_type
                    )
                    / visual_id
                    / "manifest.json"
                ).is_file()
                or (
                    self._type_root(package_type)
                    / visual_id
                    / "manifest.json"
                ).is_file()
            )

        with tempfile.TemporaryDirectory(
            prefix="chi-rho-adopt-visual-"
        ) as directory:
            package_temp = Path(directory)

            for package_type in (
                "background",
                "card",
            ):
                type_root = (
                    source_root
                    / f"{package_type}s"
                )

                if not type_root.is_dir():
                    continue

                for manifest_path in sorted(
                    type_root.glob(
                        "*/manifest.json"
                    )
                ):
                    try:
                        raw_manifest = json.loads(
                            manifest_path.read_text(
                                encoding="utf-8"
                            )
                        )

                        visual_id = str(
                            raw_manifest.get(
                                "id",
                                "",
                            )
                        ).strip()

                        if (
                            not visual_id
                            or not wanted(
                                package_type,
                                visual_id,
                            )
                        ):
                            continue

                        if not ID_RE.fullmatch(
                            visual_id
                        ):
                            raise ValueError(
                                "invalid visual id"
                            )

                        # Local resources are authoritative. Never replace
                        # an existing Host or bundled ID.
                        if local_component_exists(
                            package_type,
                            visual_id,
                        ):
                            try:
                                existing_component = self._get(
                                    package_type,
                                    visual_id,
                                )
                            except KeyError:
                                existing_component = {}

                            conflicts.append(
                                {
                                    "package_type": package_type,
                                    "id": visual_id,
                                    "name": (
                                        str(
                                            existing_component.get(
                                                "name",
                                                "",
                                            )
                                        ).strip()
                                        or visual_id
                                    ),
                                }
                            )
                            continue

                        package_root = (
                            manifest_path.parent
                        )
                        package_zip = (
                            package_temp
                            / (
                                f"{package_type}-"
                                f"{uuid.uuid4().hex}.zip"
                            )
                        )

                        with zipfile.ZipFile(
                            package_zip,
                            "w",
                            compression=(
                                zipfile.ZIP_DEFLATED
                            ),
                        ) as archive:
                            for source in sorted(
                                package_root.rglob("*")
                            ):
                                if (
                                    not source.is_file()
                                    or source.is_symlink()
                                ):
                                    continue
                                archive.write(
                                    source,
                                    source.relative_to(
                                        package_root
                                    ).as_posix(),
                                )

                        self.install(
                            package_zip,
                            expected_type=package_type,
                        )
                        imported += 1

                        metadata = (
                            component_metadata.get(
                                (
                                    package_type,
                                    visual_id,
                                ),
                                {},
                            )
                        )

                        if metadata:
                            kwargs = {}

                            name = str(
                                metadata.get(
                                    "name",
                                    "",
                                )
                            ).strip()
                            if name:
                                kwargs["name"] = name

                            for field in (
                                "author",
                                "description",
                                "keywords",
                                "enabled",
                            ):
                                if field in metadata:
                                    kwargs[field] = (
                                        metadata[field]
                                    )

                            if kwargs:
                                self.update_component_metadata(
                                    package_type,
                                    visual_id,
                                    **kwargs,
                                )

                            if (
                                package_type
                                in PACKAGE_TYPES
                                and isinstance(
                                    metadata.get(
                                        "visual_defaults"
                                    ),
                                    dict,
                                )
                            ):
                                self.update_component_visual_defaults(
                                    package_type,
                                    visual_id,
                                    metadata[
                                        "visual_defaults"
                                    ],
                                )

                    except (
                        OSError,
                        ValueError,
                        KeyError,
                        json.JSONDecodeError,
                        zipfile.BadZipFile,
                    ) as error:
                        warnings.append(
                            "Could not adopt packaged "
                            f"{package_type} "
                            f"{manifest_path.parent.name}: "
                            f"{error}"
                        )

        image_payload = self._read_image_library_path(
            source_root / "image_library.json"
        )

        for raw in image_payload.get(
            "items",
            [],
        ):
            if not isinstance(raw, dict):
                continue

            image_type = str(
                raw.get("package_type", "")
            ).strip()
            visual_id = str(
                raw.get("id", "")
            ).strip()

            if (
                image_type
                not in {
                    "background_image",
                    "card_image",
                }
                or not visual_id
                or not wanted(
                    image_type,
                    visual_id,
                )
            ):
                continue

            existing = {
                str(value.get("id", "")): value
                for value
                in self._read_image_library().get(
                    "items",
                    [],
                )
                if (
                    isinstance(value, dict)
                    and str(
                        value.get(
                            "package_type",
                            "",
                        )
                    ) == image_type
                )
            }

            # Existing Host image IDs remain authoritative.
            if visual_id in existing:
                existing_image = existing[visual_id]
                conflicts.append(
                    {
                        "package_type": image_type,
                        "id": visual_id,
                        "name": (
                            str(
                                existing_image.get(
                                    "name",
                                    "",
                                )
                            ).strip()
                            or visual_id
                        ),
                    }
                )
                continue

            relative = Path(
                str(
                    raw.get(
                        "image_file",
                        "",
                    )
                )
            )

            if (
                relative.is_absolute()
                or ".." in relative.parts
            ):
                warnings.append(
                    "Could not adopt packaged image "
                    f"{visual_id}: unsafe path."
                )
                continue

            source_path = (
                source_root / relative
            )

            try:
                self.import_scene_image(
                    source_path,
                    image_type,
                    author=str(
                        raw.get(
                            "author",
                            "",
                        )
                    ).strip(),
                    image_id_override=visual_id,
                    collection_metadata=raw,
                )
                imported += 1

                kwargs = {}

                name = str(
                    raw.get("name", "")
                ).strip()
                if name:
                    kwargs["name"] = name

                for field in (
                    "author",
                    "description",
                    "keywords",
                    "enabled",
                ):
                    if field in raw:
                        kwargs[field] = raw[field]

                if kwargs:
                    self.update_component_metadata(
                        image_type,
                        visual_id,
                        **kwargs,
                    )

            except (
                OSError,
                ValueError,
                KeyError,
            ) as error:
                warnings.append(
                    "Could not adopt packaged image "
                    f"{visual_id}: {error}"
                )

        return {
            "imported": imported,
            "warnings": warnings,
            "conflicts": conflicts,
        }

    def remove(self, package_type: str, component_id: str) -> None:
        if package_type not in PACKAGE_TYPES or not ID_RE.fullmatch(component_id):
            raise ValueError("Invalid scene component identifier.")
        try:
            component = self._get(package_type, component_id)
        except KeyError:
            return
        if component.get("built_in"):
            raise ValueError("Bundled scene components cannot be removed.")
        target = self._type_root(package_type) / component_id
        if target.is_dir():
            shutil.rmtree(target)
        self._remove_library_metadata(package_type, component_id)


    def remove_guest(self, package_type: str, component_id: str) -> None:
        """Remove only a temporary Guest visual without touching Host storage."""

        if self.guest_root is None:
            raise ValueError("No Guest visual library is mounted.")

        component_id = str(component_id or "").strip()
        if not ID_RE.fullmatch(component_id):
            raise ValueError("Invalid scene component identifier.")

        if package_type in PACKAGE_TYPES:
            guest_type_root = self._guest_type_root(package_type)
            if guest_type_root is None:
                raise ValueError("No Guest visual library is mounted.")

            target = guest_type_root / component_id
            if target.is_dir():
                shutil.rmtree(target)

            # Portable plans may carry operator metadata beside Guest packages.
            metadata_path = self.guest_root / "guest_component_metadata.json"
            if metadata_path.is_file():
                try:
                    payload = json.loads(
                        metadata_path.read_text(encoding="utf-8")
                    )
                except (OSError, ValueError, json.JSONDecodeError):
                    payload = {
                        "format": "chi-rho-guest-component-metadata",
                        "items": [],
                    }

                raw_items = (
                    payload.get("items", [])
                    if isinstance(payload, dict)
                    else []
                )
                kept = [
                    raw
                    for raw in raw_items
                    if not (
                        isinstance(raw, dict)
                        and str(raw.get("package_type", "")) == package_type
                        and str(raw.get("id", "")) == component_id
                    )
                ]

                if not isinstance(payload, dict):
                    payload = {}
                payload["format"] = "chi-rho-guest-component-metadata"
                payload["items"] = kept

                temporary = metadata_path.with_suffix(".json.tmp")
                temporary.write_text(
                    json.dumps(
                        payload,
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                temporary.replace(metadata_path)
            return

        if package_type in IMAGE_LIBRARY_TYPES:
            payload = self._guest_image_library()
            kept: list[dict] = []
            removed: dict | None = None

            for raw in payload.get("items", []):
                if (
                    isinstance(raw, dict)
                    and str(raw.get("package_type", "")) == package_type
                    and str(raw.get("id", "")) == component_id
                ):
                    removed = raw
                    continue
                if isinstance(raw, dict):
                    kept.append(raw)

            if removed is None:
                return

            relative = Path(str(removed.get("image_file", "")))
            if not relative.is_absolute() and ".." not in relative.parts:
                try:
                    (self.guest_root / relative).unlink(missing_ok=True)
                except OSError:
                    pass

            updated = {
                "format_version": 1,
                "items": kept,
            }
            self._compact_scene_image_orders(
                updated,
                package_type,
            )

            library_path = self.guest_root / "image_library.json"
            library_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = library_path.with_suffix(".json.tmp")
            temporary.write_text(
                json.dumps(
                    updated,
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            temporary.replace(library_path)
            return

        raise ValueError("Invalid scene library item type.")

    def component_package_root(self, component: dict) -> Path | None:
        """Resolve Help using the same bundled/Guest/installed source as the component."""
        package_type = str(component.get("package_type", ""))
        component_id = str(component.get("id", ""))
        if package_type not in PACKAGE_TYPES or not ID_RE.fullmatch(component_id):
            return None
        source = component.get("source")
        if source == "bundled":
            base = self._bundled_type_root(package_type)
        elif source == "guest":
            base = self._guest_type_root(package_type)
        elif source == "installed":
            base = self._type_root(package_type)
        else:
            return None
        if base is None:
            return None
        path = base / component_id
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
                return None
        except (OSError, RuntimeError):
            return None
        return path

    def component_urls(
        self,
        package_type: str,
        component_id: str,
    ) -> dict:
        component = self._get(
            package_type,
            component_id,
        )

        if component.get("native_renderer"):
            return {
                "id": component_id,
                "stylesheet_url": "",
                "fragment_url": "",
                "script_url": "",
                "capabilities": component.get(
                    "capabilities",
                    {},
                ),
            }

        source = str(
            component.get(
                "source",
                "bundled"
                if component.get("built_in")
                else "installed",
            )
        )

        if source not in {
            "bundled",
            "guest",
            "installed",
        }:
            source = "installed"

        if component.get("render_mode") == "html_css":
            return {
                "id": component_id, "stylesheet_url": "", "fragment_url": "",
                "script_url": f"/component-html/{source}/{package_type}s/{component_id}",
                "capabilities": component.get("capabilities", {}),
            }

        if component.get("worker_script"):
            return {
                "id": component_id,
                "stylesheet_url": "",
                "fragment_url": "",
                "script_url": f"/component-worker/{source}/{package_type}s/{component_id}/{component['worker_script']}",
                "capabilities": component.get("capabilities", {}),
            }

        raise ValueError(
            "Background and Card packages must use confined HTML/CSS or a Canvas worker."
        )

    def _type_root(self, package_type: str) -> Path:
        if package_type == "background":
            return self.backgrounds_root
        if package_type == "card":
            return self.cards_root
        raise ValueError("Scene component type must be background or card.")

    def _bundled_type_root(self, package_type: str) -> Path:
        if package_type == "background":
            return self.bundled_backgrounds_root
        if package_type == "card":
            return self.bundled_cards_root
        raise ValueError("Scene component type must be background or card.")

    @staticmethod
    def _safe_optional_file(root: Path, value: object, suffixes: tuple[str, ...]) -> str:
        path_value = str(value or "").strip()
        if not path_value:
            return ""
        relative = Path(path_value)
        if (relative.is_absolute() or ".." in relative.parts
                or "\\" in path_value or ":" in path_value
                or (root / relative).is_symlink()
                or not (root / relative).resolve().is_relative_to(root.resolve())):
            raise ValueError("A package asset path is invalid.")
        if relative.suffix.lower() not in suffixes or not (root / relative).is_file():
            raise ValueError(f"The package asset is missing: {path_value}")
        return path_value

    @classmethod
    def _validate_manifest(
        cls,
        manifest: dict,
        root: Path,
        expected_type: str | None = None,
        *,
        built_in: bool = False,
        allow_native: bool = False,
    ) -> dict:
        if not isinstance(manifest, dict):
            raise ValueError("Scene component manifest must be a JSON object.")
        if int(manifest.get("format_version", 1)) != 1:
            raise ValueError("Only scene component format version 1 is supported.")
        package_type = str(manifest.get("package_type", "")).strip().lower()
        if package_type not in PACKAGE_TYPES:
            raise ValueError("package_type must be background or card.")
        if expected_type and package_type != expected_type:
            raise ValueError(f"Expected a {expected_type} package.")
        component_id = str(manifest.get("id", "")).strip().lower()
        if not ID_RE.fullmatch(component_id):
            raise ValueError(
                "The package id must use lowercase letters, numbers, dots, dashes, or underscores."
            )

        native_renderer = bool(manifest.get("native_renderer", False))
        if native_renderer and not allow_native:
            raise ValueError("native_renderer is reserved for bundled Chi Rho Studio components.")
        render_mode = str(manifest.get("render_mode", ""))
        if manifest.get("script"):
            raise ValueError("Background and Card page scripts are not supported. Use a Canvas worker for Background JavaScript.")
        if render_mode not in {"", "html_css"}:
            raise ValueError("Background and Card host-page rendering is not supported. Use render_mode: html_css or worker_script.")
        if not native_renderer and not manifest.get("worker_script") and render_mode != "html_css":
            raise ValueError("Background and Card packages require render_mode: html_css for script-free decorations, or worker_script for Canvas Backgrounds.")
        validate_component_resources(root)
        worker_script = cls._safe_optional_file(root, manifest.get("worker_script", ""), (".js",))
        if worker_script and (package_type != "background" or native_renderer
                              or manifest.get("script") or manifest.get("fragment") or manifest.get("stylesheet")):
            raise ValueError("Experimental worker backgrounds cannot include host CSS, fragments, or page scripts.")
        stylesheet_default = "" if native_renderer or worker_script else "style.css"
        stylesheet = cls._safe_optional_file(
            root, manifest.get("stylesheet", stylesheet_default), (".css",)
        )
        if not stylesheet and not native_renderer and not worker_script:
            raise ValueError("The package must include a CSS stylesheet.")
        fragment = cls._safe_optional_file(root, manifest.get("fragment", ""), (".html", ".htm"))
        script = cls._safe_optional_file(root, manifest.get("script", ""), (".js",))
        preview = cls._safe_optional_file(
            root, manifest.get("preview", ""), (".png", ".jpg", ".jpeg", ".webp", ".svg")
        )

        if fragment:
            fragment_text = (root / fragment).read_text(encoding="utf-8", errors="replace")
            if re.search(
                r"<\s*script\b|\bon[a-z]+\s*=|javascript\s*:",
                fragment_text,
                flags=re.IGNORECASE,
            ):
                raise ValueError(
                    "HTML fragments may not contain scripts, inline event handlers, or javascript: URLs. Declare JavaScript in the manifest script field so the installer can warn the user."
                )

        if render_mode == "html_css":
            from .component_html import package_snapshot
            package_snapshot(root, manifest)

        referenced_theme_variables: list[str] = []
        if stylesheet:
            stylesheet_text = (root / stylesheet).read_text(encoding="utf-8", errors="replace")
            referenced_theme_variables = sorted(
                set(re.findall(r"var\(\s*(--crs-[a-z0-9-]+)", stylesheet_text, flags=re.IGNORECASE))
            )
        declared_theme_variables = manifest.get("theme_variables", [])
        if not isinstance(declared_theme_variables, list):
            declared_theme_variables = []
        declared_theme_variables = sorted({
            str(value).strip().lower()
            for value in declared_theme_variables
            if str(value).strip().lower().startswith("--crs-")
        })
        used_theme_variables = sorted(set(referenced_theme_variables) | set(declared_theme_variables))
        declared_compatibility = str(manifest.get("theme_compatibility", "")).strip().lower()
        if native_renderer and declared_compatibility in {"full", "limited"}:
            theme_compatibility = declared_compatibility
        else:
            theme_compatibility = (
                "full"
                if referenced_theme_variables
                and all(value in OFFICIAL_THEME_VARIABLES for value in referenced_theme_variables)
                else "limited"
            )

        capabilities = manifest.get("capabilities", {})
        if not isinstance(capabilities, dict):
            capabilities = {}
        motion_modes = [
            str(value) for value in capabilities.get("motion_modes", [])
            if str(value) in {"scroll", "orbital"}
        ]
        directions = [
            str(value) for value in capabilities.get("directions", [])
            if str(value) in {
                "left_to_right", "right_to_left", "up_to_down", "down_to_up",
                "clockwise", "counterclockwise",
            }
        ]
        safe_region = str(capabilities.get("safe_region", "full-frame-safe")).strip().lower()
        if safe_region not in {
            "center", "center-wide", "upper-center", "lower-detail",
            "edge-detail", "full-frame-safe",
        }:
            safe_region = "full-frame-safe"
        recommended_dimming = max(0, min(80, int(capabilities.get("recommended_dimming", 20))))
        animation = bool(capabilities.get("animation", bool(motion_modes)))
        try:
            angle_max = max(0, min(45, int(capabilities.get("angle_max", 45))))
        except (TypeError, ValueError, OverflowError):
            angle_max = 45
        normalized_capabilities = {
            "slant": bool(capabilities.get("slant", False)),
            "angle_max": angle_max,
            "transparent": bool(capabilities.get("transparent", False)),
            "animation": animation,
            "static_mode": bool(capabilities.get("static_mode", True)),
            "reduced_motion": bool(capabilities.get("reduced_motion", animation)),
            "intensity": bool(capabilities.get("intensity", False)),
            "flare_intensity": bool(capabilities.get("flare_intensity", False)),
            "rotation": bool(capabilities.get("rotation", False)),
            "opening_size": bool(capabilities.get("opening_size", False)),
            "color": bool(capabilities.get("color", False)),
            "theme_colors": bool(capabilities.get("theme_colors", theme_compatibility == "full")),
            "automatic_dimming": bool(capabilities.get("automatic_dimming", False)),
            "recommended_dimming": recommended_dimming,
            "safe_region": safe_region,
            "motion_modes": motion_modes,
            "directions": directions,
            "angle": bool(capabilities.get("angle", False)),
            "speed": bool(capabilities.get("speed", bool(motion_modes))),
            "travel": bool(capabilities.get("travel", False)),
        }

        if package_type == "card":
            normalized_capabilities = {
                key: bool(capabilities.get(key, False)) for key in ("blur", "frost", "ice_coverage")
            }

        return {
            "format_version": 1,
            "package_type": package_type,
            "id": component_id,
            "name": str(manifest.get("name", component_id)).strip() or component_id,
            "version": str(manifest.get("version", "1.0.0")).strip() or "1.0.0",
            "author": str(manifest.get("author", "Unknown")).strip() or "Unknown",
            "description": str(manifest.get("description", "")).strip(),
            "keywords": cls.normalize_keywords(manifest.get("keywords", [])),
            "performance": {"graphics_demand": cls.graphics_demand(manifest)},
            "order": int(manifest.get("order", 1000)),
            "stylesheet": stylesheet,
            "fragment": fragment,
            "script": script,
            "worker_script": worker_script,
            "render_mode": render_mode,
            "preview": preview,
            "theme_variables": used_theme_variables,
            "theme_compatibility": theme_compatibility,
            "capabilities": normalized_capabilities,
            "visual_defaults": dict(manifest.get("visual_defaults", {})) if isinstance(manifest.get("visual_defaults"), dict) else {},
            "thumbnail_values": dict(manifest.get("thumbnail_values", {})) if isinstance(manifest.get("thumbnail_values"), dict) else {},
            "native_renderer": native_renderer,
            "built_in": built_in,
            "source": "bundled" if built_in else "installed",
        }
