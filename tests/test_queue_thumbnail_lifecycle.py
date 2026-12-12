from pathlib import Path

from chi_rho_studio.queue_thumbnails import (
    assign_new_occurrence_id,
    delete_occurrence_thumbnail,
    delete_queue_thumbnails,
    ensure_unique_occurrence_ids,
    occurrence_thumbnail_path,
    preserve_occurrence_id,
)
from chi_rho_studio.workspace import WorkspaceManager


def test_workspace_creates_thumbnail_directory(tmp_path: Path) -> None:
    manager = WorkspaceManager(tmp_path / "app")
    paths = manager.open()

    assert paths.thumbnails == paths.root / "thumbnails"
    assert paths.thumbnails.is_dir()


def test_occurrence_ids_are_unique_and_follow_reorder() -> None:
    queue = [{}, {}, {}]

    assert ensure_unique_occurrence_ids(queue)
    original_ids = [item["queue_occurrence_id"] for item in queue]

    assert len(set(original_ids)) == 3

    moved = queue.pop(2)
    queue.insert(0, moved)

    assert queue[0]["queue_occurrence_id"] == original_ids[2]
    assert queue[1]["queue_occurrence_id"] == original_ids[0]
    assert queue[2]["queue_occurrence_id"] == original_ids[1]


def test_duplicate_occurrence_id_is_repaired() -> None:
    first = {}
    assign_new_occurrence_id(first)

    duplicate = {
        "queue_occurrence_id": first["queue_occurrence_id"],
    }
    queue = [first, duplicate]

    assert ensure_unique_occurrence_ids(queue)
    assert queue[0]["queue_occurrence_id"] != queue[1]["queue_occurrence_id"]


def test_edit_preserves_occurrence_identity_and_thumbnail_can_be_invalidated(
    tmp_path: Path,
) -> None:
    previous = {}
    assign_new_occurrence_id(previous)

    edited = {"type": "bible"}
    preserve_occurrence_id(edited, previous)

    assert edited["queue_occurrence_id"] == previous["queue_occurrence_id"]

    thumbnail = occurrence_thumbnail_path(tmp_path, previous)
    assert thumbnail is not None
    thumbnail.write_bytes(b"thumbnail")

    assert delete_occurrence_thumbnail(tmp_path, previous)
    assert not thumbnail.exists()


def test_queue_thumbnail_cleanup_is_per_occurrence(tmp_path: Path) -> None:
    first = {}
    second = {}
    assign_new_occurrence_id(first)
    assign_new_occurrence_id(second)

    first_path = occurrence_thumbnail_path(tmp_path, first)
    second_path = occurrence_thumbnail_path(tmp_path, second)
    assert first_path is not None
    assert second_path is not None

    first_path.write_bytes(b"first")
    second_path.write_bytes(b"second")

    assert delete_occurrence_thumbnail(tmp_path, first)
    assert not first_path.exists()
    assert second_path.exists()

    assert delete_queue_thumbnails(tmp_path, [second]) == 1
    assert not second_path.exists()


def test_main_window_has_queue_thumbnail_lifecycle_hooks() -> None:
    project_root = Path(__file__).resolve().parents[1]
    source = (
        project_root / "chi_rho_studio" / "main_window.py"
    ).read_text(encoding="utf-8")

    assert source.count("assign_new_occurrence_id(item)") == 6
    assert "preserve_occurrence_id(item, previous_item)" in source
    assert "removed_item = self.queue.pop(row)" in source
    assert "self.workspace.paths.thumbnails, removed_item" in source
    assert "self.workspace.paths.thumbnails, self.queue" in source
    assert "ensure_unique_occurrence_ids(self.queue)" in source
