from __future__ import annotations

import json
import tempfile
from pathlib import Path

from chi_rho_studio.media_library import (
    MEDIA_LIBRARY_FORMAT,
    MEDIA_LIBRARY_VERSION,
)
from chi_rho_studio.workspace_storage import (
    audit_workspace_storage,
)


def write_index(
    media_root: Path,
    items: list[dict],
) -> None:
    media_root.mkdir(
        parents=True,
        exist_ok=True,
    )

    (
        media_root
        / "media_library.json"
    ).write_text(
        json.dumps(
            {
                "format": MEDIA_LIBRARY_FORMAT,
                "schema_version": (
                    MEDIA_LIBRARY_VERSION
                ),
                "items": items,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def test_workspace_storage_audit() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        media = workspace / "media"
        items = media / "items"

        registered_video = (
            items
            / "welcome-video"
        )
        registered_video.mkdir(
            parents=True
        )
        (
            registered_video
            / "welcome.mp4"
        ).write_bytes(
            b"video"
        )

        registered_html = (
            items
            / "announcements"
        )
        registered_html.mkdir()
        (
            registered_html
            / "index.html"
        ).write_text(
            "<!doctype html>",
            encoding="utf-8",
        )

        orphan_media = (
            items
            / "removed-old-media"
        )
        orphan_media.mkdir()
        (
            orphan_media
            / "old.mp4"
        ).write_bytes(
            b"orphan-media"
        )

        assets = (
            media
            / "html-scene-assets"
            / "announcements"
        )
        assets.mkdir(
            parents=True
        )

        current_asset = (
            assets
            / "current.wav"
        )
        current_asset.write_bytes(
            b"current-audio"
        )

        unused_asset = (
            assets
            / "previous.wav"
        )
        unused_asset.write_bytes(
            b"unused-audio"
        )

        current_pid = 4242

        current_cef = (
            workspace
            / ".cef_runtime"
            / f"process-{current_pid}"
            / "preview-scene"
        )
        current_cef.mkdir(
            parents=True
        )
        (
            current_cef
            / "cache.bin"
        ).write_bytes(
            b"current-cef"
        )

        other_cef = (
            workspace
            / ".cef_runtime"
            / "process-999999"
            / "custom-html"
        )
        other_cef.mkdir(
            parents=True
        )
        (
            other_cef
            / "cache.bin"
        ).write_bytes(
            b"other-cef"
        )

        write_index(
            media,
            [
                {
                    "id": "welcome-video",
                    "title": "Welcome Video",
                    "kind": "video",
                    "source": {
                        "type": "local_file",
                        "path": (
                            "items/welcome-video/"
                            "welcome.mp4"
                        ),
                    },
                },
                {
                    "id": "announcements",
                    "title": "Announcements",
                    "kind": "html",
                    "source": {
                        "type": "local_html",
                        "root": (
                            "items/announcements"
                        ),
                        "entry_point": (
                            "index.html"
                        ),
                    },
                    "crs_scene_values": {
                        "slides": [
                            {
                                "music": (
                                    "/user-assets/"
                                    "html-scene-assets/"
                                    "announcements/"
                                    "current.wav"
                                ),
                            }
                        ],
                    },
                },
            ],
        )

        before = sorted(
            str(
                path.relative_to(
                    workspace
                )
            )
            for path
            in workspace.rglob("*")
        )

        report = (
            audit_workspace_storage(
                workspace,
                current_pid=current_pid,
            )
        )

        after = sorted(
            str(
                path.relative_to(
                    workspace
                )
            )
            for path
            in workspace.rglob("*")
        )

        # Audit is read-only.
        assert before == after

        assert report.index_status == "ok"

        assert (
            report.registered_media.count
            == 2
        )
        assert (
            report.registered_media.bytes
            == len(b"video")
            + len(
                "<!doctype html>".encode(
                    "utf-8"
                )
            )
        )

        assert (
            report.unregistered_media.count
            == 1
        )
        assert (
            report.unregistered_media.bytes
            == len(b"orphan-media")
        )
        assert (
            report.unregistered_media.paths
            == (
                "media/items/"
                "removed-old-media",
            )
        )

        assert (
            report.queue_referenced_media.count
            == 0
        )
        assert (
            report.orphan_media.count
            == 1
        )
        assert (
            report.orphan_media.paths
            == report.unregistered_media.paths
        )

        assert (
            report.referenced_html_assets.count
            == 1
        )
        assert (
            report.referenced_html_assets.bytes
            == len(b"current-audio")
        )
        assert (
            report.referenced_html_assets.paths
            == (
                "media/html-scene-assets/"
                "announcements/current.wav",
            )
        )

        assert (
            report.unused_html_assets.count
            == 1
        )
        assert (
            report.unused_html_assets.bytes
            == len(b"unused-audio")
        )
        assert (
            report.unused_html_assets.paths
            == (
                "media/html-scene-assets/"
                "announcements/previous.wav",
            )
        )

        assert (
            report.cef_current_process_bytes
            == len(b"current-cef")
        )
        assert (
            report.cef_other_process_bytes
            == len(b"other-cef")
        )

        assert (
            report.candidate_unused_bytes
            == len(b"orphan-media")
            + len(b"unused-audio")
        )

        assert report.cleanup_plan.classification_complete is True

        assert len(report.cleanup_plan.media_roots) == 1
        assert (
            report.cleanup_plan.media_roots[0].path
            == "media/items/removed-old-media"
        )
        assert (
            report.cleanup_plan.media_roots[0].bytes
            == len(b"orphan-media")
        )

        assert len(report.cleanup_plan.html_assets) == 1
        assert (
            report.cleanup_plan.html_assets[0].path
            == (
                "media/html-scene-assets/"
                "announcements/previous.wav"
            )
        )
        assert (
            report.cleanup_plan.html_assets[0].bytes
            == len(b"unused-audio")
        )

        assert (
            report.cleanup_plan.total_candidate_bytes
            == report.candidate_unused_bytes
        )

        assert report.warnings == ()


def test_missing_index_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = (
            Path(directory)
            / "workspace"
        )

        orphan = (
            workspace
            / "media"
            / "items"
            / "unknown-media"
        )
        orphan.mkdir(
            parents=True
        )
        (
            orphan
            / "unknown.mp4"
        ).write_bytes(
            b"unknown"
        )

        report = (
            audit_workspace_storage(
                workspace,
                current_pid=4242,
            )
        )

        assert (
            report.index_status
            == "missing"
        )
        assert (
            report.registered_media.count
            == 0
        )
        assert (
            report.unregistered_media.count
            == 0
        )
        assert (
            report.unused_html_assets.count
            == 0
        )
        assert (
            report.candidate_unused_bytes
            == 0
        )
        assert report.warnings


def test_invalid_managed_path_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        media = workspace / "media"

        suspicious = (
            media
            / "items"
            / "keep-this"
        )
        suspicious.mkdir(
            parents=True
        )
        (
            suspicious
            / "keep.bin"
        ).write_bytes(
            b"keep"
        )

        write_index(
            media,
            [
                {
                    "id": "broken",
                    "title": "Broken",
                    "kind": "video",
                    "source": {
                        "type": "local_file",
                        "path": "../outside.mp4",
                    },
                }
            ],
        )

        report = (
            audit_workspace_storage(
                workspace,
                current_pid=4242,
            )
        )

        assert report.index_status == "ok"
        assert (
            report.unregistered_media.count
            == 0
        )
        assert (
            report.unused_html_assets.count
            == 0
        )
        assert (
            report.candidate_unused_bytes
            == 0
        )
        assert report.warnings


def test_queue_reference_protects_detached_media() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        media = workspace / "media"
        items = media / "items"

        queued = (
            items
            / "removed-but-queued"
        )
        queued.mkdir(
            parents=True
        )
        (
            queued
            / "clip.mp4"
        ).write_bytes(
            b"queued-media"
        )

        write_index(
            media,
            [],
        )

        (
            workspace
            / "session.json"
        ).write_text(
            json.dumps(
                {
                    "queue": [
                        {
                            "type": "media",
                            "media_id": (
                                "removed-but-queued"
                            ),
                            "media_kind": "video",
                            "source_snapshot": {
                                "type": "local_file",
                                "path": (
                                    "items/"
                                    "removed-but-queued/"
                                    "clip.mp4"
                                ),
                            },
                            "media_url": (
                                "/user-assets/items/"
                                "removed-but-queued/"
                                "clip.mp4"
                            ),
                        }
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        report = (
            audit_workspace_storage(
                workspace,
                current_pid=4242,
            )
        )

        assert (
            report.unregistered_media.count
            == 1
        )
        assert (
            report.queue_referenced_media.count
            == 1
        )
        assert (
            report.queue_referenced_media.paths
            == (
                "media/items/"
                "removed-but-queued",
            )
        )
        assert (
            report.orphan_media.count
            == 0
        )
        assert (
            report.candidate_unused_bytes
            == 0
        )
        assert report.warnings == ()


def test_live_queue_overrides_persisted_queue() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = (
            Path(directory)
            / "workspace"
        )
        media = workspace / "media"

        detached = (
            media
            / "items"
            / "live-only"
        )
        detached.mkdir(
            parents=True
        )
        (
            detached
            / "live.mp4"
        ).write_bytes(
            b"live"
        )

        write_index(
            media,
            [],
        )

        report = (
            audit_workspace_storage(
                workspace,
                current_pid=4242,
                queue_items=[
                    {
                        "type": "media",
                        "media_id": "live-only",
                        "source_snapshot": {
                            "type": "local_file",
                            "path": (
                                "items/live-only/"
                                "live.mp4"
                            ),
                        },
                    }
                ],
            )
        )

        assert (
            report.queue_referenced_media.count
            == 1
        )
        assert (
            report.orphan_media.count
            == 0
        )
        assert (
            report.candidate_unused_bytes
            == 0
        )


def test_invalid_session_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = (
            Path(directory)
            / "workspace"
        )
        media = workspace / "media"

        detached = (
            media
            / "items"
            / "do-not-classify"
        )
        detached.mkdir(
            parents=True
        )
        (
            detached
            / "keep.bin"
        ).write_bytes(
            b"keep"
        )

        write_index(
            media,
            [],
        )

        (
            workspace
            / "session.json"
        ).write_text(
            "{broken",
            encoding="utf-8",
        )

        report = (
            audit_workspace_storage(
                workspace,
                current_pid=4242,
            )
        )

        assert (
            report.unregistered_media.count
            == 1
        )
        assert (
            report.orphan_media.count
            == 0
        )
        assert (
            report.candidate_unused_bytes
            == 0
        )
        assert report.warnings



def detached_video_record(
    media_id: str,
    filename: str = "clip.mp4",
) -> dict:
    return {
        "id": media_id,
        "kind": "video",
        "source": {
            "type": "local_file",
            "path": (
                f"items/{media_id}/{filename}"
            ),
        },
    }


def detached_html_record(
    media_id: str,
) -> dict:
    return {
        "id": media_id,
        "kind": "html",
        "source": {
            "type": "local_html",
            "root": f"items/{media_id}",
            "entry_point": "index.html",
        },
    }


def test_detached_journal_protects_unregistered_media() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"
        retained = (
            media
            / "items"
            / "retained-video"
        )
        retained.mkdir(parents=True)
        (
            retained
            / "clip.mp4"
        ).write_bytes(
            b"retained"
        )

        write_index(
            media,
            [],
        )

        (
            workspace
            / "session.json"
        ).write_text(
            json.dumps(
                {
                    "queue": [],
                    "detached_media": {
                        "retained-video": {
                            "records": {
                                "retained-video": (
                                    detached_video_record(
                                        "retained-video"
                                    )
                                ),
                            },
                        },
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
        )

        assert report.unregistered_media.count == 1
        assert report.queue_referenced_media.count == 0
        assert report.detached_media.count == 1
        assert report.detached_media.paths == (
            "media/items/retained-video",
        )
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0
        assert report.warnings == ()


def test_detached_crs_source_and_bake_are_protected_together() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        source_id = "scene-source"
        baked_id = "scene-bake"

        for media_id in (
            source_id,
            baked_id,
        ):
            root = (
                media
                / "items"
                / media_id
            )
            root.mkdir(parents=True)
            (
                root
                / "index.html"
            ).write_text(
                "<!doctype html>",
                encoding="utf-8",
            )

        write_index(
            media,
            [],
        )

        source_record = detached_html_record(
            source_id
        )
        source_record["crs_scene_manifest"] = {}
        source_record[
            "crs_scene_baked_media_id"
        ] = baked_id

        baked_record = detached_html_record(
            baked_id
        )
        baked_record["crs_scene_bake"] = {}

        (
            workspace
            / "session.json"
        ).write_text(
            json.dumps(
                {
                    "queue": [],
                    "detached_media": {
                        source_id: {
                            "records": {
                                source_id: source_record,
                                baked_id: baked_record,
                            },
                        },
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
        )

        assert report.unregistered_media.count == 2
        assert report.detached_media.count == 2
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0
        assert report.warnings == ()



def test_incomplete_detached_crs_ownership_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        source_id = "incomplete-scene"
        baked_id = "missing-scene-bake"

        source_root = (
            media
            / "items"
            / source_id
        )
        source_root.mkdir(parents=True)
        (
            source_root
            / "index.html"
        ).write_text(
            "<!doctype html>",
            encoding="utf-8",
        )

        write_index(
            media,
            [],
        )

        source_record = detached_html_record(
            source_id
        )
        source_record["crs_scene_manifest"] = {}
        source_record[
            "crs_scene_baked_media_id"
        ] = baked_id

        (
            workspace
            / "session.json"
        ).write_text(
            json.dumps(
                {
                    "queue": [],
                    "detached_media": {
                        source_id: {
                            "records": {
                                source_id: source_record,
                            },
                        },
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
        )

        assert report.unregistered_media.count == 1
        assert report.detached_media.count == 0
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0
        assert report.warnings



def test_invalid_detached_journal_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        unknown = (
            media
            / "items"
            / "do-not-delete"
        )
        unknown.mkdir(parents=True)
        (
            unknown
            / "keep.bin"
        ).write_bytes(
            b"keep"
        )

        write_index(
            media,
            [],
        )

        (
            workspace
            / "session.json"
        ).write_text(
            json.dumps(
                {
                    "queue": [],
                    "detached_media": {
                        "broken": {
                            "records": {
                                "wrong-id": {
                                    "id": "different-id",
                                    "kind": "video",
                                    "source": {
                                        "type": "local_file",
                                        "path": (
                                            "items/wrong-id/"
                                            "clip.mp4"
                                        ),
                                    },
                                },
                            },
                        },
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
        )

        assert report.unregistered_media.count == 1
        assert report.detached_media.count == 0
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0
        assert report.warnings


def test_live_output_reference_protects_unregistered_media() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        live_root = (
            media
            / "items"
            / "historical-live"
        )
        live_root.mkdir(parents=True)
        (
            live_root
            / "clip.mp4"
        ).write_bytes(
            b"live"
        )

        write_index(
            media,
            [],
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
            queue_items=[],
            live_output_snapshot={
                "video_url": (
                    "/user-assets/items/"
                    "historical-live/clip.mp4"
                ),
            },
            pending_output_item=None,
            runtime_state_complete=True,
        )

        assert report.unregistered_media.count == 1
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0
        assert report.warnings == ()


def test_pending_output_reference_protects_unregistered_media() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        pending_root = (
            media
            / "items"
            / "historical-pending"
        )
        pending_root.mkdir(parents=True)
        (
            pending_root
            / "clip.mp4"
        ).write_bytes(
            b"pending"
        )

        write_index(
            media,
            [],
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
            queue_items=[],
            live_output_snapshot={},
            pending_output_item={
                "type": "media",
                "media_id": "historical-pending",
                "source_snapshot": {
                    "type": "local_file",
                    "path": (
                        "items/historical-pending/"
                        "clip.mp4"
                    ),
                },
            },
            runtime_state_complete=True,
        )

        assert report.unregistered_media.count == 1
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0
        assert report.warnings == ()


def test_unavailable_runtime_state_fails_closed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        unknown_root = (
            media
            / "items"
            / "runtime-unknown"
        )
        unknown_root.mkdir(parents=True)
        (
            unknown_root
            / "keep.bin"
        ).write_bytes(
            b"keep"
        )

        write_index(
            media,
            [],
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
            queue_items=[],
            runtime_state_complete=False,
        )

        assert report.unregistered_media.count == 1
        assert report.orphan_media.count == 0
        assert report.candidate_unused_bytes == 0

        assert (
            report.cleanup_plan.classification_complete
            is False
        )
        assert report.cleanup_plan.media_roots == ()
        assert report.cleanup_plan.html_assets == ()
        assert (
            report.cleanup_plan.total_candidate_bytes
            == 0
        )

        assert report.warnings


def test_cleanup_plan_rejects_non_directory_media_root() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"
        items = media / "items"

        items.mkdir(parents=True)

        (
            items
            / "unexpected-file"
        ).write_bytes(
            b"not-a-media-root"
        )

        write_index(
            media,
            [],
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
            queue_items=[],
            live_output_snapshot={},
            pending_output_item=None,
            runtime_state_complete=True,
        )

        assert report.unregistered_media.count == 1
        assert report.orphan_media.count == 1

        assert (
            report.cleanup_plan.classification_complete
            is False
        )
        assert report.cleanup_plan.media_roots == ()
        assert report.cleanup_plan.html_assets == ()
        assert (
            report.cleanup_plan.total_candidate_bytes
            == 0
        )

        # The established audit still reports the unregistered
        # storage size. The stricter cleanup plan refuses it.
        assert (
            report.candidate_unused_bytes
            == len(b"not-a-media-root")
        )
        assert report.warnings


def test_cleanup_plan_fails_closed_on_ambiguous_html_assets() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        orphan = (
            media
            / "items"
            / "old-video"
        )
        orphan.mkdir(parents=True)
        (
            orphan
            / "clip.mp4"
        ).write_bytes(
            b"old-video"
        )

        assets = (
            media
            / "html-scene-assets"
            / "scene"
        )
        assets.mkdir(parents=True)

        outside = (
            workspace
            / "outside.bin"
        )
        outside.write_bytes(
            b"outside"
        )

        (
            assets
            / "unexpected-link"
        ).symlink_to(
            outside
        )

        write_index(
            media,
            [],
        )

        report = audit_workspace_storage(
            workspace,
            current_pid=4242,
            queue_items=[],
            live_output_snapshot={},
            pending_output_item=None,
            runtime_state_complete=True,
        )

        assert report.orphan_media.count == 1

        assert (
            report.cleanup_plan.classification_complete
            is False
        )
        assert report.cleanup_plan.media_roots == ()
        assert report.cleanup_plan.html_assets == ()
        assert (
            report.cleanup_plan.total_candidate_bytes
            == 0
        )

        # Existing audit accounting remains unchanged.
        assert (
            report.candidate_unused_bytes
            == len(b"old-video")
        )
        assert report.warnings


if __name__ == "__main__":
    test_workspace_storage_audit()
    test_missing_index_fails_closed()
    test_invalid_managed_path_fails_closed()
    test_queue_reference_protects_detached_media()
    test_live_queue_overrides_persisted_queue()
    test_invalid_session_fails_closed()
    test_detached_journal_protects_unregistered_media()
    test_detached_crs_source_and_bake_are_protected_together()
    test_incomplete_detached_crs_ownership_fails_closed()
    test_invalid_detached_journal_fails_closed()
    test_live_output_reference_protects_unregistered_media()
    test_pending_output_reference_protects_unregistered_media()
    test_unavailable_runtime_state_fails_closed()
    test_cleanup_plan_rejects_non_directory_media_root()
    test_cleanup_plan_fails_closed_on_ambiguous_html_assets()

    print(
        "Workspace storage audit "
        "contract tests passed."
    )
