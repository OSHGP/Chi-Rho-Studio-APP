from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .download import DownloadCancelled, DownloadTooLarge, read_download
from .download_messages import CatalogDownloadError
from .i18n import LOCALE_FORMAT_VERSION, validate_locale_payload

LANGUAGE_CATALOG_FORMAT_VERSION = 1
PUBLISHED_LANGUAGE_CATALOG_URL = (
    "https://raw.githubusercontent.com/OSHGP/Chi-Rho-Studio-DLC/main/catalogs/languages.json"
)
DEFAULT_LANGUAGE_CATALOG_URL = PUBLISHED_LANGUAGE_CATALOG_URL
MAX_LANGUAGE_CATALOG_BYTES = 2 * 1024 * 1024
MAX_LANGUAGE_FILE_BYTES = 2 * 1024 * 1024


class LanguageCatalogError(CatalogDownloadError):
    pass


def _entry_signature(entry: dict) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _numeric_version(version: str) -> tuple[tuple[int, str], ...] | None:
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
        return None
    components = [part.lstrip("0") for part in version.split(".")]
    while components and not components[-1]:
        components.pop()
    # Compare digit count first to order even very large components numerically.
    return tuple((len(part), part) for part in components)


def installed_language_catalog_state(installed: dict, catalog: dict) -> str:
    """Classify an installed pack against a cached catalog entry."""
    installed_hash = str(installed.get("sha256") or "").strip().lower()
    catalog_hash = str(catalog.get("sha256") or "").strip().lower()
    hashes_valid = all(
        re.fullmatch(r"[0-9a-f]{64}", value)
        for value in (installed_hash, catalog_hash)
    )
    if hashes_valid and installed_hash == catalog_hash:
        return "current"

    installed_version = str(installed.get("version") or "").strip()
    catalog_version = str(catalog.get("version") or "").strip()
    installed_numeric = _numeric_version(installed_version)
    catalog_numeric = _numeric_version(catalog_version)
    if installed_numeric is not None and catalog_numeric is not None:
        if installed_numeric < catalog_numeric:
            return "update"
        if installed_numeric > catalog_numeric:
            return "newer"
        same_version = True
    else:
        same_version = bool(installed_version) and installed_version == catalog_version

    return "modified" if same_version and hashes_valid else "installed"


class LanguageCatalog:
    """Small metadata catalog for optional Chi Rho Studio locale JSON files."""

    def __init__(self, cache_path: Path):
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._entries_cache: list[dict] | None = None

    @staticmethod
    def _parse_payload(payload: object, base_url: str = "") -> tuple[list[dict], dict]:
        if not isinstance(payload, dict):
            raise LanguageCatalogError("The language catalog must be a JSON object.")
        try:
            format_version = int(payload.get("format_version", 0) or 0)
        except (TypeError, ValueError) as error:
            raise LanguageCatalogError("The language catalog has an invalid format version.") from error
        if format_version != LANGUAGE_CATALOG_FORMAT_VERSION:
            raise LanguageCatalogError(
                f"Unsupported language catalog format version: {format_version}"
            )
        raw_entries = payload.get("entries")
        if not isinstance(raw_entries, list):
            raise LanguageCatalogError("The language catalog must contain an entries list.")

        cleaned: list[dict] = []
        seen: set[str] = set()
        for raw in raw_entries:
            if not isinstance(raw, dict):
                continue
            locale = str(raw.get("locale", raw.get("id", ""))).strip()
            name = str(raw.get("name", raw.get("native_name", locale))).strip()
            if not locale or not name or locale in seen:
                continue
            entry = dict(raw)
            entry["locale"] = locale
            entry["name"] = name
            entry["english_name"] = str(entry.get("english_name", "")).strip()
            version = entry.get("version")
            entry["version"] = str(version).strip() if version is not None else ""
            try:
                translation_format = int(
                    entry.get(
                        "translation_format_version",
                        entry.get("locale_format_version", entry.get("format", LOCALE_FORMAT_VERSION)),
                    )
                    or 0
                )
            except (TypeError, ValueError):
                translation_format = 0
            entry["translation_format_version"] = translation_format
            if entry.get("completion") not in (None, ""):
                try:
                    entry["completion"] = max(0, min(100, int(entry["completion"])))
                except (TypeError, ValueError):
                    entry.pop("completion", None)

            path_value = str(
                entry.get("download_url")
                or entry.get("path")
                or entry.get("file_url")
                or ""
            ).strip()
            if path_value and base_url:
                path_value = urllib.parse.urljoin(base_url, path_value)
            entry["download_url"] = path_value
            checksum = str(entry.get("sha256", "")).strip().casefold()
            if checksum:
                entry["sha256"] = checksum
            if entry.get("file_size") not in (None, ""):
                try:
                    entry["file_size"] = int(entry["file_size"])
                except (TypeError, ValueError):
                    entry.pop("file_size", None)
            cleaned.append(entry)
            seen.add(locale)

        metadata = dict(payload)
        metadata.pop("entries", None)
        return cleaned, metadata

    def _read_cache(self) -> dict:
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        return payload

    def entries(self) -> list[dict]:
        if self._entries_cache is not None:
            return [dict(entry) for entry in self._entries_cache]
        payload = self._read_cache()
        if not payload:
            self._entries_cache = []
            return []
        try:
            entries, _metadata = self._parse_payload(
                payload, base_url=str(payload.get("source_url", ""))
            )
        except LanguageCatalogError:
            entries = []
        self._entries_cache = entries
        return [dict(entry) for entry in entries]

    def cache_metadata(self) -> dict:
        payload = self._read_cache()
        if not payload:
            return {}
        metadata = dict(payload)
        metadata.pop("entries", None)
        return metadata

    def save_entries(
        self,
        entries: list[dict],
        *,
        source_url: str,
        catalog_metadata: dict | None = None,
    ) -> None:
        cleaned, _ignored = self._parse_payload(
            {"format_version": LANGUAGE_CATALOG_FORMAT_VERSION, "entries": entries},
            base_url=source_url,
        )
        metadata = dict(catalog_metadata or {})
        checked_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "format_version": LANGUAGE_CATALOG_FORMAT_VERSION,
            "catalog_name": str(metadata.get("catalog_name", "Chi Rho Studio Language Catalog")),
            "updated": str(metadata.get("updated", metadata.get("generated_at", ""))),
            "generated_at": str(metadata.get("generated_at", "")),
            "source_url": source_url,
            "refreshed_at": checked_at,
            "last_checked_at": checked_at,
            "last_check_status": str(metadata.get("last_check_status", "")).strip(),
            "entries": cleaned,
        }
        temp = self.cache_path.with_suffix(self.cache_path.suffix + ".tmp")
        temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.cache_path)
        self._entries_cache = [dict(entry) for entry in cleaned]

    def refresh_from_url(self, url: str, timeout: float = 20.0) -> dict:
        source_url = str(url).strip()
        if not source_url:
            raise LanguageCatalogError("Enter a language catalog address first.")
        try:
            raw = read_download(
                source_url,
                headers={
                    "User-Agent": f"Chi-Rho-Studio/{__version__}",
                    "Accept": "application/json",
                },
                timeout=timeout,
                maximum_bytes=MAX_LANGUAGE_CATALOG_BYTES,
            )
        except DownloadCancelled:
            raise
        except DownloadTooLarge as error:
            raise LanguageCatalogError("The language catalog is unexpectedly large.") from error
        except Exception as error:
            raise LanguageCatalogError(f"Could not download the language catalog: {error}") from error
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise LanguageCatalogError(f"The downloaded language catalog is not valid JSON: {error}") from error

        entries, metadata = self._parse_payload(payload, base_url=source_url)
        previous_metadata = self.cache_metadata()
        previous = {entry["locale"]: entry for entry in self.entries()}
        current = {entry["locale"]: entry for entry in entries}
        changed = bool(set(previous) ^ set(current)) or any(
            _entry_signature(previous[key]) != _entry_signature(current[key])
            for key in set(previous) & set(current)
        )
        previous_updated = str(
            previous_metadata.get("updated") or previous_metadata.get("generated_at") or ""
        ).strip()
        current_updated = str(metadata.get("updated") or metadata.get("generated_at") or "").strip()
        if current_updated and current_updated != previous_updated:
            changed = True
        metadata["last_check_status"] = "updated" if changed else "no_update"
        self.save_entries(entries, source_url=source_url, catalog_metadata=metadata)
        return {"count": len(entries), "status": metadata["last_check_status"]}

    def mark_refresh_failed(self) -> None:
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            # Record the attempt without pretending a catalog was downloaded.
            payload = {"format_version": LANGUAGE_CATALOG_FORMAT_VERSION, "entries": []}
        except (OSError, ValueError):
            return  # Keep an unreadable existing cache intact.
        if not isinstance(payload, dict):
            return
        payload["last_checked_at"] = datetime.now(timezone.utc).isoformat()
        payload["last_check_status"] = "failed"
        temp = self.cache_path.with_suffix(self.cache_path.suffix + ".tmp")
        try:
            temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.cache_path)
        except OSError:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def download_locale(self, entry: dict, timeout: float = 20.0) -> tuple[dict, bytes]:
        source_url = str(entry.get("download_url", "")).strip()
        if not source_url:
            raise LanguageCatalogError("This language catalog entry has no download address.")
        try:
            raw = read_download(
                source_url,
                headers={
                    "User-Agent": f"Chi-Rho-Studio/{__version__}",
                    "Accept": "application/json",
                },
                timeout=timeout,
                maximum_bytes=MAX_LANGUAGE_FILE_BYTES,
            )
        except DownloadCancelled:
            raise
        except DownloadTooLarge as error:
            raise LanguageCatalogError("The language file is unexpectedly large.") from error
        except Exception as error:
            raise LanguageCatalogError(f"Could not download the language file: {error}") from error

        expected_size = entry.get("file_size")
        if expected_size not in (None, "") and int(expected_size) != len(raw):
            raise LanguageCatalogError("The downloaded language file size does not match the catalog.")
        expected_hash = str(entry.get("sha256", "")).strip().casefold()
        if expected_hash:
            actual_hash = hashlib.sha256(raw).hexdigest()
            if actual_hash != expected_hash:
                raise LanguageCatalogError("The downloaded language file checksum does not match the catalog.")
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise LanguageCatalogError(f"The downloaded language file is not valid JSON: {error}") from error
        try:
            info = validate_locale_payload(payload, expected_locale=str(entry.get("locale", "")))
        except ValueError as error:
            raise LanguageCatalogError(str(error)) from error
        catalog_format = int(entry.get("translation_format_version", 0) or 0)
        if catalog_format and catalog_format != int(info["format_version"]):
            raise LanguageCatalogError(
                "The downloaded language file format does not match the catalog metadata."
            )
        return info, raw
