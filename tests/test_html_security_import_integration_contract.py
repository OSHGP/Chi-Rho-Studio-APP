from __future__ import annotations

import copy
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_security import (
    html_security_approval_is_current,
    html_security_review_status,
)
from chi_rho_studio.media_library import MediaLibrary


with TemporaryDirectory() as temporary:
    root = Path(temporary)

    source_root = root / "source"
    source_root.mkdir()

    entry = source_root / "index.html"
    entry.write_text(
        """
<!doctype html>
<script>fetch(resourceUrl);</script>
""",
        encoding="utf-8",
    )

    package = root / "Security.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.write(entry, "index.html")

    library = MediaLibrary(root / "library")

    media = library.import_html_package(
        package,
        "Security Import",
    )

    review = media.get("html_security_review")

    assert isinstance(review, dict)
    assert (
        review["content_checksum_sha256"]
        == media["package_checksum_sha256"]
    )
    assert review["detected"]["external_resource_access"] is True
    # A dynamic URL has no statically identifiable remote origin.
    assert review["detected"]["external_resource_origins"] == []
    assert review["approvals"] == {
        "audio": False,
        "external_resources": False,
        "external_embeds": False,
        "local_file_directories": [],
    }
    assert html_security_review_status(media) == "needs_approval"

    # Grant local approval for these exact bytes.
    approved_review = copy.deepcopy(review)
    approved_review["approvals"]["audio"] = True
    approved_review["approvals"]["external_resources"] = True

    approved = library.update_html_security_review(
        media["id"],
        approved_review,
    )

    assert html_security_review_status(approved) == "ready"
    assert html_security_approval_is_current(
        approved,
        "audio",
    )
    assert html_security_approval_is_current(
        approved,
        "external_resources",
    )

    # Relinking the exact same bytes preserves local approval.
    same = library.relink_html(
        media["id"],
        package,
    )

    assert html_security_review_status(same) == "ready"
    assert html_security_approval_is_current(
        same,
        "audio",
    )
    assert html_security_approval_is_current(
        same,
        "external_resources",
    )

    old_checksum = same["package_checksum_sha256"]

    # Changed HTML gets a new local preflight review and no old approvals.
    entry.write_text(
        """
<!doctype html>
<iframe src="https://www.youtube.com/embed/example"></iframe>
""",
        encoding="utf-8",
    )

    with zipfile.ZipFile(package, "w") as archive:
        archive.write(entry, "index.html")

    changed = library.relink_html(
        media["id"],
        package,
    )

    assert changed["package_checksum_sha256"] != old_checksum

    changed_review = changed.get("html_security_review")
    assert isinstance(changed_review, dict)

    assert (
        changed_review["content_checksum_sha256"]
        == changed["package_checksum_sha256"]
    )
    assert changed_review["detected"]["external_embed_access"] is True
    assert changed_review["detected"]["external_embed_origins"] == [
        "https://www.youtube.com",
    ]
    assert changed_review["approvals"] == {
        "audio": False,
        "external_resources": False,
        "external_embeds": False,
        "local_file_directories": [],
    }

    assert html_security_review_status(changed) == "needs_approval"
    assert not html_security_approval_is_current(
        changed,
        "audio",
    )
    assert not html_security_approval_is_current(
        changed,
        "external_embeds",
    )


print("HTML security import integration contract tests passed.")
