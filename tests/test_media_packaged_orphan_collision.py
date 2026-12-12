from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.media_library import MediaLibrary


def test_packaged_file_preserves_orphan_directory() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        library = MediaLibrary(root / "media")

        source = root / "guest-image.png"
        source.write_bytes(b"portable-image-test")

        preferred = "foreign-media-id"
        orphan = library.items_root / preferred
        orphan.mkdir(parents=True)
        sentinel = orphan / "keep-me.txt"
        sentinel.write_text("preserve", encoding="utf-8")

        result = library.import_packaged_file(
            source,
            kind="image",
            preferred_id=preferred,
            title="Guest Image",
        )

        assert result["id"] != preferred
        assert sentinel.read_text(encoding="utf-8") == "preserve"
        assert library.source_path(result).is_file()


def test_packaged_html_preserves_orphan_directory() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        library = MediaLibrary(root / "media")

        html_root = root / "guest-html"
        html_root.mkdir()
        entry = html_root / "index.html"
        entry.write_text(
            "<!doctype html><title>Guest</title>",
            encoding="utf-8",
        )

        preferred = "foreign-html-id"
        orphan = library.items_root / preferred
        orphan.mkdir(parents=True)
        sentinel = orphan / "keep-me.txt"
        sentinel.write_text("preserve", encoding="utf-8")

        result = library.import_packaged_html(
            entry,
            preferred_id=preferred,
            title="Guest HTML",
        )

        assert result["id"] != preferred
        assert sentinel.read_text(encoding="utf-8") == "preserve"
        assert library.source_path(result).is_file()


if __name__ == "__main__":
    test_packaged_file_preserves_orphan_directory()
    test_packaged_html_preserves_orphan_directory()
    print("Packaged Media orphan-collision tests passed.")
