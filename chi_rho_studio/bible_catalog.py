from __future__ import annotations

import json
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .download import DownloadCancelled, DownloadTooLarge, read_download
from .download_messages import CatalogDownloadError

CATALOG_FORMAT_VERSION = 4
SUPPORTED_CATALOG_FORMAT_VERSIONS = {3, 4}
PUBLISHED_REMOTE_CATALOG_URL = (
    "https://raw.githubusercontent.com/OSHGP/Chi-Rho-Studio-DLC/main/catalogs/bible-catalog.json"
)
DEFAULT_REMOTE_CATALOG_URL = PUBLISHED_REMOTE_CATALOG_URL
MAX_CATALOG_BYTES = 5 * 1024 * 1024

# The catalog uses ISO 639-3 codes.  Installed interface packs normally use a
# BCP-47 locale, so map their primary language subtag to the catalog code.
LOCALE_LANGUAGE_CODES = {
    "af": "afr",
    "ar": "ara",
    "de": "deu",
    "el": "ell",
    "en": "eng",
    "es": "spa",
    "fr": "fra",
    "he": "heb",
    "hi": "hin",
    "id": "ind",
    "it": "ita",
    "ja": "jpn",
    "ko": "kor",
    "nl": "nld",
    "pl": "pol",
    "pt": "por",
    "ro": "ron",
    "ru": "rus",
    "sv": "swe",
    "sw": "swa",
    "tr": "tur",
    "uk": "ukr",
    "vi": "vie",
    "zh": "zho",
}
ORIGINAL_LANGUAGE_CODES = {"heb", "grc"}

# Preferred autonyms for catalog language filters.  Catalog metadata can
# override these with ``language_native_name``/``language_autonym`` when a
# reviewed catalog supplies a more precise native label.  The English catalog
# name remains the final fallback.
CATALOG_LANGUAGE_NATIVE_NAMES = {
    "afr": "Afrikaans",
    "ara": "العربية",
    "deu": "Deutsch",
    "ell": "Ελληνικά",
    "eng": "English",
    "spa": "Español",
    "fra": "Français",
    "heb": "עברית",
    "hin": "हिन्दी",
    "ind": "Bahasa Indonesia",
    "ita": "Italiano",
    "jpn": "日本語",
    "kor": "한국어",
    "nld": "Nederlands",
    "pol": "Polski",
    "por": "Português",
    "ron": "Română",
    "rus": "Русский",
    "swe": "Svenska",
    "swa": "Kiswahili",
    "tur": "Türkçe",
    "ukr": "Українська",
    "vie": "Tiếng Việt",
    "zho": "中文",
}


class BibleCatalogError(CatalogDownloadError):
    pass


def normalized_catalog_rights_status(status: object, license_text: object = "") -> str:
    """Return one non-contradictory catalog rights classification.

    Older reviewed catalogs may contain the generic internal value
    ``reviewed_redistributable`` even when the reviewed rights text is simply
    ``Public domain``.  Recognize only clear, affirmative public-domain wording;
    ambiguous or negative wording keeps its explicit status for human review.
    """

    explicit = str(status or "unknown").strip().casefold() or "unknown"
    text = " ".join(str(license_text or "").split()).strip().casefold()
    if any(phrase in text for phrase in (
        "not public domain",
        "no longer public domain",
        "not in the public domain",
    )):
        return "unknown"
    if explicit in {"public_domain", "public_domain_with_regional_note"}:
        return explicit
    if explicit != "reviewed_redistributable" or not text:
        return explicit

    public_domain_prefixes = (
        "public domain",
        "dominio público",
        "dominio publico",
    )
    if text.startswith(public_domain_prefixes):
        regional_prefixes = (
            "public domain in ",
            "public domain within ",
            "public domain for ",
        )
        if text.startswith(regional_prefixes):
            return "public_domain_with_regional_note"
        return "public_domain"
    return explicit


def catalog_entry_auto_download_allowed(entry: object) -> bool:
    """Enforce the reviewed U.S. public-domain rule at the UI and install action.

    A catalog is metadata supplied by a publisher or the user; the maintainer
    still reviews the actual translation and rights page before publication.
    """
    if not isinstance(entry, dict):
        return False
    return bool(entry.get("downloadable") and entry.get("download_url")) and (
        normalized_catalog_rights_status(
            entry.get("rights_status", "unknown"), entry.get("license", "")
        ) in {"public_domain", "public_domain_with_regional_note"}
    )


# Bible availability is intentionally not bundled.  A catalog appears only
# after the operator explicitly refreshes a remote catalog (or after a previously
# refreshed catalog is loaded from the workspace cache).


def preferred_catalog_language_codes(
    available_locales: list[tuple[str, str]],
) -> list[str]:
    selected = set(ORIGINAL_LANGUAGE_CODES)
    for locale_code, _name in available_locales:
        primary = str(locale_code).split("-", 1)[0].split("_", 1)[0].casefold()
        mapped = LOCALE_LANGUAGE_CODES.get(primary)
        if mapped:
            selected.add(mapped)
    return sorted(selected)


def _entry_signature(entry: dict) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def normalized_catalog_search_text(value: object) -> str:
    """Normalize catalog text for forgiving multilingual search.

    NFKD normalization and Unicode ``casefold`` make matching independent of
    case across scripts and allow common compatibility forms such as ``ß``/
    ``ss``.  Removing combining marks also lets an operator type an unaccented
    form such as ``francais`` for ``Français`` without altering the catalog's
    displayed title.
    """

    decomposed = unicodedata.normalize("NFKD", str(value or "")).casefold()
    without_marks = "".join(
        character
        for character in decomposed
        if not unicodedata.category(character).startswith("M")
    )
    return " ".join(without_marks.split())


def catalog_entry_matches_search(entry: dict, query: object) -> bool:
    """Return whether a Bible catalog entry matches an operator search.

    Search is intentionally limited to identity/edition fields rather than the
    download URL or rights metadata.  Multiple words can be entered in any
    order, and every normalized term must occur somewhere in the searchable
    entry text.
    """

    normalized_query = normalized_catalog_search_text(query)
    if not normalized_query:
        return True
    searchable = normalized_catalog_search_text(
        " ".join(
            str(entry.get(field, "") or "")
            for field in ("name", "abbreviation", "id", "edition")
        )
    )
    # Keep old joined initials searchable when the catalog introduces a
    # language separator (HEBWLC / HEB-WLC), and vice versa. This is search
    # only: source IDs, install identity and stored abbreviations are untouched.
    compact_abbreviation = normalized_catalog_search_text(
        entry.get("abbreviation", "")
    ).replace("-", "")
    for term in normalized_query.split():
        if term in searchable:
            continue
        compact_term = term.replace("-", "")
        if not compact_term or compact_term not in compact_abbreviation:
            return False
    return True


class BibleCatalog:
    def __init__(self, cache_path: Path):
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._entries_cache: list[dict] | None = None
        self._entries_cache_signature: tuple[int, int] | None = None

    def _cache_signature(self) -> tuple[int, int] | None:
        try:
            stat = self.cache_path.stat()
        except OSError:
            return None
        return int(stat.st_mtime_ns), int(stat.st_size)

    def entries(self) -> list[dict]:
        signature = self._cache_signature()
        if (
            self._entries_cache is not None
            and signature == self._entries_cache_signature
        ):
            return [dict(entry) for entry in self._entries_cache]
        payload = self._read_cache_payload()
        cached = payload.get("entries", []) if payload else []
        self._entries_cache = [dict(entry) for entry in cached]
        self._entries_cache_signature = signature
        return [dict(entry) for entry in self._entries_cache]

    def cache_metadata(self) -> dict:
        payload = self._read_cache_payload()
        if not payload:
            return {}
        return {
            key: payload.get(key)
            for key in (
                "source_url",
                "catalog_name",
                "updated",
                "generated_at",
                "refreshed_at",
                "last_check_status",
            )
            if payload.get(key)
        }

    def available_languages(self, entries: list[dict] | None = None) -> list[tuple[str, str]]:
        choices: dict[str, str] = {}
        source_entries = self.entries() if entries is None else entries
        for entry in source_entries:
            code = str(entry.get("language_code", "")).strip().casefold()
            english_name = str(entry.get("language", code or "Unknown")).strip()
            explicit_native = str(
                entry.get("language_native_name") or entry.get("language_autonym") or ""
            ).strip()
            native_name = str(
                explicit_native
                or CATALOG_LANGUAGE_NATIVE_NAMES.get(code, "")
                or english_name
            ).strip()
            if code and (code not in choices or explicit_native):
                choices[code] = native_name or english_name or code
        return sorted(choices.items(), key=lambda item: (item[1].casefold(), item[0]))

    def filtered_entries(
        self,
        language_codes: list[str] | set[str] | tuple[str, ...],
        show_all: bool = False,
    ) -> list[dict]:
        entries = self.entries()
        if show_all:
            return entries
        selected = {str(code).strip().casefold() for code in language_codes if str(code).strip()}
        return [
            entry
            for entry in entries
            if str(entry.get("language_code", "")).strip().casefold() in selected
        ]

    def _read_cache_payload(self) -> dict:
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        # 0.15.1ax and earlier could create a synthetic cache from a hard-coded
        # prototype catalog merely by opening Settings.  Discard that legacy
        # cache so availability always comes from an explicitly refreshed source.
        if isinstance(payload, dict) and str(payload.get("source_url", "")).strip().casefold() == "bundled":
            try:
                self.cache_path.unlink(missing_ok=True)
            except OSError:
                pass
            return {}
        try:
            entries, metadata = self._parse_payload(payload, base_url=str(payload.get("source_url", "")))
        except BibleCatalogError:
            return {}
        metadata["entries"] = entries
        return metadata

    @staticmethod
    def _parse_payload(payload, base_url: str = "") -> tuple[list[dict], dict]:
        if isinstance(payload, list):
            raw_entries = payload
            metadata = {}
        elif isinstance(payload, dict):
            raw_entries = payload.get("entries")
            metadata = dict(payload)
            version = payload.get("format_version", payload.get("catalog_version", CATALOG_FORMAT_VERSION))
            try:
                version_number = int(version)
            except (TypeError, ValueError) as error:
                raise BibleCatalogError("The Bible catalog has an invalid format version.") from error
            if version_number not in SUPPORTED_CATALOG_FORMAT_VERSIONS:
                raise BibleCatalogError(
                    f"Unsupported Bible catalog format version: {version_number}"
                )
        else:
            raise BibleCatalogError("The Bible catalog must be a JSON object.")

        if not isinstance(raw_entries, list):
            raise BibleCatalogError("The Bible catalog must contain an entries list.")

        cleaned: list[dict] = []
        seen: set[str] = set()
        for raw in raw_entries:
            if not isinstance(raw, dict):
                continue
            catalog_id = str(raw.get("id", "")).strip()
            name = str(raw.get("name", "")).strip()
            if not catalog_id or not name or catalog_id in seen:
                continue
            entry = dict(raw)
            entry["id"] = catalog_id
            entry["name"] = name
            entry["abbreviation"] = str(entry.get("abbreviation", catalog_id)).strip().upper()
            entry["language"] = str(entry.get("language", "Unknown")).strip() or "Unknown"
            entry["language_code"] = str(entry.get("language_code", "")).strip().casefold()
            entry["direction"] = "rtl" if str(entry.get("direction", "ltr")).casefold() == "rtl" else "ltr"
            entry["format"] = str(entry.get("format", "USFM")).strip().upper()
            entry["license"] = str(entry.get("license", "")).strip()
            entry["rights_status"] = normalized_catalog_rights_status(
                entry.get("rights_status", "unknown"), entry["license"]
            )
            entry["downloadable"] = bool(entry.get("downloadable", bool(entry.get("download_url"))))
            for url_key in ("download_url", "rights_url"):
                value = str(entry.get(url_key, "")).strip()
                if value and base_url:
                    value = urllib.parse.urljoin(base_url, value)
                entry[url_key] = value
            expected_checksum = str(entry.get("sha256", entry.get("package_checksum", ""))).strip().casefold()
            if expected_checksum:
                entry["sha256"] = expected_checksum
            if entry.get("file_size") not in (None, ""):
                try:
                    entry["file_size"] = int(entry["file_size"])
                except (TypeError, ValueError):
                    entry.pop("file_size", None)
            cleaned.append(entry)
            seen.add(catalog_id)

        if not cleaned:
            raise BibleCatalogError("No usable Bible catalog entries were found.")

        metadata.pop("entries", None)
        metadata["format_version"] = CATALOG_FORMAT_VERSION
        return cleaned, metadata

    def save_entries(
        self,
        entries: list[dict],
        *,
        source_url: str = "",
        catalog_metadata: dict | None = None,
    ) -> None:
        cleaned, _ignored = self._parse_payload(
            {"format_version": CATALOG_FORMAT_VERSION, "entries": entries},
            base_url=source_url if source_url not in {"", "bundled"} else "",
        )
        metadata = dict(catalog_metadata or {})
        metadata.pop("entries", None)
        payload = {
            "format_version": CATALOG_FORMAT_VERSION,
            "catalog_name": str(metadata.get("catalog_name", "Chi Rho Studio Bible Catalog")),
            "updated": str(metadata.get("updated", metadata.get("generated_at", ""))),
            "generated_at": str(metadata.get("generated_at", "")),
            "source_url": source_url,
            "refreshed_at": datetime.now(timezone.utc).isoformat(),
            "last_check_status": str(metadata.get("last_check_status", "")).strip(),
            "entries": cleaned,
        }
        temp = self.cache_path.with_suffix(self.cache_path.suffix + ".tmp")
        temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.cache_path)
        self._entries_cache = [dict(entry) for entry in cleaned]
        self._entries_cache_signature = self._cache_signature()

    def refresh_from_url(self, url: str, timeout: float = 30.0) -> dict:
        source_url = str(url).strip()
        if not source_url:
            raise BibleCatalogError("Enter a Bible catalog address first.")
        try:
            data = read_download(
                source_url,
                headers={
                    "User-Agent": f"Chi-Rho-Studio/{__version__}",
                    "Accept": "application/json",
                },
                timeout=timeout,
                maximum_bytes=MAX_CATALOG_BYTES,
            )
        except DownloadCancelled:
            raise
        except DownloadTooLarge as error:
            raise BibleCatalogError("The Bible catalog is unexpectedly large.") from error
        except Exception as error:
            raise BibleCatalogError(f"Could not download the Bible catalog: {error}") from error
        try:
            payload = json.loads(data.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise BibleCatalogError(f"The downloaded Bible catalog is not valid JSON: {error}") from error

        entries, metadata = self._parse_payload(payload, base_url=source_url)
        previous_metadata = self.cache_metadata()
        previous = {str(entry.get("id")): entry for entry in self.entries()}
        current = {str(entry.get("id")): entry for entry in entries}
        added = sorted(set(current) - set(previous))
        removed = sorted(set(previous) - set(current))
        updated = sorted(
            catalog_id
            for catalog_id in set(previous) & set(current)
            if _entry_signature(previous[catalog_id]) != _entry_signature(current[catalog_id])
        )
        previous_published = str(
            previous_metadata.get("updated") or previous_metadata.get("generated_at") or ""
        ).strip()
        current_published = str(
            metadata.get("updated") or metadata.get("generated_at") or ""
        ).strip()
        catalog_changed = bool(added or removed or updated) or (
            bool(current_published) and current_published != previous_published
        )
        metadata["last_check_status"] = "updated" if catalog_changed else "no_update"
        self.save_entries(entries, source_url=source_url, catalog_metadata=metadata)
        return {
            "count": len(entries),
            "added": len(added),
            "updated": len(updated),
            "removed": len(removed),
            "added_ids": added,
            "updated_ids": updated,
            "removed_ids": removed,
            "source_url": source_url,
            "status": metadata["last_check_status"],
        }

    def mark_refresh_failed(self) -> None:
        """Record a failed catalog check without changing the last successful check time."""
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(payload, dict):
            return
        payload["last_check_status"] = "failed"
        temp = self.cache_path.with_suffix(self.cache_path.suffix + ".tmp")
        try:
            temp.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            temp.replace(self.cache_path)
        except OSError:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def import_catalog_file(self, path: Path) -> int:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise BibleCatalogError(f"Could not read the Bible catalog: {error}") from error
        entries, metadata = self._parse_payload(payload, base_url=Path(path).resolve().as_uri())
        self.save_entries(entries, source_url=Path(path).resolve().as_uri(), catalog_metadata=metadata)
        return len(entries)

    def entry(self, catalog_id: str) -> dict:
        for entry in self.entries():
            if str(entry.get("id")) == catalog_id:
                return dict(entry)
        raise KeyError(catalog_id)

