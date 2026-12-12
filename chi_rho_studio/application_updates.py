"""Manual discovery of published application releases."""

from dataclasses import dataclass
from http.client import HTTPException
import json
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import quote

from .download import DownloadCancelled, DownloadHTTPError, DownloadTooLarge, read_download


REPOSITORY = "OSHGP/Chi-Rho-Studio-APP"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases"
CHECK_TIMEOUT = 10
PAGE_SIZE = 100
MAX_PAGES = 10
MAX_PAGE_BYTES = 4 * 1024 * 1024

_NUMBER = r"(0|[1-9][0-9]*)"
_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_SEMVER = re.compile(rf"v?{_NUMBER}\.{_NUMBER}\.{_NUMBER}(?:-({_IDENTIFIERS}))?(?:\+{_IDENTIFIERS})?")


def _version_key(version):
    match = _SEMVER.fullmatch(version) if isinstance(version, str) else None
    if match is None:
        return None
    major, minor, patch, prerelease = match.groups()
    identifiers = []
    try:
        for part in prerelease.split(".") if prerelease else ():
            if part.isdecimal():
                if len(part) > 1 and part.startswith("0"):
                    return None
                identifiers.append((0, int(part)))
            else:
                identifiers.append((1, part))
        return int(major), int(minor), int(patch), prerelease is None, tuple(identifiers)
    except ValueError:
        # Reject numeric identifiers that exceed Python's conversion limit.
        return None


@dataclass(frozen=True)
class UpdateCheckResult:
    status: str
    tag: str = ""

    @property
    def version(self) -> str:
        return self.tag.removeprefix("v")

    @property
    def release_url(self) -> str:
        return f"{RELEASES_PAGE}/tag/{quote(self.tag, safe='')}" if self.tag else RELEASES_PAGE


def _http_result(error: HTTPError | DownloadHTTPError) -> UpdateCheckResult:
    headers = {name.lower(): value for name, value in (error.headers or {}).items()}
    if error.code == 429 or (error.code == 403 and (
        headers.get("x-ratelimit-remaining", "").strip() == "0" or "retry-after" in headers
    )):
        return UpdateCheckResult("rate_limited")
    if error.code == 403:
        return UpdateCheckResult("forbidden")
    if error.code in (401, 404, 410):
        return UpdateCheckResult("unavailable")
    return UpdateCheckResult("connection_error")


def check_application_update(installed: str, *, deadline: float) -> UpdateCheckResult:
    # The installed development build predates SemVer. This compatibility
    # case never applies to tags supplied by GitHub.
    current = _version_key("0.15.1-jp" if installed == "0.15.1jp" else installed)
    if current is None:
        return UpdateCheckResult("unknown_installed")
    stable_only = current[3]
    latest_key = None
    latest_tag = ""
    try:
        for page in range(1, MAX_PAGES + 1):
            remaining = deadline - monotonic()
            if remaining <= 0:
                return UpdateCheckResult("timeout")
            body = read_download(
                f"{RELEASES_API}?per_page={PAGE_SIZE}&page={page}",
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "Chi-Rho-Studio",
                    "X-GitHub-Api-Version": "2026-03-10",
                },
                timeout=remaining, maximum_bytes=MAX_PAGE_BYTES,
            )
            releases = json.loads(body)
            if not isinstance(releases, list) or len(releases) > PAGE_SIZE:
                return UpdateCheckResult("invalid_response")
            for release in releases:
                if not isinstance(release, dict) or release.get("draft") is not False:
                    continue
                prerelease = release.get("prerelease")
                tag = release.get("tag_name")
                key = _version_key(tag)
                if not isinstance(prerelease, bool) or key is None:
                    continue
                if stable_only and (prerelease or not key[3]):
                    continue
                if latest_key is None or key > latest_key:
                    latest_key, latest_tag = key, tag
            if monotonic() >= deadline:
                return UpdateCheckResult("timeout")
            if len(releases) < PAGE_SIZE:
                if latest_key is None:
                    return UpdateCheckResult("no_releases")
                return UpdateCheckResult("available" if latest_key > current else "current", latest_tag)
        return UpdateCheckResult("incomplete")
    except HTTPError as error:
        with error:
            return _http_result(error)
    except DownloadHTTPError as error:
        return _http_result(error)
    except DownloadCancelled:
        return UpdateCheckResult("cancelled")
    except TimeoutError:
        return UpdateCheckResult("timeout")
    except URLError as error:
        return UpdateCheckResult("timeout" if isinstance(error.reason, TimeoutError) else "connection_error")
    except (ValueError, RecursionError, DownloadTooLarge):
        return UpdateCheckResult("invalid_response")
    except (OSError, HTTPException, RuntimeError):
        return UpdateCheckResult("connection_error")
