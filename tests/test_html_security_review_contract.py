from __future__ import annotations

import copy
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_security import (
    HTML_SECURITY_REVIEW_SCHEMA,
    HTML_SECURITY_REVIEW_VERSION,
    html_security_approval_is_current,
    html_security_review_status,
    normalize_html_security_review,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


def review_for(
    media: dict,
    *,
    resources: list[str] | None = None,
    embeds: list[str] | None = None,
    local_directories: list[str] | None = None,
    file_chooser: bool = False,
    popup: bool = False,
    top_navigation: bool = False,
    audio: bool = False,
    approve_resources: bool = False,
    approve_embeds: bool = False,
    approve_local_directories: list[str] | None = None,
) -> dict:
    return {
        "schema": HTML_SECURITY_REVIEW_SCHEMA,
        "version": HTML_SECURITY_REVIEW_VERSION,
        "content_checksum_sha256": media[
            "package_checksum_sha256"
        ],
        "detected": {
            "external_resource_origins": list(resources or []),
            "external_embed_origins": list(embeds or []),
            "local_file_directories": list(
                local_directories or []
            ),
            "file_chooser": file_chooser,
            "popup": popup,
            "top_level_navigation": top_navigation,
        },
        "approvals": {
            "audio": audio,
            "external_resources": approve_resources,
            "external_embeds": approve_embeds,
            "local_file_directories": list(
                approve_local_directories or []
            ),
        },
    }


with TemporaryDirectory() as temporary:
    root = Path(temporary)

    source = root / "source"
    source.mkdir()
    entry = source / "index.html"
    entry.write_text(
        "<!doctype html><title>Security Test</title>",
        encoding="utf-8",
    )

    library = MediaLibrary(root / "library")
    media = library.import_html(entry, "Security Test")

    # Import integration now creates a fresh local preflight review.
    assert html_security_review_status(media) == "ready"
    assert not html_security_approval_is_current(media, "audio")

    # The model still fails closed when a review has not been performed.
    unreviewed = copy.deepcopy(media)
    unreviewed.pop("html_security_review", None)

    assert html_security_review_status(unreviewed) == "unreviewed"
    assert not html_security_approval_is_current(
        unreviewed,
        "audio",
    )

    # A statically known web dependency cannot be approved, including a
    # previously saved approval for these exact bytes.
    review = review_for(
        media,
        resources=["https://cdn.example"],
    )
    normalized = normalize_html_security_review(review)

    assert normalized is not None
    assert html_security_review_status(
        {
            **media,
            "html_security_review": normalized,
        }
    ) == "blocked"

    review["approvals"]["external_resources"] = True
    review["approvals"]["audio"] = True

    saved = library.update_html_security_review(
        media["id"],
        review,
    )

    assert html_security_review_status(saved) == "blocked"
    assert html_security_approval_is_current(saved, "audio")

    # Outside-package local files remain blocked even when older review
    # metadata contains a directory approval.
    local_directory = "~/Downloads/example/audio"
    local_review = review_for(
        media,
        local_directories=[
            local_directory,
        ],
    )
    local_media = {
        **media,
        "html_security_review": local_review,
    }

    assert (
        html_security_review_status(
            local_media
        )
        == "blocked"
    )

    local_review[
        "approvals"
    ][
        "local_file_directories"
    ] = [
        local_directory,
    ]

    approved_local = {
        **media,
        "html_security_review": local_review,
    }

    assert (
        html_security_review_status(
            approved_local
        )
        == "blocked"
    )

    # A review cannot smuggle in permission for a directory that was not
    # detected in the installed HTML.
    invalid_local = copy.deepcopy(
        local_review
    )
    invalid_local[
        "approvals"
    ][
        "local_file_directories"
    ].append(
        "~/Documents/not-detected"
    )

    assert (
        normalize_html_security_review(
            invalid_local
        )
        is None
    )

    # An unknown runtime destination can be reviewed because the CEF
    # package boundary still confines actual requests to package files.
    dynamic_review = review_for(media)
    dynamic_review["detected"]["external_resource_access"] = True
    dynamic_media = {
        **media,
        "html_security_review": dynamic_review,
    }
    assert html_security_review_status(dynamic_media) == "needs_approval"
    dynamic_review["approvals"]["external_resources"] = True
    assert html_security_review_status(dynamic_media) == "ready"

    # Audio is optional permission and does not itself gate readiness.
    silent_review = review_for(media)
    silent = {
        **media,
        "html_security_review": silent_review,
    }
    assert html_security_review_status(silent) == "ready"
    assert not html_security_approval_is_current(
        silent,
        "audio",
    )

    # Hard-restricted browser behavior is not operator-approvable.
    blocked_review = review_for(
        media,
        file_chooser=True,
    )
    blocked = {
        **media,
        "html_security_review": blocked_review,
    }
    assert html_security_review_status(blocked) == "blocked"

    # A review for different bytes must fail closed.
    stale = copy.deepcopy(saved)
    stale["package_checksum_sha256"] = "0" * 64
    assert html_security_review_status(stale) == "stale"
    assert not html_security_approval_is_current(stale, "audio")

    bad_review = copy.deepcopy(review)
    bad_review["content_checksum_sha256"] = "1" * 64

    try:
        library.update_html_security_review(
            media["id"],
            bad_review,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "A security review for different HTML bytes was accepted"
        )

    # Relinking different HTML bytes invalidates prior approval.
    replacement = root / "replacement"
    replacement.mkdir()
    replacement_entry = replacement / "index.html"
    replacement_entry.write_text(
        "<!doctype html><title>Changed</title><p>Different bytes</p>",
        encoding="utf-8",
    )

    relinked = library.relink(
        media["id"],
        replacement_entry,
    )

    # Changed HTML is immediately rescanned. The prior approval does not
    # survive, but harmless replacement content can be ready after preflight.
    assert "html_security_review" in relinked
    assert html_security_review_status(relinked) == "ready"

    assert not html_security_approval_is_current(
        relinked,
        "audio",
    )
    assert not html_security_approval_is_current(
        relinked,
        "external_resources",
    )
    assert not html_security_approval_is_current(
        relinked,
        "external_embeds",
    )

    # Portable metadata cannot grant permission on another workstation.
    foreign_root = root / "foreign-library"
    foreign = MediaLibrary(foreign_root)

    packaged = foreign.import_packaged_html(
        replacement_entry,
        metadata={
            "title": "Foreign HTML",
            "html_security_review": review_for(
                relinked,
                audio=True,
                approve_resources=True,
                approve_embeds=True,
            ),
        },
    )

    # Portable HTML is reviewed locally, but foreign approval is discarded.
    assert "html_security_review" in packaged
    assert html_security_review_status(packaged) == "ready"
    assert not html_security_approval_is_current(
        packaged,
        "audio",
    )
    assert not html_security_approval_is_current(
        packaged,
        "external_resources",
    )
    assert not html_security_approval_is_current(
        packaged,
        "external_embeds",
    )


print("HTML security review contract tests passed.")
