from __future__ import annotations

import copy
from types import SimpleNamespace

from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.media_library import MediaLibraryError


def record(media_id: str) -> dict:
    return {
        "id": media_id,
        "title": media_id,
        "kind": "video",
        "source": {
            "type": "local_file",
            "path": f"items/{media_id}/clip.mp4",
        },
    }


class FakeMediaLibrary:
    def __init__(
        self,
        *,
        fail_ids: set[str] | None = None,
    ):
        self.fail_ids = set(fail_ids or set())
        self.deleted: list[tuple[str, ...]] = []

    def delete_detached_managed_records(
        self,
        records: dict[str, dict],
    ) -> bool:
        ids = tuple(sorted(records))
        self.deleted.append(ids)

        if self.fail_ids.intersection(ids):
            raise MediaLibraryError(
                "simulated detached deletion failure"
            )

        return True


def window_for(
    detached: dict[str, dict],
    *,
    reasons: dict[str, set[str]] | None = None,
    guest: bool = False,
    loading: bool = False,
    fail_delete_ids: set[str] | None = None,
    fail_save: bool = False,
):
    library = FakeMediaLibrary(
        fail_ids=fail_delete_ids,
    )
    saves: list[dict] = []

    def validate(
        logical_id: str,
        records: dict[str, dict],
    ) -> dict[str, dict]:
        if logical_id not in records:
            raise MediaLibraryError(
                "logical record missing"
            )
        return copy.deepcopy(records)

    def dependency_reasons(
        logical_id: str,
        records: dict[str, dict],
    ) -> set[str]:
        del records
        return set(
            (reasons or {}).get(logical_id, set())
        )

    window = SimpleNamespace(
        _loading_session=loading,
        _detached_media=copy.deepcopy(detached),
        media_library=library,
        _validated_detached_media_records=validate,
        _detached_media_dependency_reasons=dependency_reasons,
        _is_guest_plan=lambda: guest,
    )

    def save_session() -> None:
        if fail_save:
            raise RuntimeError(
                "simulated session save failure"
            )
        saves.append(
            copy.deepcopy(window._detached_media)
        )

    window._save_session = save_session

    return window, library, saves


def reconcile(window) -> set[str]:
    return MainWindow._reconcile_detached_media(
        window
    )


def test_dependency_free_media_is_reclaimed() -> None:
    media_id = "detached-video"
    detached = {
        media_id: {
            "records": {
                media_id: record(media_id),
            },
        },
    }

    window, library, saves = window_for(
        detached
    )

    assert reconcile(window) == {media_id}
    assert library.deleted == [
        (media_id,)
    ]
    assert window._detached_media == {}
    assert saves == [{}]


def test_runtime_dependency_retains_media() -> None:
    media_id = "queued-video"
    detached = {
        media_id: {
            "records": {
                media_id: record(media_id),
            },
        },
    }

    window, library, saves = window_for(
        detached,
        reasons={
            media_id: {"queue"},
        },
    )

    assert reconcile(window) == set()
    assert library.deleted == []
    assert window._detached_media == detached
    assert saves == []


def test_guest_mode_defers_host_reclamation() -> None:
    media_id = "host-video"
    detached = {
        media_id: {
            "records": {
                media_id: record(media_id),
            },
        },
    }

    window, library, saves = window_for(
        detached,
        guest=True,
    )

    assert reconcile(window) == set()
    assert library.deleted == []
    assert window._detached_media == detached
    assert saves == []


def test_loading_session_defers_reclamation() -> None:
    media_id = "loading-video"
    detached = {
        media_id: {
            "records": {
                media_id: record(media_id),
            },
        },
    }

    window, library, saves = window_for(
        detached,
        loading=True,
    )

    assert reconcile(window) == set()
    assert library.deleted == []
    assert window._detached_media == detached
    assert saves == []


def test_delete_failure_fails_closed() -> None:
    media_id = "protected-video"
    detached = {
        media_id: {
            "records": {
                media_id: record(media_id),
            },
        },
    }

    window, library, saves = window_for(
        detached,
        fail_delete_ids={media_id},
    )

    assert reconcile(window) == set()
    assert library.deleted == [
        (media_id,)
    ]
    assert window._detached_media == detached
    assert saves == []


def test_crs_logical_ownership_is_deleted_together() -> None:
    source_id = "scene-source"
    baked_id = "scene-bake"

    source = record(source_id)
    baked = record(baked_id)

    detached = {
        source_id: {
            "records": {
                source_id: source,
                baked_id: baked,
            },
        },
    }

    window, library, saves = window_for(
        detached
    )

    assert reconcile(window) == {source_id}
    assert library.deleted == [
        tuple(sorted((source_id, baked_id)))
    ]
    assert window._detached_media == {}
    assert saves == [{}]


def test_save_failure_restores_journal_in_memory() -> None:
    media_id = "retry-video"
    detached = {
        media_id: {
            "records": {
                media_id: record(media_id),
            },
        },
    }

    window, library, saves = window_for(
        detached,
        fail_save=True,
    )

    try:
        reconcile(window)
    except RuntimeError:
        pass
    else:
        raise AssertionError(
            "Session save failure must propagate"
        )

    assert library.deleted == [
        (media_id,)
    ]
    assert window._detached_media == detached
    assert saves == []


if __name__ == "__main__":
    test_dependency_free_media_is_reclaimed()
    test_runtime_dependency_retains_media()
    test_guest_mode_defers_host_reclamation()
    test_loading_session_defers_reclamation()
    test_delete_failure_fails_closed()
    test_crs_logical_ownership_is_deleted_together()
    test_save_failure_restores_journal_in_memory()

    print(
        "Detached Media reconciliation contract tests passed."
    )
