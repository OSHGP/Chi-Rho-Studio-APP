"""Replay the pinned public ENG-KJVCPB source through the entire CRS Bible stack."""

import argparse
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch
import zipfile

from chi_rho_studio.bible_alignment import active_alignment
from chi_rho_studio.database import BibleDatabase, package_sha256
from chi_rho_studio.service_plans import (
    PACKAGED_BIBLE_UNAVAILABLE,
    adopt_packaged_bibles_for_local,
    load_service_plan,
    save_service_plan,
)
from chi_rho_studio.state import OutputState


SOURCE_URL = "https://ebible.org/Scriptures/engkjvcpb_usfm.zip"
SOURCE_SHA = "62a1ee0f996a20523663c37e3c7afbc1bb01443488049f32a8178393ac52831b"
SCRIPTURE_SHA = "027cf71c2cbd610447044a593e23bb26a1c5c92f7bb6eb910db29fd38170cd44"
ESG10 = ["4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "1"]
CATALOG_ENTRY = {
    "id": "eng-kjvcpb",
    "abbreviation": "KJVCPB",
    "name": "King James Version with Apocrypha",
    "language": "English",
    "language_code": "eng",
    "rights_status": "public_domain",
    "format": "USFM",
    "downloadable": True,
    "download_url": SOURCE_URL,
}


def labels(item):
    return [row["verse_label"] for row in item["verses"]]


def active_label(state):
    snapshot = state.snapshot()
    return snapshot["verses"][snapshot["active_verse_index"]]["verse_label"]


def install_from_package(database, archive):
    # Replace only transport. The catalog installer still hashes, stages,
    # compares and imports through the ordinary production path.
    def download(_url, output, **_kwargs):
        with archive.open("rb") as source:
            shutil.copyfileobj(source, output)

    with patch("chi_rho_studio.database.download_to", download):
        return database.import_catalog_bible(CATALOG_ENTRY)


def read(plan, **options):
    return load_service_plan(plan, media_library=None, restore_media=False, **options)


def write(plan, queue, database, guest=None):
    return save_service_plan(
        plan, name=plan.stem, queue=queue, app_version="identity-acceptance",
        media_library=None, bible_database=database, guest_bible_database=guest,
        owner_workspace_id="crs-bible-identity-disposable-fixture",
        presentation={"original_text_ot_source": "VERIFY-RTL", "original_text_nt_source": "VERIFY-RTL"},
    )


def check_records(database, translation_id, records):
    metadata, actual = database.packaged_bible_snapshot(translation_id)
    assert actual == records
    assert metadata["content_fingerprint"] == database.translation_fingerprint(translation_id) == SCRIPTURE_SHA


def alignment_fixture(database):
    primary = database.replace_translation({"abbreviation": "VERIFY-LTR", "direction": "ltr", "language": "English", "language_code": "eng"}, [
        ("GEN", "Genesis", 1, 1, 1, "1", "Fixture first verse.", 1),
        ("GEN", "Genesis", 1, 1, 1, "1a", "Fixture added part.", 0),
        ("GEN", "Genesis", 1, 1, 2, "2-3", "Fixture bridge.", 0),
        ("GEN", "Genesis", 1, 1, 5, "5", "Fixture fifth verse.", 0),
    ])
    database.replace_translation({"abbreviation": "VERIFY-RTL", "direction": "rtl", "language": "Hebrew", "language_code": "hbo"}, [
        ("GEN", "בראשית", 1, 1, 1, "1", "בדיקה ראשונה", 1),
        ("GEN", "בראשית", 1, 1, 2, "2", "בדיקה שנייה", 0),
        ("GEN", "בראשית", 1, 1, 3, "3", "בדיקה שלישית", 0),
        ("GEN", "בראשית", 1, 1, 4, "4", "בדיקה רביעית", 0),
    ])
    passage = database.select_passage(primary, "GEN", "1:[1]-[5]")
    return [
        dict(passage, display_mode="parallel", parallel_source="VERIFY-RTL", parallel_layout="stacked"),
        dict(passage, display_mode="original", parallel_source="ORIGINAL", parallel_layout="side_by_side"),
    ]


def verify(source_archive, root, *, live_catalog, native_plan):
    assert package_sha256(source_archive) == SOURCE_SHA, "ENG-KJVCPB fixture SHA-256 differs"
    direct = BibleDatabase(root / "direct.sqlite")
    direct_id = direct.import_manual(source_archive, "USFM", CATALOG_ENTRY)
    _, records = direct.packaged_bible_snapshot(direct_id)
    assert len(records) == 36_822
    check_records(direct, direct_id, records)

    catalog = BibleDatabase(root / "catalog.sqlite")
    catalog_id = (
        catalog.import_catalog_bible(CATALOG_ENTRY) if live_catalog else install_from_package(catalog, source_archive)
    )
    check_records(catalog, catalog_id, records)
    assert catalog.translation_summary(catalog_id)["package_checksum"] == SOURCE_SHA
    print("PASS manual and automatic catalog install, 36,822 exact ordered records:", SCRIPTURE_SHA, flush=True)

    repacked = root / "same-content-new-package.zip"
    with zipfile.ZipFile(source_archive) as original, zipfile.ZipFile(repacked, "w", compression=zipfile.ZIP_DEFLATED) as target:
        target.comment = b"CRS fixture: same source, different archive bytes"
        for member in original.infolist():
            target.writestr(member.filename, original.read(member) if not member.is_dir() else b"")
    repacked_sha = package_sha256(repacked)
    assert repacked_sha != SOURCE_SHA
    assert install_from_package(catalog, repacked) == catalog_id
    assert len(catalog.translations()) == 1
    assert catalog.translation_summary(catalog_id)["package_checksum"] == repacked_sha
    check_records(catalog, catalog_id, records)
    print("PASS same-content repack catalog reuse and verified package checksum refresh", flush=True)

    exact = direct.select_passage(direct_id, "ESG", "1:[12a]")
    base = direct.select_passage(direct_id, "ESG", "1:12")
    chapter = direct.select_passage(direct_id, "ESG", "10")
    assert labels(exact) == labels(direct.select_passage(direct_id, "ESG", "1:12a")) == ["12a"]
    assert labels(base) == ["12"]
    assert labels(direct.select_passage(direct_id, "ESG", "1:[12]-[12a]")) == ["12", "12a"]
    assert labels(chapter) == ESG10
    assert labels(direct.select_passage(direct_id, "ESG", "10:[13]-[1]")) == ["13", "1"]
    state = OutputState()
    state.set_scroll_mode("continuous")
    state.show(direct.expand_passage_for_navigation(
        direct.select_passage(direct_id, "ESG", "10:[13]"),
    ))
    assert active_label(state) == "13"
    assert state.step_continuous_focus(1) and active_label(state) == "1"
    assert state.return_to_navigation_home() and active_label(state) == "13"
    print("PASS exact point, suffix shorthand, exact range and source-ordered navigation/home", flush=True)

    secondary_items = alignment_fixture(direct)
    plan = root / "identity-fixture.chirho"
    queue = [exact, chapter, *secondary_items]
    saved = write(plan, queue, direct)
    assert saved["bible_asset_count"] == 3 and saved["missing_bibles"] == []
    guest = BibleDatabase(root / "guest.sqlite")
    mounted = read(plan, bible_database=guest)
    assert not mounted["warnings"] and mounted["imported_bibles"] == 3
    check_records(guest, guest.translation_id("KJVCPB"), records)
    original = mounted["queue"][-1]
    assert original["original_bible_source"] == "VERIFY-RTL"
    assert all(verse["verse_label"] for verse in original["parallel"]["verses"])
    for layout, item in zip(("stacked", "side_by_side"), mounted["queue"][-2:], strict=True):
        primary = guest.expand_passage_for_navigation(item)
        parallel = guest.parallel_passage(primary, "VERIFY-RTL")
        assert primary["direction"] == "ltr" and parallel["direction"] == "rtl"
        state.set_parallel_options(True, "VERIFY-RTL", layout)
        state.show(dict(primary, parallel_verses=parallel["verses"], parallel_direction="rtl",
                        parallel_translation="VERIFY-RTL"))
        groups, _ = active_alignment(state.snapshot())
        assert [g["primary"] for g in groups] == [[0, 1], [2], [], [3]]
        assert [g["secondary"] for g in groups] == [[0], [1, 2], [3], []]
    print("PASS shared Parallel and Biblical Source Texts alignment, bridge once, unmatched records, LTR/RTL", flush=True)

    isolated = read(plan)
    assert isolated["queue"][0][PACKAGED_BIBLE_UNAVAILABLE]
    assert labels(isolated["queue"][0]) == ["12a"]
    assert isolated["queue"][-1]["parallel"]["direction"] == "rtl"
    local = BibleDatabase(root / "local.sqlite")
    save_as = root / "guest-save-as.chirho"
    write(save_as, mounted["queue"], direct, guest)
    collected = read(save_as, collect_bible_assets=True)
    adopt_packaged_bibles_for_local(collected["packaged_bibles"], collected["queue"], local)
    assert len(local.translations()) == 3
    check_records(local, local.translation_id("KJVCPB"), records)
    assert collected["owner_workspace_id"] == mounted["owner_workspace_id"]
    assert labels(collected["queue"][0]) == ["12a"]
    assert install_from_package(local, source_archive) == local.translation_id("KJVCPB")
    assert len(local.translations()) == 3
    print("PASS embedded v2, offline captured Scripture, Guest Save As, Local adoption and catalog reuse", flush=True)
    if native_plan:
        with plan.open("rb") as source, native_plan.open("xb") as output:
            shutil.copyfileobj(source, output)
        print(f"Native acceptance fixture: {native_plan}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="SHA-256-pinned ENG-KJVCPB USFM ZIP")
    parser.add_argument("--live-catalog", action="store_true", help="use the live provider for the first catalog install")
    parser.add_argument("--native-plan", type=Path, help="write a new disposable-workspace .chirho fixture")
    args = parser.parse_args()
    if args.native_plan and args.native_plan.suffix.casefold() != ".chirho":
        parser.error("--native-plan must end in .chirho")
    with tempfile.TemporaryDirectory(prefix="crs-bible-identity-stack-") as scratch:
        verify(args.archive, Path(scratch), live_catalog=args.live_catalog, native_plan=args.native_plan)


if __name__ == "__main__":
    main()
