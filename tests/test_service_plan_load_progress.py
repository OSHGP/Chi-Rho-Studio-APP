from pathlib import Path
from fractions import Fraction
from unittest.mock import patch
import tempfile

from chi_rho_studio import service_plans
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.service_plans import load_service_plan, save_service_plan


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="crs-service-plan-load-progress-") as directory:
        root = Path(directory)
        exercise_progress(root)
        exercise_multiple_items_and_retry(root)
        exercise_later_occurrence_needs_extraction(root)


def exercise_progress(root: Path) -> None:
    source_library = MediaLibrary(root / "source-media")
    destination_library = MediaLibrary(root / "destination-media")

    source = root / "welcome.mp4"
    source.write_bytes(b"portable-video-" * 120000)
    record = source_library.import_file(source, kind="video", title="Welcome Video")
    queue = [
        {
            "type": "media",
            "reference": "Welcome Video",
            "media_id": record["id"],
            "media_kind": "video",
        },
        {
            "type": "media",
            "reference": "Welcome Video Again",
            "media_id": record["id"],
            "media_kind": "video",
        },
    ]

    plan = root / "Sunday.chirho"
    save_service_plan(
        plan,
        name="Sunday",
        queue=queue,
        app_version="test",
        media_library=source_library,
    )

    events: list[dict] = []
    result = load_service_plan(
        plan,
        media_library=destination_library,
        progress=events.append,
    )
    media_events = [event for event in events if event.get("phase") == "media"]

    assert events and events[0]["phase"] == "preparing"
    assert events[-1]["phase"] == "finalizing"
    assert media_events
    assert media_events[-1]["bytes_total"] > 0
    assert media_events[-1]["bytes_done"] == media_events[-1]["bytes_total"]
    assert max(event["bytes_done"] for event in media_events) <= media_events[-1]["bytes_total"]
    assert len(destination_library.list_items()) == 1
    assert len(result["queue"]) == 2
    assert result["queue"][0]["media_id"] == result["queue"][1]["media_id"]

    assert any(event["phase"] == "media_installing" for event in events)
    assert media_events[-1]["bytes_done"] == source.stat().st_size

    events.clear()
    result = load_service_plan(plan, media_library=destination_library, progress=events.append)
    assert all(event["phase"] not in {"media", "media_installing"} for event in events)
    assert events[-1]["bytes_done"] == events[-1]["bytes_total"] == 0
    assert result["imported_assets"] == 0



def make_video_plan(root, titles):
    root.mkdir()
    library = MediaLibrary(root / "media")
    records = {}
    sizes = {}
    for i, title in enumerate(dict.fromkeys(titles), start=1):
        path = root / f"{title}.mp4"
        data = bytes([i]) * (i * 1024 * 1024 + 19)
        path.write_bytes(data)
        records[title] = library.import_file(path, kind="video", title=title)
        sizes[title] = len(data)
    queue = [
        {"type": "media", "reference": title, "media_id": records[title]["id"], "media_kind": "video"}
        for title in titles
    ]
    plan = root / "Service.chirho"
    save_service_plan(plan, name="Service", queue=queue, app_version="test", media_library=library)
    return plan, library, records, sizes


def assert_continuous_media(events):
    media = [event for event in events if event["phase"] in {"media", "media_installing"}]
    assert media and all(event["bytes_total"] > 0 for event in media)
    positions = [Fraction(event["bytes_done"], event["bytes_total"]) for event in media]
    actual_bytes = [event["bytes_done"] for event in media]
    assert actual_bytes == sorted(actual_bytes)
    assert positions == sorted(positions)
    assert all(0 <= position <= 1 for position in positions)
    for previous, event in zip(media, media[1:]):
        if event["phase"] == "media_installing":
            assert previous["phase"] == "media"
            for field in ("label", "bytes_done", "bytes_total", "asset_index", "asset_total"):
                assert event[field] == previous[field], (field, previous, event)
    return media


def exercise_multiple_items_and_retry(root):
    plan, source, records, sizes = make_video_plan(root / "multiple", ["First", "Matched", "Second", "First"])
    destination = MediaLibrary(root / "destination-multiple")
    prior = records["Matched"]
    destination.import_packaged_file(source.source_path(prior), kind="video", preferred_id=prior["id"], title=prior["title"])
    real_import = destination.import_packaged_file
    failed = False

    def import_one(path, **kwargs):
        nonlocal failed
        if kwargs["title"] == "First" and not failed:
            failed = True
            raise OSError("Fixture first installation failed")
        return real_import(path, **kwargs)

    events = []
    with patch.object(destination, "import_packaged_file", side_effect=import_one):
        result = load_service_plan(plan, media_library=destination, progress=events.append)
    media = assert_continuous_media(events)
    installs = [event for event in media if event["phase"] == "media_installing"]
    assert [(event["label"], event["bytes_done"]) for event in installs] == [
        ("First", sizes["First"]),
        ("Second", sizes["First"] + sizes["Second"]),
        ("First", sizes["First"] + sizes["Second"]),
    ]
    assert [event["asset_index"] for event in installs] == [1, 3, 1]
    assert installs[-1]["bytes_total"] == sizes["First"] + sizes["Second"]
    assert result["imported_assets"] == 2
    assert any("Fixture first installation failed" in warning for warning in result["warnings"])


def exercise_later_occurrence_needs_extraction(root):
    # A match for the first occurrence must not reduce the total until all
    # references have been seen. A later reference can still require extraction.
    plan, source, records, sizes = make_video_plan(root / "later", ["Shared", "Middle", "Shared"])
    destination = MediaLibrary(root / "destination-later")
    prior = records["Shared"]
    destination.import_packaged_file(source.source_path(prior), kind="video", preferred_id=prior["id"], title=prior["title"])
    lookup = service_plans._existing_media_matches_asset
    shared_lookups = 0

    def match(library, media_id, asset):
        nonlocal shared_lookups
        if media_id == prior["id"]:
            shared_lookups += 1
            if shared_lookups == 2:
                return None
        return lookup(library, media_id, asset)

    events = []
    with patch.object(service_plans, "_existing_media_matches_asset", side_effect=match):
        load_service_plan(plan, media_library=destination, progress=events.append)
    media = assert_continuous_media(events)
    total = sizes["Shared"] + sizes["Middle"]
    assert all(event["bytes_total"] == total for event in media)
    assert [event["label"] for event in media if event["phase"] == "media_installing"] == ["Middle", "Shared"]
    assert media[-1]["bytes_done"] == total


if __name__ == "__main__":
    main()
    print("Service Plan load progress tests passed.")
