from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any

from . import application_settings
from .download_messages import DownloadValidationError
from .package_file_filters import with_package_filter_alias

DEFAULT_LOCALE = "en-US"
BUILTIN_LOCALES = frozenset({"en-US"})
LOCALE_FORMAT_VERSION = 3

def _locale_code(value: object) -> str | None:
    if isinstance(value, str) and value and value == value.strip() and not any(
        character in value for character in ("/", "\\", ":", "\0")
    ):
        return value
    return None


def read_workspace_locale(session_path: Path) -> str | None:
    """Read the legacy selection. An unreadable session can be retried later."""
    try:
        saved = json.loads(session_path.read_text(encoding="utf-8"))
        locale = saved.get("settings", {}).get("ui_locale")
    except FileNotFoundError:
        return DEFAULT_LOCALE
    except (OSError, ValueError, AttributeError):
        return None
    return _locale_code(locale) or DEFAULT_LOCALE


class ApplicationLanguage:
    """Own the requested language independently of installed pack availability."""

    def __init__(self, application_root: Path):
        self.application_root = application_root
        settings = application_settings.read(application_root)
        self.requested_locale = _locale_code(settings.get("ui_locale"))
        pending = settings.get("ui_locale_migration_workspace")
        self.migration_workspace = Path(pending) if isinstance(pending, str) and pending else None
        self._legacy_locale: str | None = None

    @property
    def startup_locale(self) -> str:
        return self.requested_locale or self._legacy_locale or DEFAULT_LOCALE

    def select(self, locale: str) -> None:
        application_settings.save_ui_locale(self.application_root, locale)
        self.requested_locale = locale
        self.migration_workspace = None
        self._legacy_locale = None

    def migrate(self, locale: str) -> None:
        try:
            self.select(locale)
        except OSError as error:
            self._legacy_locale = locale
            logging.getLogger(__name__).warning("Could not migrate the application language: %s", error)

    def defer_migration(self, workspace_root: Path) -> None:
        if self.requested_locale is None and self.migration_workspace is None:
            application_settings.defer_ui_locale_migration(self.application_root, workspace_root)
            self.migration_workspace = workspace_root


def translation_digest(payload: dict) -> str:
    """Fingerprint translation content with the Admin Tool's canonical encoding."""
    content = {key: value for key, value in payload.items() if key != "meta"}
    raw = json.dumps(
        content, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def native_review_status(metadata: object) -> str:
    """Validate a review claim before any comparison with installed content."""
    if not isinstance(metadata, dict):
        return "unknown"
    status = metadata.get("status")
    if status == "not_reviewed":
        return "not_reviewed"
    if status == "reviewed":
        fingerprint = metadata.get("translation_sha256")
        if isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-fA-F]{64}", fingerprint):
            return "reviewed"
    return "unknown"


def _installed_native_review(payload: dict) -> str:
    review = payload["meta"].get("native_review")
    status = native_review_status(review)
    if status != "reviewed":
        return status
    try:
        matches = translation_digest(payload) == review["translation_sha256"].lower()
    except UnicodeEncodeError:
        return "unknown"
    return "reviewed" if matches else "not_reviewed"


def validate_locale_payload(payload: object, expected_locale: str = "") -> dict[str, object]:
    if not isinstance(payload, dict):
        raise DownloadValidationError("The language file must contain a JSON object.")
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        raise DownloadValidationError("The language file is missing its meta section.")
    locale = str(meta.get("locale", "")).strip()
    name = str(meta.get("name", "")).strip()
    try:
        format_version = int(meta.get("format_version", 0) or 0)
    except (TypeError, ValueError, OverflowError) as error:
        raise DownloadValidationError("The language file has an invalid meta.format_version.") from error
    if not locale:
        raise DownloadValidationError("The language file is missing meta.locale.")
    if expected_locale and locale != str(expected_locale).strip():
        raise DownloadValidationError(
            "The language file identifies itself as {locale}, but {expected_locale} was expected.",
            locale=locale, expected_locale=expected_locale,
        )
    if not name:
        raise DownloadValidationError("The language file is missing meta.name.")
    if format_version != LOCALE_FORMAT_VERSION:
        raise DownloadValidationError(
            f"Unsupported language format version {format_version}; this build requires version {LOCALE_FORMAT_VERSION}."
        )
    # A real locale must contain more than metadata.  Missing individual keys
    # are allowed because TranslationManager falls back to English.
    if len(payload) <= 1:
        raise DownloadValidationError("The language file does not contain any translation sections.")
    direction = meta.get("direction")
    if "direction" in meta and (not isinstance(direction, str) or direction not in {"ltr", "rtl"}):
        raise DownloadValidationError("The language file's meta.direction must be ltr or rtl.")
    version = meta.get("version")
    return {
        "locale": locale,
        "name": name,
        "format_version": format_version,
        "version": str(version).strip() if version is not None else "",
        "translator": str(meta.get("translator", "")).strip(),
        "direction": direction,
    }


def validate_locale_file(path: Path, expected_locale: str = "") -> tuple[dict[str, object], dict]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise DownloadValidationError(f"The language file is not valid JSON: {error}") from error
    info = validate_locale_payload(payload, expected_locale=expected_locale)
    return info, payload


class TranslationManager:
    def __init__(self, locales_dir: Path, locale: str = DEFAULT_LOCALE):
        self.locales_dir = Path(locales_dir)
        self._catalogs: dict[str, dict] = {}
        self._supplements: dict[str, dict] = {}
        self._installed_locales_this_run: set[str] = set()
        self.locale = DEFAULT_LOCALE
        self.set_locale(locale)

    def available_locales(self) -> list[tuple[str, str]]:
        choices: list[tuple[str, str]] = []
        if not self.locales_dir.exists():
            return [(DEFAULT_LOCALE, "English (United States)")]
        seen: set[str] = set()
        for path in sorted(self.locales_dir.glob("*.json")):
            try:
                info, _payload = validate_locale_file(path)
            except ValueError:
                # Manually copied malformed/incompatible files are ignored so a
                # bad locale cannot prevent Chi Rho Studio from starting.
                continue
            code = str(info["locale"])
            if code in seen:
                continue
            name = str(info["name"])
            choices.append((code, name))
            seen.add(code)
        return choices or [(DEFAULT_LOCALE, "English (United States)")]

    def locale_details(self) -> list[dict[str, object]]:
        details: list[dict[str, object]] = []
        for code, _name in self.available_locales():
            path = self._locale_path(code)
            try:
                raw = path.read_bytes()
                payload = json.loads(raw.decode("utf-8-sig"))
                info = validate_locale_payload(payload, expected_locale=code)
            except (OSError, ValueError):
                continue
            builtin = code in BUILTIN_LOCALES
            info.update(
                path=path,
                builtin=builtin,
                file_size=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
                native_review="reviewed" if builtin else _installed_native_review(payload),
            )
            details.append(info)
        return details

    def _locale_path(self, locale: str) -> Path:
        code = str(locale).strip()
        canonical = self.locales_dir / f"{code}.json"
        if canonical.is_file():
            return canonical
        if self.locales_dir.exists():
            for path in sorted(self.locales_dir.glob("*.json")):
                try:
                    info, _payload = validate_locale_file(path, expected_locale=code)
                except ValueError:
                    continue
                if str(info.get("locale", "")) == code:
                    return path
        return canonical

    def refresh(self) -> None:
        self._catalogs.clear()
        self._supplements.clear()
        self.set_locale(self.locale)

    def locale_installed_this_run(self, locale: str) -> bool:
        """Remember successful installs across Settings dialogs and catalog refreshes."""
        return locale in self._installed_locales_this_run

    def install_locale_file(self, source: Path, *, allow_replace: bool = True) -> dict[str, object]:
        info, _payload = validate_locale_file(source)
        locale = str(info["locale"])
        if locale in BUILTIN_LOCALES:
            raise ValueError("English is built into Chi Rho Studio and cannot be replaced here.")
        self.locales_dir.mkdir(parents=True, exist_ok=True)
        destination = self.locales_dir / f"{locale}.json"
        if destination.exists() and not allow_replace:
            raise FileExistsError(destination)
        temporary = destination.with_suffix(".json.tmp")
        shutil.copyfile(source, temporary)
        # Validate the copied bytes before replacing the active file.
        validate_locale_file(temporary, expected_locale=locale)
        temporary.replace(destination)
        self._installed_locales_this_run.add(locale)
        self.refresh()
        result = dict(info)
        result["path"] = destination
        return result

    def install_locale_bytes(self, raw: bytes, expected_locale: str = "") -> dict[str, object]:
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise DownloadValidationError(f"The language file is not valid JSON: {error}") from error
        info = validate_locale_payload(payload, expected_locale=expected_locale)
        locale = str(info["locale"])
        if locale in BUILTIN_LOCALES:
            raise DownloadValidationError("English is built into Chi Rho Studio and cannot be replaced here.")
        self.locales_dir.mkdir(parents=True, exist_ok=True)
        destination = self.locales_dir / f"{locale}.json"
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_bytes(raw)
        validate_locale_file(temporary, expected_locale=locale)
        temporary.replace(destination)
        self._installed_locales_this_run.add(locale)
        self.refresh()
        result = dict(info)
        result["path"] = destination
        return result

    def remove_locale(self, locale: str) -> None:
        code = str(locale).strip()
        if code in BUILTIN_LOCALES:
            raise ValueError("English is built into Chi Rho Studio and cannot be removed.")
        path = self._locale_path(code)
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        self.refresh()

    def _load(self, locale: str) -> dict:
        if locale in self._catalogs:
            return self._catalogs[locale]
        path = self._locale_path(locale)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            validate_locale_payload(data, expected_locale=locale)
        except (OSError, json.JSONDecodeError, ValueError):
            data = {}
        self._catalogs[locale] = data
        return data


    def _load_supplement(self, locale: str) -> dict:
        """Load an app-shipped compatibility supplement for an optional locale.

        Optional language JSON files remain user/catalog owned.  Supplements only
        fill keys missing from an older installed pack, so a newer language pack
        always wins and can supersede these translations naturally.
        """
        code = str(locale).strip()
        if code in self._supplements:
            return self._supplements[code]
        path = Path(__file__).resolve().parent.parent / "locales" / "supplements" / f"{code}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, json.JSONDecodeError):
            data = {}
        self._supplements[code] = data
        return data

    def set_locale(self, locale: str) -> None:
        available = {code for code, _ in self.available_locales()}
        self.locale = locale if locale in available else DEFAULT_LOCALE
        self._load(DEFAULT_LOCALE)
        if not self._load(self.locale):
            self.locale = DEFAULT_LOCALE

    def interface_direction(self) -> str | None:
        """Return this locale's override without inheriting English metadata."""
        direction = self._load(self.locale).get("meta", {}).get("direction")
        return direction if direction in {"ltr", "rtl"} else None

    @staticmethod
    def _lookup(data: dict, key: str) -> Any:
        value: Any = data
        for part in key.split("."):
            if not isinstance(value, dict) or part not in value:
                return None
            value = value[part]
        return value

    def hymn_import_aliases(self) -> dict[str, dict[str, list[str]]]:
        """Recognize installed languages independently of the UI language."""
        result: dict[str, dict[str, list[str]]] = {"metadata": {}, "sections": {}}
        for locale, _name in self.available_locales():
            catalog = self._load(locale)
            supplement = self._load_supplement(locale)
            for group in result:
                primary = self._lookup(catalog, "hymn_import." + group)
                fallback = self._lookup(supplement, "hymn_import." + group)
                merged = dict(fallback) if isinstance(fallback, dict) else {}
                if isinstance(primary, dict):
                    merged.update(primary)
                for canonical, aliases in merged.items():
                    if not isinstance(aliases, list):
                        continue
                    target = result[group].setdefault(canonical, [])
                    for alias in aliases:
                        if isinstance(alias, str) and alias.strip() and alias not in target:
                            target.append(alias)
        return result

    def tr(self, key: str, default: str | None = None, **values: Any) -> str:
        value = self._lookup(self._load(self.locale), key)
        if value is None and self.locale != DEFAULT_LOCALE:
            value = self._lookup(self._load_supplement(self.locale), key)
        if value is None:
            value = self._lookup(self._load(DEFAULT_LOCALE), key)
        if value is None:
            value = default if default is not None else key
        text = str(value)
        try:
            text = text.format(**values)
        except (KeyError, ValueError):
            pass
        return with_package_filter_alias(key, text)
