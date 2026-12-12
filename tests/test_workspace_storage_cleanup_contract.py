from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from chi_rho_studio.media_library import (
    MEDIA_LIBRARY_FORMAT,
    MEDIA_LIBRARY_VERSION,
)
from chi_rho_studio.workspace_storage import (
    HtmlAssetCleanupCandidate,
    MediaRootCleanupCandidate,
    WorkspaceStorageCleanupError,
    WorkspaceStorageCleanupPlan,
    apply_workspace_cleanup_plan,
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
                "schema_version": MEDIA_LIBRARY_VERSION,
                "items": items,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def expect_cleanup_error(callback) -> None:
    try:
        callback()
    except WorkspaceStorageCleanupError:
        return

    raise AssertionError(
        "Expected WorkspaceStorageCleanupError"
    )


def current_plan(
    workspace: Path,
) -> WorkspaceStorageCleanupPlan:
    report = audit_workspace_storage(
        workspace,
        current_pid=4242,
        queue_items=[],
        live_output_snapshot={},
        pending_output_item=None,
        runtime_state_complete=True,
    )

    assert (
        report.cleanup_plan.classification_complete
        is True
    )

    return report.cleanup_plan


def apply_plan(
    workspace: Path,
    plan: WorkspaceStorageCleanupPlan,
    *,
    queue_items: list[dict] | None = None,
    live_output_snapshot: dict | None = None,
    pending_output_item: dict | None = None,
) -> bool:
    return apply_workspace_cleanup_plan(
        workspace,
        plan,
        current_pid=4242,
        queue_items=(
            []
            if queue_items is None
            else queue_items
        ),
        live_output_snapshot=(
            {}
            if live_output_snapshot is None
            else live_output_snapshot
        ),
        pending_output_item=(
            pending_output_item
        ),
        runtime_state_complete=True,
    )


def test_exact_cleanup_plan_targets_are_deleted() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        old_media = (
            media
            / "items"
            / "old-video"
        )
        old_media.mkdir(parents=True)
        (
            old_media
            / "clip.mp4"
        ).write_bytes(
            b"old-video"
        )

        asset_owner = (
            media
            / "html-scene-assets"
            / "old-scene"
        )
        asset_owner.mkdir(parents=True)

        unused_asset = (
            asset_owner
            / "old-image.png"
        )
        unused_asset.write_bytes(
            b"old-image"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        assert len(plan.media_roots) == 1
        assert len(plan.html_assets) == 1

        assert apply_plan(
            workspace,
            plan,
        )

        assert not old_media.exists()
        assert not unused_asset.exists()

        # HTML cleanup is file-granular. The owner directory is not
        # implicitly removed.
        assert asset_owner.is_dir()


def test_stale_registered_media_plan_fails_before_mutation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        protected = (
            media
            / "items"
            / "now-registered"
        )
        protected.mkdir(parents=True)
        (
            protected
            / "clip.mp4"
        ).write_bytes(
            b"registered"
        )

        still_orphan = (
            media
            / "items"
            / "still-orphan"
        )
        still_orphan.mkdir()
        (
            still_orphan
            / "clip.mp4"
        ).write_bytes(
            b"orphan"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        write_index(
            media,
            [
                {
                    "id": "now-registered",
                    "title": "Now Registered",
                    "kind": "video",
                    "source": {
                        "type": "local_file",
                        "path": (
                            "items/now-registered/"
                            "clip.mp4"
                        ),
                    },
                },
            ],
        )

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                plan,
            )
        )

        # The whole set is validated before mutation.
        assert protected.is_dir()
        assert still_orphan.is_dir()


def test_stale_queue_dependency_fails_before_mutation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        queued = (
            media
            / "items"
            / "now-queued"
        )
        queued.mkdir(parents=True)
        (
            queued
            / "clip.mp4"
        ).write_bytes(
            b"queued"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        queue_item = {
            "type": "media",
            "media_id": "now-queued",
            "source_snapshot": {
                "type": "local_file",
                "path": (
                    "items/now-queued/"
                    "clip.mp4"
                ),
            },
        }

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                plan,
                queue_items=[
                    queue_item,
                ],
            )
        )

        assert queued.is_dir()


def test_stale_live_output_dependency_fails_before_mutation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        live = (
            media
            / "items"
            / "now-live"
        )
        live.mkdir(parents=True)
        (
            live
            / "clip.mp4"
        ).write_bytes(
            b"live"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                plan,
                live_output_snapshot={
                    "video_url": (
                        "/user-assets/items/"
                        "now-live/clip.mp4"
                    ),
                },
            )
        )

        assert live.is_dir()


def test_stale_pending_dependency_fails_before_mutation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        pending = (
            media
            / "items"
            / "now-pending"
        )
        pending.mkdir(parents=True)
        (
            pending
            / "clip.mp4"
        ).write_bytes(
            b"pending"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        pending_item = {
            "type": "media",
            "media_id": "now-pending",
            "source_snapshot": {
                "type": "local_file",
                "path": (
                    "items/now-pending/"
                    "clip.mp4"
                ),
            },
        }

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                plan,
                pending_output_item=(
                    pending_item
                ),
            )
        )

        assert pending.is_dir()


def test_stale_detached_ownership_fails_before_mutation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        detached = (
            media
            / "items"
            / "now-detached"
        )
        detached.mkdir(parents=True)
        (
            detached
            / "clip.mp4"
        ).write_bytes(
            b"detached"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        (
            workspace
            / "session.json"
        ).write_text(
            json.dumps(
                {
                    "queue": [],
                    "detached_media": {
                        "now-detached": {
                            "records": {
                                "now-detached": {
                                    "id": "now-detached",
                                    "kind": "video",
                                    "source": {
                                        "type": "local_file",
                                        "path": (
                                            "items/now-detached/"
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

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                plan,
            )
        )

        assert detached.is_dir()


def test_missing_targets_are_retry_safe() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        old_media = (
            media
            / "items"
            / "already-gone"
        )
        old_media.mkdir(parents=True)
        (
            old_media
            / "clip.mp4"
        ).write_bytes(
            b"gone"
        )

        asset = (
            media
            / "html-scene-assets"
            / "scene"
            / "old.png"
        )
        asset.parent.mkdir(parents=True)
        asset.write_bytes(
            b"gone-asset"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        shutil.rmtree(
            old_media
        )
        asset.unlink()

        assert apply_plan(
            workspace,
            plan,
        )


def test_malformed_plan_validates_before_mutation() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        valid = (
            media
            / "items"
            / "valid-orphan"
        )
        valid.mkdir(parents=True)
        (
            valid
            / "clip.mp4"
        ).write_bytes(
            b"valid"
        )

        write_index(
            media,
            [],
        )

        forged = WorkspaceStorageCleanupPlan(
            classification_complete=True,
            media_roots=(
                MediaRootCleanupCandidate(
                    path="media/items/valid-orphan",
                    bytes=len(b"valid"),
                ),
                MediaRootCleanupCandidate(
                    path="../outside",
                    bytes=0,
                ),
            ),
            html_assets=(),
            total_candidate_bytes=len(b"valid"),
        )

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                forged,
            )
        )

        assert valid.is_dir()


def test_changed_candidate_bytes_reject_stale_plan() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        old_media = (
            media
            / "items"
            / "changed"
        )
        old_media.mkdir(parents=True)

        clip = (
            old_media
            / "clip.mp4"
        )
        clip.write_bytes(
            b"before"
        )

        write_index(
            media,
            [],
        )

        plan = current_plan(
            workspace
        )

        clip.write_bytes(
            b"after-change"
        )

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                plan,
            )
        )

        assert old_media.is_dir()


def test_html_asset_candidate_type_is_not_interchangeable() -> None:
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "workspace"
        media = workspace / "media"

        asset = (
            media
            / "html-scene-assets"
            / "scene"
            / "old.png"
        )
        asset.parent.mkdir(parents=True)
        asset.write_bytes(
            b"asset"
        )

        write_index(
            media,
            [],
        )

        forged = WorkspaceStorageCleanupPlan(
            classification_complete=True,
            media_roots=(),
            html_assets=(
                HtmlAssetCleanupCandidate(
                    path="media/items/not-an-asset",
                    bytes=len(b"asset"),
                ),
            ),
            total_candidate_bytes=len(b"asset"),
        )

        expect_cleanup_error(
            lambda: apply_plan(
                workspace,
                forged,
            )
        )

        assert asset.is_file()


if __name__ == "__main__":
    test_exact_cleanup_plan_targets_are_deleted()
    test_stale_registered_media_plan_fails_before_mutation()
    test_stale_queue_dependency_fails_before_mutation()
    test_stale_live_output_dependency_fails_before_mutation()
    test_stale_pending_dependency_fails_before_mutation()
    test_stale_detached_ownership_fails_before_mutation()
    test_missing_targets_are_retry_safe()
    test_malformed_plan_validates_before_mutation()
    test_changed_candidate_bytes_reject_stale_plan()
    test_html_asset_candidate_type_is_not_interchangeable()

    print(
        "Workspace storage cleanup contract tests passed."
    )
