"""Localize known CRS download failures where they are presented."""

from functools import lru_cache
import re
from string import Formatter

from .bible_messages import bible_message_text
from .download import DownloadError


class CatalogDownloadError(RuntimeError):
    """Base for catalog failures produced by CRS."""


class DownloadValidationError(ValueError):
    """A CRS validation failure that can reach a package download dialog."""

    def __init__(self, template, **values):
        self.template = template
        self.values = values
        super().__init__(template.format(**values) if values else template)


_LOCALIZABLE_ERRORS = (CatalogDownloadError, DownloadValidationError, DownloadError)


def download_failure_payload(error):
    """Keep CRS error types and causes across the worker signal."""
    return error if isinstance(error, _LOCALIZABLE_ERRORS) else str(error)


def download_error_text(translator, error):
    """Translate known wording and retain opaque diagnostic values verbatim."""
    text = str(error)
    if not isinstance(error, _LOCALIZABLE_ERRORS):
        return text

    cause = error.__cause__
    # Language catalog validation preserves the validator's original message.
    if isinstance(error, CatalogDownloadError) and cause is not None and text == str(cause):
        return download_error_text(translator, cause)

    if isinstance(error, DownloadValidationError) and error.values:
        key = _MESSAGE_KEYS.get(error.template)
        if not key:
            return text
        values = {name: bible_message_text(translator, value) for name, value in error.values.items()}
        return translator.tr("download_messages." + key, error.template, **values)

    key = _EXACT_MESSAGES.get(text)
    if key:
        return translator.tr("download_messages." + key, text)
    for pattern, key, template in _matchers():
        match = pattern.fullmatch(text)
        if match:
            values = match.groupdict()
            if isinstance(cause, DownloadError) and values.get("details") == str(cause):
                values["details"] = download_error_text(translator, cause)
            return translator.tr("download_messages." + key, template, **values)
    return text


@lru_cache(maxsize=1)
def _matchers():
    matchers = []
    for key, template in MESSAGE_TEMPLATES.items():
        if "{" not in template:
            continue
        parts = []
        for literal, field, _spec, _conversion in Formatter().parse(template):
            parts.append(re.escape(literal))
            if field:
                parts.append(f"(?P<{field}>.*?)")
        matchers.append((re.compile("".join(parts), re.DOTALL), key, template))
    return matchers


MESSAGE_TEMPLATES = {
    "bible_catalog_address": "Enter a Bible catalog address first.",
    "bible_catalog_size": "The Bible catalog is unexpectedly large.",
    "bible_catalog_download": "Could not download the Bible catalog: {details}",
    "bible_catalog_json": "The downloaded Bible catalog is not valid JSON: {details}",
    "bible_catalog_read": "Could not read the Bible catalog: {details}",
    "bible_catalog_invalid_format": "The Bible catalog has an invalid format version.",
    "bible_catalog_unsupported_format": "Unsupported Bible catalog format version: {version}",
    "bible_catalog_object": "The Bible catalog must be a JSON object.",
    "bible_catalog_entries": "The Bible catalog must contain an entries list.",
    "bible_catalog_empty": "No usable Bible catalog entries were found.",
    "bible_unavailable": "This catalog entry is not available for automatic download.",
    "bible_unsupported_format": "Unsupported automatic format: {format}",
    "bible_fingerprint": "The downloaded Bible did not produce a usable content fingerprint.",
    "bible_no_verses": "No usable verses were found.",
    "bible_abbreviation_required": "An abbreviation is required.",
    "bible_abbreviation_conflict": (
        "The abbreviation {abbreviation} is already installed. "
        "Confirm Reinstall / Repair or choose another abbreviation."
    ),
    "bible_replacement_missing": "The Bible selected for replacement is no longer installed.",
    "bible_invalid_usfx": "Invalid USFX XML: {details}",
    "bible_invalid_verse_label": "Invalid Bible verse label {label} at {location}.",
    "bible_repeated_verse": "Repeated Bible verse {book} {chapter}:{label} at {first} and {second}.",
    "bible_invalid_chapter": "Invalid Bible chapter {chapter} at {location}.",
    "bible_unclosed_numbering_marker": "Unclosed Bible numbering marker at {location}.",
    "bible_repeated_reference": "Repeated Bible reference {reference} in {file}.",
    "bible_missing_usfm_book": "Missing USFM book identifier in {file}.",
    "bible_missing_usfx_book": "Missing USFX book identifier at {location}.",
    "language_catalog_address": "Enter a language catalog address first.",
    "language_catalog_size": "The language catalog is unexpectedly large.",
    "language_catalog_download": "Could not download the language catalog: {details}",
    "language_catalog_json": "The downloaded language catalog is not valid JSON: {details}",
    "language_catalog_invalid_format": "The language catalog has an invalid format version.",
    "language_catalog_unsupported_format": "Unsupported language catalog format version: {version}",
    "language_catalog_object": "The language catalog must be a JSON object.",
    "language_catalog_entries": "The language catalog must contain an entries list.",
    "language_package_address": "This language catalog entry has no download address.",
    "language_package_size": "The language file is unexpectedly large.",
    "language_package_download": "Could not download the language file: {details}",
    "language_package_size_mismatch": "The downloaded language file size does not match the catalog.",
    "language_package_checksum": "The downloaded language file checksum does not match the catalog.",
    "language_package_json": "The downloaded language file is not valid JSON: {details}",
    "language_package_format_mismatch": "The downloaded language file format does not match the catalog metadata.",
    "locale_json": "The language file is not valid JSON: {details}",
    "locale_object": "The language file must contain a JSON object.",
    "locale_metadata_missing": "The language file is missing its meta section.",
    "locale_invalid_format": "The language file has an invalid meta.format_version.",
    "locale_code_missing": "The language file is missing meta.locale.",
    "locale_code_mismatch": "The language file identifies itself as {locale}, but {expected_locale} was expected.",
    "locale_name_missing": "The language file is missing meta.name.",
    "locale_unsupported_format": (
        "Unsupported language format version {version}; this build requires version {required_version}."
    ),
    "locale_empty": "The language file does not contain any translation sections.",
    "locale_invalid_direction": "The language file's meta.direction must be ltr or rtl.",
    "locale_builtin": "English is built into Chi Rho Studio and cannot be replaced here.",
    "transport_invalid_length": "Invalid HTTP Content-Length.",
    "transport_size": "Download exceeds its size limit.",
    "transport_too_long": "HTTP response exceeds its declared length.",
    "transport_incomplete_write": "Could not write the complete download.",
    "transport_too_short": "HTTP response ended before its declared length.",
    "transport_address": "Invalid HTTPS download address.",
    "transport_address_policy": "Downloads must use HTTPS addresses without embedded credentials.",
    "transport_proxy_unsupported": "The configured HTTPS proxy is unsupported.",
    "transport_proxy_route": "Windows did not provide a usable proxy route for the download.",
    "transport_proxy_direct": "Windows returned a direct route despite a configured HTTPS proxy or proxy script.",
    "transport_schannel": "Windows Schannel is unavailable. HTTPS downloads require Schannel.",
    "transport_qt": "Windows HTTPS downloads require a running Qt application.",
    "transport_redirect_limit": "Too many HTTPS redirects.",
    "transport_tls": "TLS certificate verification failed: {details}",
    "transport_redirect_address": "Invalid HTTPS redirect address.",
    "transport_http_status": "Download server returned HTTP {status}.",
    "transport_encoding": "The server returned an unsupported content encoding.",
    "transport_read": "Could not read the HTTP response.",
    "transport_windows": "Windows HTTPS request failed: {details}.",
    "transport_no_response": "The server did not return an HTTP response.",
}

_MESSAGE_KEYS = {template: key for key, template in MESSAGE_TEMPLATES.items()}
_EXACT_MESSAGES = {
    template: key for key, template in MESSAGE_TEMPLATES.items() if "{" not in template
}
