from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path

from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

MAIN_WINDOW_SOURCE = (
    PROJECT_ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def method_body(
    source: str,
    name: str,
) -> str:
    marker = f"    def {name}("
    start = source.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(source)

    return source[start:end]


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    served_root = root / "served"

    # --------------------------------------------------------
    # Permanent Host HTML.
    # --------------------------------------------------------
    host_library = MediaLibrary(
        root / "host-media"
    )

    host_tree = root / "host-html"
    host_tree.mkdir()

    host_entry = host_tree / "index.html"
    host_entry.write_text(
        """<!doctype html>
<html>
<body>PERMANENT HOST HTML</body>
</html>
""",
        encoding="utf-8",
    )

    host_record = host_library.import_html(
        host_entry,
        "Host Collision",
    )

    host_id = host_record["id"]
    host_path = host_library.source_path(
        host_record
    )
    host_bytes_before = host_path.read_bytes()

    # --------------------------------------------------------
    # Temporary Guest baked HTML with the SAME Media ID but
    # different content and portable Bake provenance.
    # --------------------------------------------------------
    foreign_tree = root / "foreign-baked"
    foreign_tree.mkdir()

    foreign_entry = foreign_tree / "index.html"
    foreign_entry.write_text(
        """<!doctype html>
<html>
<body>FOREIGN GUEST BAKED HTML</body>
</html>
""",
        encoding="utf-8",
    )

    bake_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256="22" * 32,
        entry_point="index.html",
        controls={
            "headline": "Guest Give",
        },
        resolved_uses={
            "church.name": "Foreign Church",
            "theme.accent": "#654321",
        },
    )

    guest_root = (
        served_root
        / ".guest-session"
        / "session-a"
    )

    guest_library = MediaLibrary(
        guest_root,
        url_prefix=".guest-session/session-a",
    )

    guest_record = (
        guest_library.import_packaged_html(
            foreign_entry,
            metadata={
                "crs_scene_bake": bake_snapshot,
            },
            preferred_id=host_id,
            title="Guest Collision",
        )
    )

    # Host and Guest may legitimately carry the same Media ID because
    # ownership is determined by library/source, not the ID alone.
    assert guest_record["id"] == host_id
    assert host_library.get(host_id) is not None
    assert guest_library.get(host_id) is not None

    assert (
        host_library.source_path(
            host_record
        ).read_bytes()
        != guest_library.source_path(
            guest_record
        ).read_bytes()
    )

    assert (
        guest_library.source_path(
            guest_record
        ).read_text(encoding="utf-8")
        .find("FOREIGN GUEST BAKED HTML")
        >= 0
    )

    guest_url = guest_library.source_url(
        guest_record
    )

    assert guest_url.startswith(
        "/user-assets/.guest-session/session-a/"
    )

    queue_item = {
        "type": "media",
        "reference": "Guest Collision",
        "media_id": host_id,
        "media_kind": "html",
        "media_url": guest_url,
        "html_url": guest_url,
        "source_snapshot": guest_record["source"],
        "_guest_media": True,
    }

    # --------------------------------------------------------
    # Guest Save As must package the Guest baked HTML tree, not the
    # permanent Host HTML that happens to have the same Media ID.
    # --------------------------------------------------------
    target = root / "guest-baked-save-as.chirho"

    saved = save_service_plan(
        target,
        name="Guest Baked Save As",
        queue=[queue_item],
        app_version="test",
        media_library=host_library,
        guest_media_library=guest_library,
    )

    assert saved["asset_count"] == 1

    with zipfile.ZipFile(
        target,
        "r",
    ) as archive:
        queue_payload = json.loads(
            archive.read(
                "queue.json"
            ).decode("utf-8")
        )

        saved_item = queue_payload[
            "queue"
        ][0]

        # Runtime ownership markers do not become portable plan state.
        assert "_guest_media" not in saved_item

        manifest = json.loads(
            archive.read(
                "manifest.json"
            ).decode("utf-8")
        )

        assert len(manifest["assets"]) == 1

        asset = manifest["assets"][0]

        assert asset["media_id"] == host_id
        assert asset["kind"] == "html"

        packaged_record = asset["record"]

        assert (
            packaged_record["crs_scene_bake"]
            == bake_snapshot
        )

        archive_root = str(
            asset["archive_root"]
        ).rstrip("/")

        entry_member = (
            f"{archive_root}/"
            f"{asset['entry_point']}"
        )

        packaged_html = archive.read(
            entry_member
        ).decode("utf-8")

        # Central collision assertion: the Guest bytes win because the queue
        # occurrence is Guest-owned. Same-ID Host bytes are never substituted.
        assert (
            "FOREIGN GUEST BAKED HTML"
            in packaged_html
        )
        assert (
            "PERMANENT HOST HTML"
            not in packaged_html
        )

    # Saving the Guest plan must not mutate Host Media or bytes.
    assert (
        host_library.source_path(
            host_record
        ).read_bytes()
        == host_bytes_before
    )

    assert (
        host_library.source_path(
            host_record
        ).read_text(encoding="utf-8")
        .find("PERMANENT HOST HTML")
        >= 0
    )

    # --------------------------------------------------------
    # Loading the package into another isolated Guest library keeps the
    # foreign bytes under a Guest URL and still leaves Host untouched.
    # --------------------------------------------------------
    second_guest_root = (
        served_root
        / ".guest-session"
        / "session-b"
    )

    second_guest_library = MediaLibrary(
        second_guest_root,
        url_prefix=".guest-session/session-b",
    )

    loaded = load_service_plan(
        target,
        media_library=second_guest_library,
    )

    loaded_item = loaded["queue"][0]

    restored = second_guest_library.get(
        loaded_item["media_id"]
    )
    assert restored is not None
    assert restored["id"] == host_id
    assert restored["kind"] == "html"

    assert (
        restored["crs_scene_bake"]
        == bake_snapshot
    )

    restored_html = (
        second_guest_library.source_path(
            restored
        ).read_text(encoding="utf-8")
    )

    assert (
        "FOREIGN GUEST BAKED HTML"
        in restored_html
    )
    assert (
        "PERMANENT HOST HTML"
        not in restored_html
    )

    restored_url = (
        second_guest_library.source_url(
            restored
        )
    )

    assert restored_url.startswith(
        "/user-assets/.guest-session/session-b/"
    )
    assert (
        loaded_item["html_url"]
        == restored_url
    )
    assert (
        loaded_item["media_url"]
        == restored_url
    )

    assert (
        host_library.source_path(
            host_record
        ).read_bytes()
        == host_bytes_before
    )


# ------------------------------------------------------------
# Runtime lookup must honor Guest ownership before Media ID lookup.
# ------------------------------------------------------------
resolver = method_body(
    MAIN_WINDOW_SOURCE,
    "_resolve_queue_media",
)

guest_marker = resolver.find(
    'resolved.get("_guest_media", False)'
)
guest_library = resolver.find(
    "self.guest_media_library"
)
host_library = resolver.find(
    "self.media_library"
)
missing_guest_guard = resolver.find(
    "if guest_item and media_library is None:"
)
record_lookup = resolver.find(
    "record = media_library.get(media_id)"
)

assert guest_marker >= 0
assert guest_library > guest_marker
assert host_library > guest_marker
assert missing_guest_guard > guest_marker
assert record_lookup > missing_guest_guard

# No Guest occurrence may silently fall through to the permanent Host library
# merely because both libraries happen to contain the same Media ID.
guard_block = resolver[
    missing_guest_guard:record_lookup
]

assert "return resolved" in guard_block

print(
    "CRS HTML Guest baked-scene collision contract tests passed."
)
