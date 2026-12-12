from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibraryError


ROOT = Path(__file__).resolve().parents[1]


class FakeMediaLibrary:
    def source_url(self, record: dict) -> str:
        source = record["source"]
        if record["kind"] == "html":
            relative = (
                f"{source['root']}/"
                f"{source['entry_point']}"
            )
        else:
            relative = source["path"]
        return f"/user-assets/{relative}"


class FakeState:
    def __init__(self, snapshot: dict):
        self._snapshot = dict(snapshot)

    def snapshot(self) -> dict:
        return dict(self._snapshot)


def record(
    media_id: str,
    *,
    kind: str = "video",
    filename: str = "clip.mp4",
) -> dict:
    if kind == "html":
        source = {
            "type": "local_html",
            "root": f"items/{media_id}",
            "entry_point": filename,
        }
    else:
        source = {
            "type": "local_file",
            "path": f"items/{media_id}/{filename}",
        }

    return {
        "id": media_id,
        "title": media_id,
        "kind": kind,
        "source": source,
    }


def dependency_window(
    records: dict[str, dict],
    *,
    queue: list[dict] | None = None,
    snapshot: dict | None = None,
    pending_item: dict | None = None,
):
    def validate(
        logical_id: str,
        supplied: dict[str, dict],
    ) -> dict[str, dict]:
        if logical_id not in supplied:
            raise MediaLibraryError(
                "logical record missing"
            )
        return dict(supplied)

    return SimpleNamespace(
        media_library=FakeMediaLibrary(),
        queue=[] if queue is None else queue,
        state=FakeState(
            {} if snapshot is None else snapshot
        ),
        _pending_internal_output_item=pending_item,
        _validated_detached_media_records=validate,
    )


def reasons(
    window,
    logical_id: str,
    records: dict[str, dict],
) -> set[str]:
    return MainWindow._detached_media_dependency_reasons(
        window,
        logical_id,
        records,
    )


def test_queue_media_id_protects_detached_media() -> None:
    media_id = "detached-video"
    records = {
        media_id: record(media_id),
    }
    window = dependency_window(
        records,
        queue=[
            {
                "type": "media",
                "media_id": media_id,
            }
        ],
    )

    assert reasons(
        window,
        media_id,
        records,
    ) == {"queue"}


def test_queue_source_snapshot_protects_detached_media() -> None:
    media_id = "detached-image"
    detached = record(
        media_id,
        kind="image",
        filename="still.png",
    )
    records = {
        media_id: detached,
    }
    window = dependency_window(
        records,
        queue=[
            {
                "type": "media",
                "media_id": "",
                "source_snapshot": dict(
                    detached["source"]
                ),
            }
        ],
    )

    assert reasons(
        window,
        media_id,
        records,
    ) == {"queue"}


def test_guest_queue_item_does_not_protect_host_detached_media() -> None:
    media_id = "host-media"
    records = {
        media_id: record(media_id),
    }
    window = dependency_window(
        records,
        queue=[
            {
                "type": "media",
                "media_id": media_id,
                "_guest_media": True,
            }
        ],
    )

    assert reasons(
        window,
        media_id,
        records,
    ) == set()


def test_live_url_protects_even_while_idle() -> None:
    media_id = "detached-html"
    detached = record(
        media_id,
        kind="html",
        filename="index.html",
    )
    records = {
        media_id: detached,
    }
    live_url = (
        f"/user-assets/"
        f"{detached['source']['root']}/"
        f"{detached['source']['entry_point']}"
    )
    window = dependency_window(
        records,
        snapshot={
            "idle": True,
            "transparent_blank": False,
            "media_kind": "html",
            "media_url": live_url,
            "html_url": live_url,
        },
    )

    assert reasons(
        window,
        media_id,
        records,
    ) == {"live"}


def test_pending_item_protects_detached_media() -> None:
    media_id = "pending-video"
    records = {
        media_id: record(media_id),
    }
    window = dependency_window(
        records,
        pending_item={
            "type": "media",
            "media_id": media_id,
        },
    )

    assert reasons(
        window,
        media_id,
        records,
    ) == {"pending"}


def test_any_crs_pair_member_protects_complete_ownership() -> None:
    source_id = "scene-source"
    baked_id = "scene-bake"

    source = record(
        source_id,
        kind="html",
        filename="authoring.html",
    )
    source["crs_scene_manifest"] = {
        "schema": "chi-rho-studio.scene",
    }
    source["crs_scene_baked_media_id"] = baked_id

    baked = record(
        baked_id,
        kind="html",
        filename="index.html",
    )
    baked["crs_scene_bake"] = {
        "schema": "chi-rho-studio.scene-bake",
    }

    records = {
        source_id: source,
        baked_id: baked,
    }

    window = dependency_window(
        records,
        queue=[
            {
                "type": "media",
                "media_id": baked_id,
            }
        ],
    )

    assert reasons(
        window,
        source_id,
        records,
    ) == {"queue"}


def test_model_fails_closed_without_runtime_state() -> None:
    media_id = "detached"
    records = {
        media_id: record(media_id),
    }
    window = dependency_window(records)
    window.state = None

    try:
        reasons(
            window,
            media_id,
            records,
        )
    except MediaLibraryError:
        pass
    else:
        raise AssertionError(
            "Missing live state must fail closed"
        )


def test_pending_output_item_is_explicitly_tracked() -> None:
    source = (
        ROOT
        / "chi_rho_studio"
        / "main_window.py"
    ).read_text(encoding="utf-8")

    assert (
        "self._pending_internal_output_item: "
        "dict | None = None"
        in source
    )

    cancel_start = source.index(
        "    def _cancel_pending_internal_output_change("
    )
    apply_start = source.index(
        "    def _apply_pending_internal_output_change(",
        cancel_start,
    )
    schedule_start = source.index(
        "    def _schedule_internal_output_change(",
        apply_start,
    )
    schedule_end = source.index(
        "    def _obs_scene_for_content_type(",
        schedule_start,
    )

    cancel = source[cancel_start:apply_start]
    apply_pending = source[
        apply_start:schedule_start
    ]
    schedule = source[
        schedule_start:schedule_end
    ]

    assert (
        "self._pending_internal_output_item = None"
        in cancel
    )
    assert (
        "self._pending_internal_output_item = None"
        in apply_pending
    )
    assert "pending_item: dict | None = None" in schedule
    assert (
        "self._pending_internal_output_item = ("
        in schedule
    )

    show_start = source.index(
        "    def _show_item("
    )
    show_end = source.index(
        "    def _render_queue_item_into_state(",
        show_start,
    )
    show_item = source[show_start:show_end]

    assert "pending_item=item_snapshot" in show_item


if __name__ == "__main__":
    test_queue_media_id_protects_detached_media()
    test_queue_source_snapshot_protects_detached_media()
    test_guest_queue_item_does_not_protect_host_detached_media()
    test_live_url_protects_even_while_idle()
    test_pending_item_protects_detached_media()
    test_any_crs_pair_member_protects_complete_ownership()
    test_model_fails_closed_without_runtime_state()
    test_pending_output_item_is_explicitly_tracked()

    print(
        "Detached Media dependency model contract tests passed."
    )
