from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_security import (
    build_html_security_review,
)
from chi_rho_studio.html_security_approvals import (
    HTML_SECURITY_APPROVALS_SCHEMA,
    HTML_SECURITY_APPROVALS_VERSION,
    HtmlSecurityApprovalStore,
)
from chi_rho_studio.workspace import (
    WorkspaceManager,
)


def detected_for_memory() -> dict:
    return {
        "external_resource_access": True,
        "external_resource_origins": [
            "https://api.example",
            "https://cdn.example",
        ],
        "external_embed_access": True,
        "external_embed_origins": [
            "https://video.example",
        ],
        "local_file_directories": [
            "~/Downloads/example/audio",
            "/srv/church/media",
        ],
        "file_chooser": False,
        "popup": False,
        "top_level_navigation": False,
    }


with TemporaryDirectory() as temporary:
    root = Path(temporary)

    manager = WorkspaceManager(
        root / "app"
    )

    assert (
        manager.paths.html_security_approvals
        == manager.paths.root
        / "html_security_approvals.json"
    )

    store_path = (
        root
        / "workspace"
        / "html_security_approvals.json"
    )

    store = HtmlSecurityApprovalStore(
        store_path
    )

    assert store.entries == {}
    assert store.load_warning == ""
    assert not store_path.exists()

    checksum = "a" * 64

    review = build_html_security_review(
        checksum,
        detected_for_memory(),
    )

    review["approvals"]["audio"] = True
    review["approvals"][
        "external_resources"
    ] = True
    review["approvals"][
        "external_embeds"
    ] = True
    review["approvals"][
        "local_file_directories"
    ] = [
        "~/Downloads/example/audio",
        "/srv/church/media",
    ]

    store.remember_review(
        review
    )

    assert store_path.is_file()

    payload = json.loads(
        store_path.read_text(
            encoding="utf-8"
        )
    )

    assert (
        payload["schema"]
        == HTML_SECURITY_APPROVALS_SCHEMA
    )
    assert (
        payload["version"]
        == HTML_SECURITY_APPROVALS_VERSION
    )
    assert list(
        payload["entries"]
    ) == [checksum]

    remembered = payload[
        "entries"
    ][checksum]

    assert remembered[
        "review_schema"
    ] == "chi-rho-studio.html-security-review"
    assert remembered[
        "review_version"
    ] == 1

    reopened = HtmlSecurityApprovalStore(
        store_path
    )

    fresh = build_html_security_review(
        checksum,
        detected_for_memory(),
    )

    restored = reopened.restore_review(
        fresh
    )

    assert restored[
        "approvals"
    ] == review[
        "approvals"
    ]

    # Newly detected network scope for the same bytes must not
    # inherit a broader grant merely because the checksum matches.
    broader_detection = detected_for_memory()
    broader_detection[
        "external_resource_origins"
    ].append(
        "https://new.example"
    )
    broader_detection[
        "local_file_directories"
    ].append(
        "~/Documents/new-scope"
    )

    broader = build_html_security_review(
        checksum,
        broader_detection,
    )

    broader_restored = (
        reopened.restore_review(
            broader
        )
    )

    assert not broader_restored[
        "approvals"
    ][
        "external_resources"
    ]

    assert broader_restored[
        "approvals"
    ][
        "external_embeds"
    ]

    assert broader_restored[
        "approvals"
    ][
        "local_file_directories"
    ] == [
        "~/Downloads/example/audio",
        "/srv/church/media",
    ]

    # Different bytes do not inherit any remembered grant.
    changed = build_html_security_review(
        "b" * 64,
        detected_for_memory(),
    )

    changed_restored = (
        reopened.restore_review(
            changed
        )
    )

    assert not changed_restored[
        "approvals"
    ][
        "audio"
    ]
    assert not changed_restored[
        "approvals"
    ][
        "external_resources"
    ]
    assert not changed_restored[
        "approvals"
    ][
        "external_embeds"
    ]
    assert (
        changed_restored[
            "approvals"
        ][
            "local_file_directories"
        ]
        == []
    )

    # Revocation overwrites the remembered grant rather than
    # allowing an older True value to reappear later.
    revoked = copy.deepcopy(
        review
    )
    revoked["approvals"]["audio"] = False
    revoked["approvals"][
        "external_resources"
    ] = False
    revoked["approvals"][
        "external_embeds"
    ] = False
    revoked["approvals"][
        "local_file_directories"
    ] = []

    reopened.remember_review(
        revoked
    )

    after_revocation = (
        HtmlSecurityApprovalStore(
            store_path
        ).restore_review(
            build_html_security_review(
                checksum,
                detected_for_memory(),
            )
        )
    )

    assert not after_revocation[
        "approvals"
    ][
        "audio"
    ]
    assert not after_revocation[
        "approvals"
    ][
        "external_resources"
    ]
    assert not after_revocation[
        "approvals"
    ][
        "external_embeds"
    ]
    assert (
        after_revocation[
            "approvals"
        ][
            "local_file_directories"
        ]
        == []
    )

    # Dynamic external access with no statically known origin may
    # be remembered for the same detection shape.
    dynamic_checksum = "c" * 64
    dynamic_detection = {
        "external_resource_access": True,
        "external_resource_origins": [],
        "external_embed_access": False,
        "external_embed_origins": [],
        "local_file_directories": [],
        "file_chooser": False,
        "popup": False,
        "top_level_navigation": False,
    }

    dynamic_review = (
        build_html_security_review(
            dynamic_checksum,
            dynamic_detection,
        )
    )
    dynamic_review[
        "approvals"
    ][
        "external_resources"
    ] = True

    reopened.remember_review(
        dynamic_review
    )

    dynamic_restored = (
        reopened.restore_review(
            build_html_security_review(
                dynamic_checksum,
                dynamic_detection,
            )
        )
    )

    assert dynamic_restored[
        "approvals"
    ][
        "external_resources"
    ]

    # If a later scanner names an origin where the remembered
    # detection could not, the old unnamed grant does not broaden.
    named_detection = copy.deepcopy(
        dynamic_detection
    )
    named_detection[
        "external_resource_origins"
    ] = [
        "https://later.example",
    ]

    named_restored = (
        reopened.restore_review(
            build_html_security_review(
                dynamic_checksum,
                named_detection,
            )
        )
    )

    assert not named_restored[
        "approvals"
    ][
        "external_resources"
    ]

    # Invalid local trust state fails closed and is preserved.
    corrupt_path = (
        root
        / "corrupt"
        / "html_security_approvals.json"
    )
    corrupt_path.parent.mkdir(
        parents=True
    )
    corrupt_path.write_text(
        "{not-json",
        encoding="utf-8",
    )

    corrupt_store = (
        HtmlSecurityApprovalStore(
            corrupt_path
        )
    )

    assert corrupt_store.entries == {}
    assert corrupt_store.load_warning
    assert not corrupt_path.exists()

    preserved = list(
        corrupt_path.parent.glob(
            "html_security_approvals.json.invalid-*"
        )
    )

    assert len(preserved) == 1


print(
    "HTML security approval memory contract tests passed."
)
