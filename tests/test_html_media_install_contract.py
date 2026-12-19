from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path

from chi_rho_studio.html_scene_manifest import (
    CRS_SCENE_SCHEMA,
    CRS_SCENE_VERSION,
)
from chi_rho_studio.media_library import (
    MediaLibrary,
    MediaLibraryError,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def managed_root(
    library: MediaLibrary,
    item: dict,
) -> Path:
    return (
        library.root
        / item["source"]["root"]
    ).resolve()


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    library = MediaLibrary(root / "library")

    # --------------------------------------------------------
    # A ZIP containing only HTML remains ordinary plain HTML.
    # Unrelated files beside the selected ZIP are never imported.
    # --------------------------------------------------------
    crowded = root / "Downloads"
    crowded.mkdir()
    plain_package = crowded / "Plain.zip"
    with zipfile.ZipFile(plain_package, "w") as archive:
        archive.writestr(
            "test.html",
            "<!doctype html><h1>Plain HTML</h1>",
        )
    (crowded / "unrelated.mp4").write_bytes(b"do not copy")
    (crowded / "crs-scene.json").write_text(
        json.dumps({
            "schema": CRS_SCENE_SCHEMA,
            "version": CRS_SCENE_VERSION,
            "uses": ["church.name"],
            "controls": [],
        }),
        encoding="utf-8",
    )

    imported = library.import_html_package(
        plain_package,
        "Plain Test",
    )
    imported_root = managed_root(library, imported)
    assert imported["kind"] == "html"
    assert imported["source"]["entry_point"] == "test.html"
    assert sorted(path.name for path in imported_root.iterdir()) == [
        "test.html"
    ]
    assert "crs_scene_manifest" not in imported

    # --------------------------------------------------------
    # Images and videos remain ordinary single-file Media imports.
    # --------------------------------------------------------
    image_source = root / "still.png"
    video_source = root / "welcome.mp4"

    image_source.write_bytes(b"fake png")
    video_source.write_bytes(b"fake mp4")

    image = library.import_file(
        image_source,
        "image",
        "Still",
    )
    video = library.import_file(
        video_source,
        "video",
        "Welcome",
    )

    assert image["kind"] == "image"
    assert video["kind"] == "video"

    # --------------------------------------------------------
    # Multi-file HTML is explicit ZIP-package import.
    # A single wrapper directory is accepted for human-authored ZIPs.
    # --------------------------------------------------------
    package = root / "Tithes.zip"

    manifest = {
        "schema": CRS_SCENE_SCHEMA,
        "version": CRS_SCENE_VERSION,
        "uses": [
            "church.name",
            "theme.accent",
        ],
        "controls": [
            {
                "id": "heading",
                "type": "text",
                "default": "Give",
            }
        ],
    }

    with zipfile.ZipFile(
        package,
        "w",
    ) as archive:
        archive.writestr(
            "Tithes/index.html",
            "<!doctype html><link rel='stylesheet' href='style.css'>",
        )
        archive.writestr(
            "Tithes/style.css",
            "body { color: white; }",
        )
        archive.writestr(
            "Tithes/crs-scene.json",
            json.dumps(manifest),
        )
        archive.writestr(
            "Tithes/assets/logo.png",
            b"logo",
        )

    packaged = library.import_html_package(
        package,
        "Tithes",
    )

    packaged_root = managed_root(
        library,
        packaged,
    )

    assert packaged["kind"] == "html"
    assert (
        packaged["source"]["entry_point"]
        == "index.html"
    )
    assert (
        packaged["crs_scene_manifest"]
        == manifest
    )
    assert (
        packaged_root / "index.html"
    ).is_file()
    assert (
        packaged_root / "style.css"
    ).is_file()
    assert (
        packaged_root / "crs-scene.json"
    ).is_file()
    assert (
        packaged_root / "assets" / "logo.png"
    ).is_file()

    # --------------------------------------------------------
    # Relink also requires an explicit ZIP package. A ZIP with only HTML
    # replaces the CRS scene without retaining its old manifest.
    # --------------------------------------------------------
    relink_folder = root / "Desktop"
    relink_folder.mkdir()
    replacement = relink_folder / "Replacement.zip"
    with zipfile.ZipFile(replacement, "w") as archive:
        archive.writestr(
            "replacement.html",
            "<!doctype html><h1>Replacement</h1>",
        )
    (relink_folder / "do-not-copy.txt").write_text(
        "unrelated",
        encoding="utf-8",
    )

    relinked = library.relink_html(packaged["id"], replacement)
    relinked_root = managed_root(library, relinked)
    assert sorted(path.name for path in relinked_root.iterdir()) == [
        "replacement.html"
    ]
    assert "crs_scene_manifest" not in relinked

    try:
        library.relink_html(relinked["id"], relink_folder / "loose.html")
    except MediaLibraryError as error:
        assert "ZIP package" in str(error)
    else:
        raise AssertionError("Loose HTML relink was accepted.")

    # --------------------------------------------------------
    # ZIP traversal is rejected before anything can escape extraction root.
    # --------------------------------------------------------
    unsafe = root / "unsafe.zip"

    with zipfile.ZipFile(
        unsafe,
        "w",
    ) as archive:
        archive.writestr(
            "index.html",
            "<h1>Unsafe</h1>",
        )
        archive.writestr(
            "../escape.txt",
            "escape",
        )

    before_ids = {
        item["id"]
        for item in library.list_items()
    }

    try:
        library.import_html_package(
            unsafe,
            "Unsafe",
        )
    except MediaLibraryError as error:
        assert "unsafe path" in str(error)
    else:
        raise AssertionError(
            "ZIP traversal package was accepted."
        )

    after_ids = {
        item["id"]
        for item in library.list_items()
    }

    assert after_ids == before_ids
    assert not (root / "escape.txt").exists()

    # Package-local references remain portable. Outside local paths and
    # web-hosted resources fail before the library is changed.
    resource_package = root / "Resources.zip"

    def write_resource_package(html: str) -> None:
        with zipfile.ZipFile(resource_package, "w") as archive:
            archive.writestr("index.html", html)
            archive.writestr("assets/player.js", "document.title = 'Local';")
            archive.writestr("assets/photo.png", b"photo")

    write_resource_package(
        "<script src='assets/player.js'></script>"
        "<img src='assets/photo.png'>"
        "<img src='data:image/png;base64,cGhvdG8='>"
    )
    portable = library.import_html_package(resource_package, "Portable")
    portable_root = managed_root(library, portable)
    assert (portable_root / "assets/player.js").is_file()
    assert (portable_root / "assets/photo.png").is_file()

    rejected = (
        ("<script src='../outside.js'></script>", "outside the package"),
        ("<img src='file:///tmp/outside.png'>", "outside the package"),
        ("<script src='https://cdn.example/a.js'></script>", "web-hosted"),
        ("<link href='https://cdn.example/style.css' rel='stylesheet'>", "web-hosted"),
        ("<script src='assets/missing.js'></script>", "missing from the package"),
    )
    for html, expected in rejected:
        write_resource_package(html)
        before_ids = {item["id"] for item in library.list_items()}
        try:
            library.import_html_package(resource_package, "Rejected")
        except MediaLibraryError as error:
            assert expected in str(error), str(error)
        else:
            raise AssertionError(f"Outside resource import accepted: {html}")
        assert {item["id"] for item in library.list_items()} == before_ids

        before = library.get(portable["id"])
        try:
            library.relink_html(portable["id"], resource_package)
        except MediaLibraryError as error:
            assert expected in str(error), str(error)
        else:
            raise AssertionError(f"Outside resource relink accepted: {html}")
        assert library.get(portable["id"]) == before
        assert (portable_root / "assets/player.js").is_file()


# ------------------------------------------------------------
# Settings UI dispatch contract.
# ------------------------------------------------------------
main_source = (
    PROJECT_ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

for token in (
    "HTML_PACKAGE_EXTENSIONS",
    "library.import_html_package(",
    "library.relink_html(",
    "HTML ZIP packages (*.chirho-html *.zip)",
):
    assert token in main_source

# Import may focus the newly installed item, but must not automatically
# check it for batch/remove actions. Existing operator checks are preserved.
assert "checked_before = set(self._checked_settings_media_ids())" in main_source
assert "checked_ids=checked_before" in main_source
assert "checked_ids=imported_ids" not in main_source

print(
    "HTML Media install/package contract tests passed."
)
