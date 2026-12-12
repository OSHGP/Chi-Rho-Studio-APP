from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from chi_rho_studio.html_scene_manifest import (
    HtmlSceneManifestError,
    load_html_scene_manifest,
)
from chi_rho_studio.media_library import MediaLibrary


def write_package(path: Path, version: object = None) -> None:
    manifest = {
        "schema": "chi-rho-studio.scene",
        "version": 1,
        "uses": [],
        "controls": [],
    }
    if version is not None:
        manifest["package_version"] = version
    with ZipFile(path, "w") as archive:
        archive.writestr("index.html", "<!doctype html><h1>Version test</h1>")
        archive.writestr("crs-scene.json", json.dumps(manifest))


with TemporaryDirectory() as temporary:
    root = Path(temporary)
    library = MediaLibrary(root / "media")
    package = root / "versioned.zip"

    write_package(package, " 1.2.0 ")
    imported = library.import_html_package(package)
    assert imported["html_package_version"] == "1.2.0"
    assert imported["crs_scene_manifest"]["package_version"] == "1.2.0"
    assert MediaLibrary(root / "media").get(imported["id"])[
        "html_package_version"
    ] == "1.2.0"

    write_package(package, "2.0.0")
    relinked = library.relink_html(imported["id"], package)
    assert relinked["html_package_version"] == "2.0.0"

    write_package(package)
    unversioned = library.relink_html(imported["id"], package)
    assert "html_package_version" not in unversioned
    assert "package_version" not in unversioned["crs_scene_manifest"]

    baked_tree = root / "baked"
    baked_tree.mkdir()
    (baked_tree / "index.html").write_text(
        "<!doctype html><h1>Baked</h1>", encoding="utf-8"
    )
    guest_bake = library.import_packaged_html(
        baked_tree / "index.html",
        metadata={
            "kind": "html",
            "html_package_version": "1.2.0",
            "crs_scene_bake": {},
        },
    )
    assert guest_bake["html_package_version"] == "1.2.0"

    plain_tree = root / "plain"
    plain_tree.mkdir()
    (plain_tree / "index.html").write_text(
        "<!doctype html><h1>Ordinary HTML</h1>", encoding="utf-8"
    )
    plain = library.import_packaged_html(
        plain_tree / "index.html",
        metadata={"kind": "html", "html_package_version": "spoofed"},
    )
    assert "html_package_version" not in plain

    for invalid in ("", " " * 3, "x" * 65, 2, True):
        write_package(package, invalid)
        with TemporaryDirectory() as extracted:
            with ZipFile(package) as archive:
                archive.extractall(extracted)
            try:
                load_html_scene_manifest(Path(extracted))
            except HtmlSceneManifestError:
                pass
            else:
                raise AssertionError(f"Accepted invalid package version: {invalid!r}")

print("HTML package version contract tests passed.")
