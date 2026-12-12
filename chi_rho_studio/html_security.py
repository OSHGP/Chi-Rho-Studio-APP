from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import url2pathname


HTML_SECURITY_REVIEW_SCHEMA = "chi-rho-studio.html-security-review"
HTML_SECURITY_REVIEW_VERSION = 1

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

HTML_SECURITY_APPROVALS = {
    "audio",
    "external_resources",
    "external_embeds",
}


def _normalize_string_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None

    result: list[str] = []
    seen: set[str] = set()

    for raw in value:
        if not isinstance(raw, str):
            return None

        text = raw.strip()
        if not text or text in seen:
            continue

        seen.add(text)
        result.append(text)

    return result


def _strict_bool(mapping: dict, key: str, default: bool = False) -> bool | None:
    value = mapping.get(key, default)

    if not isinstance(value, bool):
        return None

    return value


def normalize_html_security_review(value: object) -> dict | None:
    """Return one canonical HTML security-review record.

    Invalid or unknown review data fails closed by returning None.
    """

    if not isinstance(value, dict):
        return None

    if value.get("schema") != HTML_SECURITY_REVIEW_SCHEMA:
        return None

    try:
        version = int(value.get("version", 0))
    except (TypeError, ValueError):
        return None

    if version != HTML_SECURITY_REVIEW_VERSION:
        return None

    checksum = str(
        value.get("content_checksum_sha256", "")
    ).strip().lower()

    if not _SHA256_RE.fullmatch(checksum):
        return None

    detected = value.get("detected", {})
    approvals = value.get("approvals", {})

    if not isinstance(detected, dict) or not isinstance(approvals, dict):
        return None

    external_resource_origins = _normalize_string_list(
        detected.get("external_resource_origins", [])
    )
    external_embed_origins = _normalize_string_list(
        detected.get("external_embed_origins", [])
    )
    local_file_directories = _normalize_string_list(
        detected.get("local_file_directories")
    )
    approved_local_file_directories = _normalize_string_list(
        approvals.get("local_file_directories")
    )

    if (
        external_resource_origins is None
        or external_embed_origins is None
        or local_file_directories is None
        or approved_local_file_directories is None
    ):
        return None

    if not set(approved_local_file_directories).issubset(
        set(local_file_directories)
    ):
        return None

    external_resource_access = _strict_bool(
        detected,
        "external_resource_access",
        bool(external_resource_origins),
    )
    external_embed_access = _strict_bool(
        detected,
        "external_embed_access",
        bool(external_embed_origins),
    )

    file_chooser = _strict_bool(detected, "file_chooser")
    popup = _strict_bool(detected, "popup")
    top_level_navigation = _strict_bool(
        detected,
        "top_level_navigation",
    )

    audio = _strict_bool(approvals, "audio")
    external_resources = _strict_bool(
        approvals,
        "external_resources",
    )
    external_embeds = _strict_bool(
        approvals,
        "external_embeds",
    )

    if None in {
        external_resource_access,
        external_embed_access,
        file_chooser,
        popup,
        top_level_navigation,
        audio,
        external_resources,
        external_embeds,
    }:
        return None

    return {
        "schema": HTML_SECURITY_REVIEW_SCHEMA,
        "version": HTML_SECURITY_REVIEW_VERSION,
        "content_checksum_sha256": checksum,
        "detected": {
            "external_resource_access": external_resource_access,
            "external_resource_origins": external_resource_origins,
            "external_embed_access": external_embed_access,
            "external_embed_origins": external_embed_origins,
            "local_file_directories": local_file_directories,
            "file_chooser": file_chooser,
            "popup": popup,
            "top_level_navigation": top_level_navigation,
        },
        "approvals": {
            "audio": audio,
            "external_resources": external_resources,
            "external_embeds": external_embeds,
            "local_file_directories": approved_local_file_directories,
        },
    }


def build_html_security_review(
    content_checksum_sha256: str,
    detected: dict,
) -> dict:
    """Build a fresh local review with no operator approvals granted."""

    review = normalize_html_security_review(
        {
            "schema": HTML_SECURITY_REVIEW_SCHEMA,
            "version": HTML_SECURITY_REVIEW_VERSION,
            "content_checksum_sha256": content_checksum_sha256,
            "detected": detected,
            "approvals": {
                "audio": False,
                "external_resources": False,
                "external_embeds": False,
                "local_file_directories": [],
            },
        }
    )

    if review is None:
        raise ValueError(
            "Could not build HTML security review"
        )

    return review


def html_security_review_status(media: object) -> str:
    """Return the pre-service security readiness of one HTML Media record."""

    if (
        not isinstance(media, dict)
        or str(media.get("kind", "")).casefold() != "html"
    ):
        return "not_applicable"

    raw_review = media.get("html_security_review")

    if raw_review is None:
        return "unreviewed"

    review = normalize_html_security_review(raw_review)

    if review is None:
        return "invalid"

    current_checksum = str(
        media.get("package_checksum_sha256", "")
    ).strip().lower()

    if not _SHA256_RE.fullmatch(current_checksum):
        return "invalid"

    if review["content_checksum_sha256"] != current_checksum:
        return "stale"

    detected = review["detected"]
    approvals = review["approvals"]

    if (
        detected["file_chooser"]
        or detected["popup"]
        or detected["top_level_navigation"]
    ):
        return "blocked"

    # Package dependencies outside the managed tree cannot be granted by
    # an operator checkbox, including approvals saved before this policy.
    if (
        detected["local_file_directories"]
        or detected["external_resource_origins"]
    ):
        return "blocked"

    if (
        detected["external_resource_access"]
        and not approvals["external_resources"]
    ):
        return "needs_approval"

    if (
        detected["external_embed_access"]
        and not approvals["external_embeds"]
    ):
        return "needs_approval"

    return "ready"


def html_security_approval_is_current(
    media: object,
    approval: str,
) -> bool:
    """Return whether one approval applies to the current HTML bytes."""

    if approval not in HTML_SECURITY_APPROVALS:
        return False

    if not isinstance(media, dict):
        return False

    review = normalize_html_security_review(
        media.get("html_security_review")
    )

    if review is None:
        return False

    current_checksum = str(
        media.get("package_checksum_sha256", "")
    ).strip().lower()

    if review["content_checksum_sha256"] != current_checksum:
        return False

    return bool(review["approvals"][approval])


class HtmlSecurityInspectionError(RuntimeError):
    pass


_HTML_TEXT_EXTENSIONS = {
    ".html",
    ".htm",
    ".svg",
}

_CSS_TEXT_EXTENSIONS = {
    ".css",
}

_JAVASCRIPT_TEXT_EXTENSIONS = {
    ".js",
    ".mjs",
    ".cjs",
}

_EXTERNAL_SCHEMES = {
    "http",
    "https",
    "ws",
    "wss",
}

_CSS_URL_RE = re.compile(
    r"""url\(\s*(?P<quote>["']?)(?P<url>.*?)\1\s*\)""",
    re.IGNORECASE | re.DOTALL,
)

_CSS_IMPORT_RE = re.compile(
    r"""@import\s+(?:url\(\s*)?(?P<quote>["'])(?P<url>.*?)\1""",
    re.IGNORECASE | re.DOTALL,
)

_META_REFRESH_URL_RE = re.compile(
    r"""\burl\s*=""",
    re.IGNORECASE,
)

_FILE_API_RE = re.compile(
    r"""
    \b(
        showOpenFilePicker
        |showSaveFilePicker
        |showDirectoryPicker
        |chooseFileSystemEntries
    )\s*\(
    """,
    re.IGNORECASE | re.VERBOSE,
)

_POPUP_RE = re.compile(
    r"""\bwindow\s*\.\s*open\s*\(""",
    re.IGNORECASE,
)

_TOP_LEVEL_NAVIGATION_RE = re.compile(
    r"""
    (?:
        (?:
            (?:window|document)\s*\.\s*
        )?
        location
        (?:\s*\.\s*href)?
        \s*=
    )
    |
    (?:
        (?:
            window\s*\.\s*
        )?
        (?:top|parent)
        \s*\.\s*location
        (?:\s*\.\s*href)?
        \s*=
    )
    |
    (?:
        (?:
            window\s*\.\s*
        )?
        location
        \s*\.\s*(?:assign|replace)
        \s*\(
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

_FIRST_ARGUMENT_CALL_PATTERNS = (
    re.compile(
        r"""\bfetch\s*\(\s*(?P<arg>[^,\)\r\n]+)""",
        re.IGNORECASE,
    ),
    re.compile(
        r"""\bnavigator\s*\.\s*sendBeacon\s*\(\s*(?P<arg>[^,\)\r\n]+)""",
        re.IGNORECASE,
    ),
    re.compile(
        r"""\b(?:new\s+)?WebSocket\s*\(\s*(?P<arg>[^,\)\r\n]+)""",
        re.IGNORECASE,
    ),
    re.compile(
        r"""\b(?:new\s+)?EventSource\s*\(\s*(?P<arg>[^,\)\r\n]+)""",
        re.IGNORECASE,
    ),
)

_XHR_OPEN_RE = re.compile(
    r"""
    \.\s*open\s*\(
        \s*[^,]+,
        \s*(?P<arg>[^,\)\r\n]+)
    """,
    re.IGNORECASE | re.VERBOSE,
)

_PROPERTY_URL_ASSIGNMENT_RE = re.compile(
    r"""
    \.\s*(?:src|href)
    \s*=
    \s*(?P<arg>[^;\r\n]+)
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _new_html_security_detection() -> dict:
    return {
        "external_resource_access": False,
        "external_resource_origins": set(),
        "external_embed_access": False,
        "external_embed_origins": set(),
        "local_file_directories": set(),
        "missing_local_resources": set(),
        "file_chooser": False,
        "popup": False,
        "top_level_navigation": False,
    }


def _external_origin(value: object) -> str | None:
    text = str(value or "").strip()

    if not text:
        return None

    protocol_relative = text.startswith("//")
    parse_value = f"https:{text}" if protocol_relative else text

    try:
        parsed = urlsplit(parse_value)
    except ValueError:
        return None

    scheme = parsed.scheme.casefold()

    if scheme not in _EXTERNAL_SCHEMES or not parsed.hostname:
        return None

    host = parsed.hostname.casefold()

    if ":" in host and not host.startswith("["):
        host = f"[{host}]"

    try:
        port = parsed.port
    except ValueError:
        return None

    authority = host

    if port is not None:
        authority = f"{authority}:{port}"

    if protocol_relative:
        return f"//{authority}"

    return f"{scheme}://{authority}"


def _display_local_directory(
    directory: Path,
) -> str:
    directory = Path(directory).expanduser().resolve()
    home = Path.home().expanduser().resolve()

    try:
        relative = directory.relative_to(home)
    except ValueError:
        return directory.as_posix()

    if not relative.parts:
        return "~"

    return f"~/{relative.as_posix()}"


def _local_file_directory(
    value: object,
    *,
    root: Path,
    source_path: Path,
) -> str | None:
    """Return one directory scope when a resource leaves the managed tree."""

    text = str(value or "").strip()

    if not text:
        return None

    # Protocol-relative references are network resources and are handled by
    # _external_origin().
    if text.startswith("//"):
        return None

    try:
        parsed = urlsplit(text)
    except ValueError:
        return None

    scheme = parsed.scheme.casefold()

    if scheme in _EXTERNAL_SCHEMES:
        return None

    # data:, blob:, javascript:, mailto:, etc. are not filesystem paths.
    if scheme and scheme != "file":
        return None

    path_text = (
        url2pathname(parsed.path)
        if scheme == "file"
        else unquote(parsed.path)
    )

    if not path_text:
        return None

    if scheme == "file":
        if (
            parsed.netloc
            and parsed.netloc.casefold()
            != "localhost"
        ):
            path_text = url2pathname(
                f"//{parsed.netloc}{parsed.path}"
            )

        candidate = Path(path_text)

        if not candidate.is_absolute():
            return None

    elif path_text.startswith("/"):
        candidate = Path(path_text)

    else:
        candidate = (
            Path(source_path).parent
            / path_text
        )

    try:
        candidate = candidate.expanduser().resolve()
        managed_root = Path(root).expanduser().resolve()
    except (OSError, RuntimeError):
        return None

    try:
        candidate.relative_to(managed_root)
        return None
    except ValueError:
        pass

    if path_text.endswith(("/", "\\")):
        directory = candidate
    else:
        directory = candidate.parent

    return _display_local_directory(
        directory
    )


def _missing_local_resource(
    value: object,
    *,
    root: Path,
    source_path: Path,
) -> str | None:
    """Return a missing statically resolvable resource inside the managed tree."""

    text = str(value or "").strip()

    if not text or text.startswith("//"):
        return None

    try:
        parsed = urlsplit(text)
    except ValueError:
        return None

    # A resolved document base can produce a package-local file: URL.
    # Other schemes and root-absolute paths keep their existing checks.
    scheme = parsed.scheme.casefold()
    if (scheme and scheme != "file") or (
        not scheme and parsed.path.startswith("/")
    ):
        return None

    if scheme == "file":
        if (
            parsed.netloc
            and parsed.netloc.casefold() != "localhost"
        ):
            return None
        path_text = url2pathname(parsed.path)
    else:
        path_text = unquote(parsed.path)

    if not path_text:
        return None

    try:
        candidate = (
            Path(path_text)
            if scheme == "file"
            else Path(source_path).parent / path_text
        ).expanduser().resolve()
        managed_root = Path(root).expanduser().resolve()
    except (OSError, RuntimeError):
        return None

    try:
        relative = candidate.relative_to(managed_root)
    except ValueError:
        return None

    if candidate.exists():
        return None

    return relative.as_posix()


def _resolve_resource_reference(
    value: object,
    base_url: str | None,
) -> str:
    text = str(value or "").strip()
    if not text or not base_url or text.startswith("//"):
        return text
    try:
        return urljoin(base_url, text)
    except ValueError:
        return text


def _record_external_resource(
    detected: dict,
    value: object,
    *,
    root: Path | None = None,
    source_path: Path | None = None,
    base_url: str | None = None,
    check_missing: bool = True,
) -> None:
    value = _resolve_resource_reference(value, base_url)
    origin = _external_origin(value)

    if origin is not None:
        detected["external_resource_access"] = True
        detected["external_resource_origins"].add(origin)
        return

    if root is None or source_path is None:
        return

    directory = _local_file_directory(
        value,
        root=root,
        source_path=source_path,
    )

    if directory is not None:
        detected["local_file_directories"].add(
            directory
        )
        return

    if not check_missing:
        return

    missing = _missing_local_resource(
        value,
        root=root,
        source_path=source_path,
    )

    if missing is not None:
        detected["missing_local_resources"].add(
            missing
        )


def _record_external_embed(
    detected: dict,
    value: object,
    *,
    root: Path | None = None,
    source_path: Path | None = None,
    base_url: str | None = None,
) -> None:
    value = _resolve_resource_reference(value, base_url)
    origin = _external_origin(value)

    if origin is not None:
        detected["external_embed_access"] = True
        detected["external_embed_origins"].add(origin)
        return

    if root is None or source_path is None:
        return

    directory = _local_file_directory(
        value,
        root=root,
        source_path=source_path,
    )

    if directory is not None:
        detected["local_file_directories"].add(
            directory
        )
        return

    missing = _missing_local_resource(
        value,
        root=root,
        source_path=source_path,
    )

    if missing is not None:
        detected["missing_local_resources"].add(
            missing
        )


def _javascript_literal(value: str) -> str | None:
    text = str(value).strip()

    if len(text) < 2:
        return None

    quote = text[0]

    if quote not in {'"', "'"} or text[-1] != quote:
        return None

    return text[1:-1]


def _scan_javascript(
    text: str,
    detected: dict,
    *,
    root: Path | None = None,
    source_path: Path | None = None,
    base_url: str | None = None,
) -> None:
    if _FILE_API_RE.search(text):
        detected["file_chooser"] = True

    if _POPUP_RE.search(text):
        detected["popup"] = True

    if _TOP_LEVEL_NAVIGATION_RE.search(text):
        detected["top_level_navigation"] = True

    for pattern in _FIRST_ARGUMENT_CALL_PATTERNS:
        for match in pattern.finditer(text):
            argument = match.group("arg")
            literal = _javascript_literal(argument)

            if literal is None:
                # CRS can see the network API call but cannot statically
                # determine where its runtime value will point.
                detected["external_resource_access"] = True
                continue

            _record_external_resource(
                detected,
                literal,
                root=root,
                source_path=source_path,
                base_url=base_url,
            )

    if "XMLHttpRequest" in text:
        matches = list(_XHR_OPEN_RE.finditer(text))

        if not matches and ".open(" in text:
            detected["external_resource_access"] = True

        for match in matches:
            literal = _javascript_literal(
                match.group("arg")
            )

            if literal is None:
                detected["external_resource_access"] = True
                continue

            _record_external_resource(
                detected,
                literal,
                root=root,
                source_path=source_path,
                base_url=base_url,
            )

    for match in _PROPERTY_URL_ASSIGNMENT_RE.finditer(text):
        literal = _javascript_literal(
            match.group("arg")
        )

        if literal is None:
            continue

        _record_external_resource(
            detected,
            literal,
            root=root,
            source_path=source_path,
            base_url=base_url,
        )


def _scan_css(
    text: str,
    detected: dict,
    *,
    root: Path | None = None,
    source_path: Path | None = None,
    base_url: str | None = None,
) -> None:
    for match in _CSS_URL_RE.finditer(text):
        _record_external_resource(
            detected,
            match.group("url"),
            root=root,
            source_path=source_path,
            base_url=base_url,
        )

    for match in _CSS_IMPORT_RE.finditer(text):
        _record_external_resource(
            detected,
            match.group("url"),
            root=root,
            source_path=source_path,
            base_url=base_url,
        )


def _html_reference_navigates_main_frame(
    value: str,
) -> bool:
    text = str(value or "").strip()

    if not text or text.startswith("#"):
        return False

    if text.casefold().startswith("javascript:"):
        return False

    return True


class _HtmlSecurityParser(HTMLParser):
    _RESOURCE_ATTRIBUTES = {
        "script": ("src",),
        "link": ("href",),
        "img": ("src",),
        "audio": ("src",),
        "video": ("src", "poster"),
        "source": ("src",),
        "track": ("src",),
        "object": ("data",),
        "embed": ("src",),
        "input": ("src",),
    }

    def __init__(
        self,
        detected: dict,
        *,
        root: Path,
        source_path: Path,
        base_url: str | None = None,
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.detected = detected
        self.root = Path(root)
        self.source_path = Path(source_path)
        self._base_url = base_url
        self._base_href_seen = False
        self._capture_tag = ""
        self._captured_text: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self._handle_tag(
            tag,
            attrs,
        )

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self._handle_tag(
            tag,
            attrs,
        )

    def _handle_tag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        tag = str(tag).casefold()

        attributes = {
            str(name).casefold(): str(value or "")
            for name, value in attrs
        }

        if (
            tag == "base"
            and "href" in attributes
            and not self._base_href_seen
        ):
            href = attributes["href"]
            _record_external_resource(
                self.detected,
                href,
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
                check_missing=False,
            )
            inherited_base = self._base_url or self.source_path.as_uri()
            self._base_url = (
                _resolve_resource_reference(href, inherited_base)
                if href
                else inherited_base
            )
            self._base_href_seen = True

        if tag == "input" and attributes.get("type", "").casefold() == "file":
            self.detected["file_chooser"] = True

        if tag == "iframe":
            _record_external_embed(
                self.detected,
                attributes.get("src", ""),
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
            )

            srcdoc = attributes.get("srcdoc", "")

            if srcdoc:
                nested = _HtmlSecurityParser(
                    self.detected,
                    root=self.root,
                    source_path=self.source_path,
                    base_url=self._base_url,
                )
                nested.feed(srcdoc)
                nested.close()

        for attribute in self._RESOURCE_ATTRIBUTES.get(tag, ()):
            _record_external_resource(
                self.detected,
                attributes.get(attribute, ""),
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
            )

        if tag in {"img", "source"}:
            srcset = attributes.get("srcset", "")

            for candidate in srcset.split(","):
                parts = candidate.strip().split(None, 1)

                if not parts:
                    continue

                _record_external_resource(
                    self.detected,
                    parts[0],
                    root=self.root,
                    source_path=self.source_path,
                    base_url=self._base_url,
                )

        if tag == "form":
            action = attributes.get("action", "")

            _record_external_resource(
                self.detected,
                action,
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
            )

            target = attributes.get(
                "target",
                "",
            ).strip().casefold()

            if target == "_blank":
                self.detected["popup"] = True
            elif (
                action
                and target
                in {
                    "",
                    "_self",
                    "_parent",
                    "_top",
                }
            ):
                self.detected[
                    "top_level_navigation"
                ] = True
            elif action and not target:
                self.detected[
                    "top_level_navigation"
                ] = True

        if tag == "a":
            href = attributes.get("href", "")
            target = attributes.get(
                "target",
                "",
            ).strip().casefold()

            if href.casefold().startswith("javascript:"):
                _scan_javascript(
                    href.split(":", 1)[1],
                    self.detected,
                    root=self.root,
                    source_path=self.source_path,
                    base_url=self._base_url,
                )
            elif target == "_blank":
                self.detected["popup"] = True
            elif (
                _html_reference_navigates_main_frame(
                    href
                )
                and (
                    not target
                    or target
                    in {
                        "_self",
                        "_parent",
                        "_top",
                    }
                )
            ):
                self.detected[
                    "top_level_navigation"
                ] = True

        if tag == "meta":
            if (
                attributes.get(
                    "http-equiv",
                    "",
                ).strip().casefold()
                == "refresh"
                and _META_REFRESH_URL_RE.search(
                    attributes.get(
                        "content",
                        "",
                    )
                )
            ):
                self.detected[
                    "top_level_navigation"
                ] = True

        style = attributes.get("style", "")

        if style:
            _scan_css(
                style,
                self.detected,
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
            )

        for name, value in attributes.items():
            if name.startswith("on") and value:
                _scan_javascript(
                    value,
                    self.detected,
                    root=self.root,
                    source_path=self.source_path,
                    base_url=self._base_url,
                )

        if tag in {"script", "style"}:
            self._capture_tag = tag
            self._captured_text = []

    def handle_data(
        self,
        data: str,
    ) -> None:
        if self._capture_tag:
            self._captured_text.append(data)

    def handle_endtag(
        self,
        tag: str,
    ) -> None:
        tag = str(tag).casefold()

        if tag != self._capture_tag:
            return

        text = "".join(
            self._captured_text
        )

        if tag == "script":
            _scan_javascript(
                text,
                self.detected,
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
            )
        elif tag == "style":
            _scan_css(
                text,
                self.detected,
                root=self.root,
                source_path=self.source_path,
                base_url=self._base_url,
            )

        self._capture_tag = ""
        self._captured_text = []


def inspect_html_security_tree(
    root: Path,
    entry_point: str,
) -> dict:
    """Statically inspect one managed HTML tree for security-sensitive behavior.

    This is a best-effort preflight inspection. It reports only behavior CRS can
    identify statically; it does not claim that arbitrary JavaScript is safe.
    """

    root = Path(root).expanduser().resolve()

    if not root.is_dir():
        raise HtmlSecurityInspectionError(
            "HTML security inspection root is missing"
        )

    relative_entry = Path(
        str(entry_point).replace("\\", "/")
    )

    if (
        relative_entry.is_absolute()
        or ".." in relative_entry.parts
        or not relative_entry.parts
    ):
        raise HtmlSecurityInspectionError(
            "HTML security inspection entry point is invalid"
        )

    entry = (
        root
        / relative_entry
    ).resolve()

    try:
        entry.relative_to(root)
    except ValueError as error:
        raise HtmlSecurityInspectionError(
            "HTML security inspection entry point leaves its root"
        ) from error

    if (
        not entry.is_file()
        or entry.suffix.casefold()
        not in _HTML_TEXT_EXTENSIONS
    ):
        raise HtmlSecurityInspectionError(
            "HTML security inspection entry point is missing"
        )

    detected = _new_html_security_detection()

    for path in sorted(
        root.rglob("*")
    ):
        if (
            not path.is_file()
            or path.is_symlink()
        ):
            continue

        suffix = path.suffix.casefold()

        if (
            suffix not in _HTML_TEXT_EXTENSIONS
            and suffix not in _CSS_TEXT_EXTENSIONS
            and suffix not in _JAVASCRIPT_TEXT_EXTENSIONS
        ):
            continue

        try:
            text = path.read_text(
                encoding="utf-8",
                errors="replace",
            )
        except OSError as error:
            raise HtmlSecurityInspectionError(
                f"Could not inspect HTML file: {path.name}"
            ) from error

        if suffix in _HTML_TEXT_EXTENSIONS:
            parser = _HtmlSecurityParser(
                detected,
                root=root,
                source_path=path,
            )

            try:
                parser.feed(text)
                parser.close()
            except Exception as error:
                raise HtmlSecurityInspectionError(
                    f"Could not inspect HTML markup: {path.name}"
                ) from error

        elif suffix in _CSS_TEXT_EXTENSIONS:
            _scan_css(
                text,
                detected,
                root=root,
                source_path=path,
            )

        elif suffix in _JAVASCRIPT_TEXT_EXTENSIONS:
            _scan_javascript(
                text,
                detected,
                root=root,
                source_path=path,
            )

    return {
        "external_resource_access": bool(
            detected[
                "external_resource_access"
            ]
        ),
        "external_resource_origins": sorted(
            detected[
                "external_resource_origins"
            ]
        ),
        "external_embed_access": bool(
            detected[
                "external_embed_access"
            ]
        ),
        "external_embed_origins": sorted(
            detected[
                "external_embed_origins"
            ]
        ),
        "local_file_directories": sorted(
            detected[
                "local_file_directories"
            ]
        ),
        "missing_local_resources": sorted(
            detected[
                "missing_local_resources"
            ]
        ),
        "file_chooser": bool(
            detected["file_chooser"]
        ),
        "popup": bool(
            detected["popup"]
        ),
        "top_level_navigation": bool(
            detected[
                "top_level_navigation"
            ]
        ),
    }
