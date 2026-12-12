from __future__ import annotations

import copy
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_security import (
    html_security_approval_is_current,
    html_security_review_status,
)
from chi_rho_studio.html_security_approvals import (
    HtmlSecurityApprovalStore,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
)


with TemporaryDirectory() as temporary:
    root = Path(temporary)
    approval_path = (
        root
        / "workspace"
        / "html_security_approvals.json"
    )

    source = root / "source"
    source.mkdir()
    entry = source / "index.html"
    entry.write_text(
        """
<!doctype html>
<html>
<head>
    <script>fetch(resourceUrl);</script>
</head>
<body>
    <p>Approval-memory integration test</p>
</body>
</html>
""",
        encoding="utf-8",
    )

    # A permanent/local library records an operator decision.
    host = MediaLibrary(
        root / "host-media",
        html_security_approvals_path=approval_path,
    )
    media = host.import_html(
        entry,
        "Approval Test",
    )

    assert (
        html_security_review_status(media)
        == "needs_approval"
    )

    approved_review = copy.deepcopy(
        media["html_security_review"]
    )
    approved_review["approvals"]["audio"] = True
    approved_review[
        "approvals"
    ][
        "external_resources"
    ] = True

    approved = host.update_html_security_review(
        media["id"],
        approved_review,
    )

    assert (
        html_security_review_status(approved)
        == "ready"
    )
    assert html_security_approval_is_current(
        approved,
        "audio",
    )
    assert html_security_approval_is_current(
        approved,
        "external_resources",
    )

    checksum = approved[
        "package_checksum_sha256"
    ]

    store = HtmlSecurityApprovalStore(
        approval_path
    )
    assert store.get(checksum) is not None

    # First isolated Guest-style restore gets a fresh local scan,
    # then recovers only this workstation's exact-checksum approval.
    guest_one = MediaLibrary(
        root / "guest-one",
        url_prefix=".guest-session/one",
        html_security_approvals_path=approval_path,
    )

    restored_one = guest_one.import_packaged_html(
        entry,
        metadata={
            "title": "Foreign Packaged Copy",
            "html_security_review": {
                "schema": "foreign-package-must-not-be-trusted",
            },
        },
    )

    assert (
        restored_one[
            "package_checksum_sha256"
        ]
        == checksum
    )
    assert (
        html_security_review_status(
            restored_one
        )
        == "ready"
    )
    assert html_security_approval_is_current(
        restored_one,
        "audio",
    )
    assert html_security_approval_is_current(
        restored_one,
        "external_resources",
    )

    # Reopening into a brand-new temporary Guest library recovers
    # the same locally remembered decision again.
    guest_two = MediaLibrary(
        root / "guest-two",
        url_prefix=".guest-session/two",
        html_security_approvals_path=approval_path,
    )

    restored_two = guest_two.import_packaged_html(
        entry,
        metadata={
            "title": "Same Guest HTML",
        },
    )

    assert (
        html_security_review_status(
            restored_two
        )
        == "ready"
    )
    assert html_security_approval_is_current(
        restored_two,
        "audio",
    )
    assert html_security_approval_is_current(
        restored_two,
        "external_resources",
    )

    # Different bytes get a different checksum and cannot inherit
    # the old approval even if foreign metadata claims approval.
    changed_source = root / "changed-source"
    changed_source.mkdir()
    changed_entry = (
        changed_source
        / "index.html"
    )
    changed_entry.write_text(
        """
<!doctype html>
<html>
<head>
    <script>fetch(resourceUrl);</script>
</head>
<body>
    <p>Changed bytes</p>
</body>
</html>
""",
        encoding="utf-8",
    )

    foreign_claim = copy.deepcopy(
        approved[
            "html_security_review"
        ]
    )

    changed_guest = MediaLibrary(
        root / "changed-guest",
        html_security_approvals_path=approval_path,
    )

    changed = changed_guest.import_packaged_html(
        changed_entry,
        metadata={
            "title": "Changed Foreign HTML",
            "html_security_review": foreign_claim,
        },
    )

    assert (
        changed[
            "package_checksum_sha256"
        ]
        != checksum
    )
    assert (
        html_security_review_status(
            changed
        )
        == "needs_approval"
    )
    assert not html_security_approval_is_current(
        changed,
        "audio",
    )
    assert not html_security_approval_is_current(
        changed,
        "external_resources",
    )

    # Merely restoring foreign HTML never populates local trust.
    fresh_store = HtmlSecurityApprovalStore(
        approval_path
    )
    assert (
        fresh_store.get(
            changed[
                "package_checksum_sha256"
            ]
        )
        is None
    )


# Structural integration guard: all fresh local HTML reviews consult
# approval memory, and Host/Guest/worker share the workspace path.
media_source = Path(
    "chi_rho_studio/media_library.py"
).read_text(
    encoding="utf-8"
)
main_source = Path(
    "chi_rho_studio/main_window.py"
).read_text(
    encoding="utf-8"
)

assert media_source.count(
    "security_review = self._restore_html_security_approvals("
) == 3

assert (
    "self._restore_html_security_approvals(\n"
    "                        fresh_security_review"
) in media_source

assert (
    "self._remember_html_security_approvals(\n"
    "            normalized"
) in media_source

assert (
    "html_security_approvals_path=(\n"
    "                self.workspace.paths.html_security_approvals"
) in main_source

assert (
    "target_media_library.html_security_approvals_path"
) in main_source

assert (
    "worker_html_security_approvals_path"
) in main_source

assert main_source.count(
    "self.workspace.paths.html_security_approvals"
) >= 2


print(
    "HTML security approval memory integration contract tests passed."
)
