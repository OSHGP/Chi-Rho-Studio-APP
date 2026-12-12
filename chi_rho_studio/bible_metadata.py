from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path
from typing import Iterable


_LANGUAGE_NAMES = {
    "ara": "Arabic",
    "deu": "German",
    "eng": "English",
    "fra": "French",
    "grc": "Greek, Ancient",
    "heb": "Hebrew",
    "hbo": "Hebrew, Ancient",
    "ita": "Italian",
    "lat": "Latin",
    "por": "Portuguese",
    "rus": "Russian",
    "spa": "Spanish",
    "zho": "Chinese",
}

_RTL_CODES = {"ara", "heb", "hbo", "fas", "pes", "urd", "ydd"}
_FORMAT_SUFFIXES = {
    "_usfm": "USFM",
    "-usfm": "USFM",
    "_usfx": "USFX",
    "-usfx": "USFX",
    "_vpl": "VPL",
    "-vpl": "VPL",
}


def _clean_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    return re.sub(r"\s+", " ", value).strip(" \t\r\n-–—:;")


def _normalise_rights_status(value: str) -> str:
    lowered = str(value or "").strip().casefold().replace("-", "_").replace(" ", "_")
    if lowered.startswith("public_domain") or lowered in {"pd", "dominio_público", "dominio_publico"}:
        return "public_domain"
    if "restrict" in lowered or "copyright" in lowered or "all_rights_reserved" in lowered:
        return "restricted"
    if "license" in lowered or "permission" in lowered:
        return "licensed"
    return "user_supplied"


def _infer_format(path: Path, member_names: Iterable[str] = ()) -> str:
    filename = path.name.casefold()
    for suffix, source_format in _FORMAT_SUFFIXES.items():
        if suffix in filename:
            return source_format
    suffix = path.suffix.casefold()
    if suffix in {".usfm", ".sfm"}:
        return "USFM"
    if suffix in {".usfx", ".xml"}:
        return "USFX"
    if suffix in {".vpl", ".txt"}:
        return "VPL"
    if suffix == ".json":
        return "JSON"
    names = [str(name).casefold() for name in member_names]
    if any(name.endswith((".usfx", ".xml")) for name in names):
        return "USFX"
    if any(name.endswith((".usfm", ".sfm")) for name in names):
        return "USFM"
    if any(name.endswith((".vpl", ".txt")) for name in names):
        return "VPL"
    if any(name.endswith(".json") for name in names):
        return "JSON"
    return ""


def _source_id_from_filename(path: Path) -> str:
    name = path.name
    if name.casefold().endswith(".zip"):
        name = name[:-4]
    for suffix in ("_usfm", "-usfm", "_usfx", "-usfx", "_vpl", "-vpl"):
        if name.casefold().endswith(suffix):
            return name[: -len(suffix)]
    return Path(name).stem


def _language_code_from_source_id(source_id: str) -> str:
    match = re.match(r"^([a-z]{3})(?=[A-Z0-9_-]|$)", source_id)
    if match:
        return match.group(1)
    match = re.match(r"^([a-z]{3})", source_id.casefold())
    return match.group(1) if match else ""


def _abbreviation_from_source_id(source_id: str, language_code: str) -> str:
    candidate = source_id
    if language_code and candidate.casefold().startswith(language_code.casefold()):
        candidate = candidate[len(language_code):]
    candidate = candidate.strip("-_ ")
    candidate = re.sub(r"[^A-Za-z0-9]+", "", candidate)
    if not candidate:
        candidate = source_id
    return candidate.upper()[:24]


def _catalog_match(source_id: str, filename: str, catalog_entries: Iterable[dict]) -> dict:
    source_key = source_id.casefold()
    filename_key = filename.casefold()
    for raw in catalog_entries:
        entry = dict(raw)
        entry_id = str(entry.get("id", "")).casefold()
        url_name = Path(str(entry.get("download_url", ""))).name.casefold()
        if source_key and entry_id == source_key:
            return entry
        if url_name and url_name == filename_key:
            return entry
    return {}


def _read_metadata_text(path: Path) -> tuple[str, list[str]]:
    chunks: list[str] = []
    members: list[str] = []
    if zipfile.is_zipfile(path):
        try:
            with zipfile.ZipFile(path) as archive:
                members = archive.namelist()
                preferred = sorted(
                    (info for info in archive.infolist() if not info.is_dir()),
                    key=lambda info: (
                        0 if re.search(r"(?:metadata|copyright|license|readme|about|copr)", info.filename, re.I) else 1,
                        info.file_size,
                    ),
                )
                total = 0
                for info in preferred:
                    if info.file_size > 2_000_000:
                        continue
                    if not info.filename.casefold().endswith(
                        (".xml", ".usfx", ".usfm", ".sfm", ".txt", ".md", ".html", ".htm", ".json")
                    ):
                        continue
                    raw = archive.read(info)[:300_000]
                    chunks.append(raw.decode("utf-8", errors="replace"))
                    total += len(raw)
                    if total >= 800_000 or len(chunks) >= 8:
                        break
        except (OSError, zipfile.BadZipFile, RuntimeError):
            return "", members
    else:
        try:
            chunks.append(path.read_bytes()[:600_000].decode("utf-8", errors="replace"))
        except OSError:
            return "", members
    return "\n".join(chunks), members


def _first_tag_value(text: str, names: Iterable[str]) -> str:
    for name in names:
        patterns = (
            rf"<{name}(?:\s[^>]*)?>(.*?)</{name}>",
            rf"\b{name}\s*=\s*[\"']([^\"']+)[\"']",
        )
        for pattern in patterns:
            match = re.search(pattern, text, re.I | re.S)
            if match:
                value = _clean_text(match.group(1))
                if value:
                    return value
    return ""


def _metadata_from_text(text: str) -> dict:
    if not text:
        return {}
    result: dict[str, str] = {}
    result["abbreviation"] = _first_tag_value(
        text, ("abbreviation", "shortName", "shortname", "translationAbbreviation")
    )
    result["name"] = _first_tag_value(
        text, ("publicationName", "vernacularTitle", "translationName", "fullName")
    )
    result["language_code"] = _first_tag_value(
        text, ("languageCode", "languageIsoCode", "iso639-3", "iso639_3")
    ).casefold()[:3]
    result["language"] = _first_tag_value(text, ("languageName", "language"))
    rights_text = _first_tag_value(text, ("rights", "copyright", "license", "licence"))
    if not rights_text:
        match = re.search(
            r"([^\n]{0,120}(?:public domain|dominio p[úu]blico|all rights reserved|copyright|licensed|used by permission)[^\n]{0,220})",
            text,
            re.I,
        )
        rights_text = _clean_text(match.group(1)) if match else ""
    if rights_text:
        result["license"] = rights_text
        result["rights_status"] = _normalise_rights_status(rights_text)
    return {key: value for key, value in result.items() if value}


def detect_bible_package_metadata(path: Path, catalog_entries: Iterable[dict] = ()) -> dict:
    """Best-effort metadata detection for a manually selected Bible package.

    Catalog metadata is preferred when a package filename contains a known
    eBible translation ID. Embedded package metadata and conservative filename
    inference are used as fallbacks. The caller should still allow the user to
    review and edit every detected field before importing.
    """
    path = Path(path)
    source_id = _source_id_from_filename(path)
    text, member_names = _read_metadata_text(path)
    source_format = _infer_format(path, member_names)
    embedded = _metadata_from_text(text)
    catalog = _catalog_match(source_id, path.name, catalog_entries)

    language_code = str(catalog.get("language_code") or embedded.get("language_code") or _language_code_from_source_id(source_id)).casefold()
    language = str(catalog.get("language") or embedded.get("language") or _LANGUAGE_NAMES.get(language_code, "Unknown"))
    abbreviation = str(catalog.get("abbreviation") or embedded.get("abbreviation") or _abbreviation_from_source_id(source_id, language_code)).strip().upper()
    name = str(catalog.get("name") or embedded.get("name") or "").strip()
    rights_status = _normalise_rights_status(
        str(catalog.get("rights_status") or embedded.get("rights_status") or "user_supplied")
    )
    license_text = str(catalog.get("license") or embedded.get("license") or "").strip()

    result = {
        "abbreviation": abbreviation,
        "name": name,
        "language": language,
        "language_code": language_code,
        "direction": str(catalog.get("direction") or ("rtl" if language_code in _RTL_CODES else "ltr")),
        "rights_status": rights_status,
        "license": license_text,
        "rights_url": str(catalog.get("rights_url", "")),
        "source": str(catalog.get("source") or path),
        "source_id": str(catalog.get("id") or source_id),
        "scope": str(catalog.get("scope") or "Custom or detected portions"),
        "format": source_format or str(catalog.get("format", "")),
        "detected_from": "catalog" if catalog else ("package" if embedded else "filename"),
    }
    return result
