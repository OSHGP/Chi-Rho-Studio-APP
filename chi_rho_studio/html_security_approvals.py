from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from pathlib import Path

from .html_security import (
    HTML_SECURITY_REVIEW_SCHEMA,
    HTML_SECURITY_REVIEW_VERSION,
    normalize_html_security_review,
)


HTML_SECURITY_APPROVALS_SCHEMA = (
    "chi-rho-studio.html-security-approvals"
)
HTML_SECURITY_APPROVALS_VERSION = 1

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _normalize_string_list(
    value: object,
) -> list[str] | None:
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


def _strict_bool(
    mapping: dict,
    key: str,
) -> bool | None:
    value = mapping.get(key)

    if not isinstance(value, bool):
        return None

    return value


def _normalize_scoped_approval(
    value: object,
) -> dict | None:
    if not isinstance(value, dict):
        return None

    granted = _strict_bool(
        value,
        "granted",
    )
    access_detected = _strict_bool(
        value,
        "access_detected",
    )
    origins = _normalize_string_list(
        value.get("origins", [])
    )

    if (
        granted is None
        or access_detected is None
        or origins is None
    ):
        return None

    if origins and not access_detected:
        return None

    if granted and not access_detected:
        return None

    return {
        "granted": granted,
        "access_detected": access_detected,
        "origins": origins,
    }


def normalize_html_security_approval_entry(
    value: object,
) -> dict | None:
    """Return one canonical locally remembered approval entry."""

    if not isinstance(value, dict):
        return None

    if (
        value.get("review_schema")
        != HTML_SECURITY_REVIEW_SCHEMA
    ):
        return None

    try:
        review_version = int(
            value.get("review_version", 0)
        )
    except (TypeError, ValueError):
        return None

    if (
        review_version
        != HTML_SECURITY_REVIEW_VERSION
    ):
        return None

    approvals = value.get(
        "approvals",
        {},
    )

    if not isinstance(approvals, dict):
        return None

    audio = _strict_bool(
        approvals,
        "audio",
    )
    external_resources = (
        _normalize_scoped_approval(
            approvals.get(
                "external_resources",
                {},
            )
        )
    )
    external_embeds = (
        _normalize_scoped_approval(
            approvals.get(
                "external_embeds",
                {},
            )
        )
    )
    local_file_directories = (
        _normalize_string_list(
            approvals.get(
                "local_file_directories",
                [],
            )
        )
    )

    if (
        audio is None
        or external_resources is None
        or external_embeds is None
        or local_file_directories is None
    ):
        return None

    return {
        "review_schema": (
            HTML_SECURITY_REVIEW_SCHEMA
        ),
        "review_version": (
            HTML_SECURITY_REVIEW_VERSION
        ),
        "approvals": {
            "audio": audio,
            "external_resources": (
                external_resources
            ),
            "external_embeds": (
                external_embeds
            ),
            "local_file_directories": (
                local_file_directories
            ),
        },
    }


def html_security_approval_entry_from_review(
    review: object,
) -> dict:
    """Capture locally granted scope from one current review."""

    normalized = normalize_html_security_review(
        review
    )

    if normalized is None:
        raise ValueError(
            "Cannot remember an invalid HTML security review"
        )

    detected = normalized["detected"]
    approvals = normalized["approvals"]

    resource_detected = bool(
        detected["external_resource_access"]
    )
    embed_detected = bool(
        detected["external_embed_access"]
    )

    entry = {
        "review_schema": (
            HTML_SECURITY_REVIEW_SCHEMA
        ),
        "review_version": (
            HTML_SECURITY_REVIEW_VERSION
        ),
        "approvals": {
            "audio": bool(
                approvals["audio"]
            ),
            "external_resources": {
                "granted": bool(
                    approvals[
                        "external_resources"
                    ]
                    and resource_detected
                ),
                "access_detected": (
                    resource_detected
                ),
                "origins": (
                    list(
                        detected[
                            "external_resource_origins"
                        ]
                    )
                    if (
                        approvals[
                            "external_resources"
                        ]
                        and resource_detected
                    )
                    else []
                ),
            },
            "external_embeds": {
                "granted": bool(
                    approvals[
                        "external_embeds"
                    ]
                    and embed_detected
                ),
                "access_detected": (
                    embed_detected
                ),
                "origins": (
                    list(
                        detected[
                            "external_embed_origins"
                        ]
                    )
                    if (
                        approvals[
                            "external_embeds"
                        ]
                        and embed_detected
                    )
                    else []
                ),
            },
            "local_file_directories": list(
                approvals[
                    "local_file_directories"
                ]
            ),
        },
    }

    normalized_entry = (
        normalize_html_security_approval_entry(
            entry
        )
    )

    if normalized_entry is None:
        raise ValueError(
            "Could not build HTML security approval memory"
        )

    return normalized_entry


def _scoped_approval_applies(
    remembered: dict,
    *,
    access_detected: bool,
    origins: list[str],
) -> bool:
    if (
        not access_detected
        or not remembered["granted"]
        or not remembered["access_detected"]
    ):
        return False

    current_origins = set(origins)
    remembered_origins = set(
        remembered["origins"]
    )

    # An empty origin set while access is detected means CRS
    # could not statically name the destination. Do not treat
    # named and unnamed scopes as interchangeable.
    if not current_origins:
        return not remembered_origins

    if not remembered_origins:
        return False

    return current_origins.issubset(
        remembered_origins
    )


def restore_html_security_approvals(
    review: object,
    remembered_entry: object,
) -> dict:
    """Restore only remembered grants valid for a fresh review."""

    normalized_review = (
        normalize_html_security_review(
            review
        )
    )

    if normalized_review is None:
        raise ValueError(
            "Cannot restore approvals onto an invalid HTML security review"
        )

    remembered = (
        normalize_html_security_approval_entry(
            remembered_entry
        )
    )

    if remembered is None:
        return normalized_review

    restored = copy.deepcopy(
        normalized_review
    )

    detected = restored["detected"]
    approvals = restored["approvals"]
    remembered_approvals = remembered[
        "approvals"
    ]

    approvals["audio"] = bool(
        remembered_approvals["audio"]
    )

    approvals["external_resources"] = (
        _scoped_approval_applies(
            remembered_approvals[
                "external_resources"
            ],
            access_detected=bool(
                detected[
                    "external_resource_access"
                ]
            ),
            origins=list(
                detected[
                    "external_resource_origins"
                ]
            ),
        )
    )

    approvals["external_embeds"] = (
        _scoped_approval_applies(
            remembered_approvals[
                "external_embeds"
            ],
            access_detected=bool(
                detected[
                    "external_embed_access"
                ]
            ),
            origins=list(
                detected[
                    "external_embed_origins"
                ]
            ),
        )
    )

    remembered_directories = set(
        remembered_approvals[
            "local_file_directories"
        ]
    )

    approvals[
        "local_file_directories"
    ] = [
        directory
        for directory in detected[
            "local_file_directories"
        ]
        if directory in remembered_directories
    ]

    canonical = normalize_html_security_review(
        restored
    )

    if canonical is None:
        raise ValueError(
            "Could not restore HTML security approvals"
        )

    return canonical


def _normalize_payload(
    value: object,
) -> dict | None:
    if not isinstance(value, dict):
        return None

    if (
        value.get("schema")
        != HTML_SECURITY_APPROVALS_SCHEMA
    ):
        return None

    try:
        version = int(
            value.get("version", 0)
        )
    except (TypeError, ValueError):
        return None

    if version != HTML_SECURITY_APPROVALS_VERSION:
        return None

    raw_entries = value.get(
        "entries",
        {},
    )

    if not isinstance(raw_entries, dict):
        return None

    entries: dict[str, dict] = {}

    for raw_checksum, raw_entry in raw_entries.items():
        checksum = str(
            raw_checksum
        ).strip().lower()

        if not _SHA256_RE.fullmatch(
            checksum
        ):
            return None

        if checksum in entries:
            return None

        entry = (
            normalize_html_security_approval_entry(
                raw_entry
            )
        )

        if entry is None:
            return None

        entries[checksum] = entry

    return {
        "schema": (
            HTML_SECURITY_APPROVALS_SCHEMA
        ),
        "version": (
            HTML_SECURITY_APPROVALS_VERSION
        ),
        "entries": entries,
    }


class HtmlSecurityApprovalStore:
    """Workspace-local approval memory keyed by exact HTML checksum."""

    def __init__(
        self,
        path: Path,
    ):
        self.path = (
            Path(path)
            .expanduser()
            .resolve()
        )
        self.entries: dict[str, dict] = {}
        self.load_warning = ""
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            self.entries = {}
            return

        try:
            raw = json.loads(
                self.path.read_text(
                    encoding="utf-8"
                )
            )
            payload = _normalize_payload(
                raw
            )

            if payload is None:
                raise ValueError(
                    "Unsupported or invalid HTML security approval memory"
                )

            self.entries = payload[
                "entries"
            ]

        except (
            OSError,
            ValueError,
            TypeError,
            json.JSONDecodeError,
            AttributeError,
        ) as error:
            timestamp = datetime.now().strftime(
                "%Y%m%d-%H%M%S"
            )
            backup = self.path.with_name(
                f"{self.path.name}.invalid-{timestamp}"
            )

            try:
                self.path.replace(
                    backup
                )
            except OSError:
                backup = self.path

            self.entries = {}
            self.load_warning = (
                "The HTML security approval memory was invalid "
                "and no remembered approvals were loaded. "
                f"Preserved file: {backup}. Error: {error}"
            )

    def _payload(self) -> dict:
        return {
            "schema": (
                HTML_SECURITY_APPROVALS_SCHEMA
            ),
            "version": (
                HTML_SECURITY_APPROVALS_VERSION
            ),
            "entries": {
                checksum: copy.deepcopy(
                    self.entries[checksum]
                )
                for checksum in sorted(
                    self.entries
                )
            },
        }

    def save(self) -> None:
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary = self.path.with_suffix(
            self.path.suffix + ".tmp"
        )
        temporary.write_text(
            json.dumps(
                self._payload(),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        temporary.replace(
            self.path
        )

    def get(
        self,
        checksum: str,
    ) -> dict | None:
        checksum = str(
            checksum
        ).strip().lower()

        if not _SHA256_RE.fullmatch(
            checksum
        ):
            return None

        entry = self.entries.get(
            checksum
        )

        return (
            copy.deepcopy(entry)
            if entry is not None
            else None
        )

    def remember_review(
        self,
        review: object,
    ) -> None:
        normalized_review = (
            normalize_html_security_review(
                review
            )
        )

        if normalized_review is None:
            raise ValueError(
                "Cannot remember an invalid HTML security review"
            )

        checksum = normalized_review[
            "content_checksum_sha256"
        ]

        self.entries[checksum] = (
            html_security_approval_entry_from_review(
                normalized_review
            )
        )
        self.save()

    def restore_review(
        self,
        review: object,
    ) -> dict:
        normalized_review = (
            normalize_html_security_review(
                review
            )
        )

        if normalized_review is None:
            raise ValueError(
                "Cannot restore an invalid HTML security review"
            )

        remembered = self.get(
            normalized_review[
                "content_checksum_sha256"
            ]
        )

        if remembered is None:
            return normalized_review

        return restore_html_security_approvals(
            normalized_review,
            remembered,
        )
