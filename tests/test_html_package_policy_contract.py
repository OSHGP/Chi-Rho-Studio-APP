from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from chi_rho_studio.html_package_policy import html_package_root_for_url


with TemporaryDirectory() as temporary:
    media = Path(temporary) / "media"
    package = media / "items" / "first"
    (package / "pages").mkdir(parents=True)
    (package / "pages" / "index.html").write_text("ready", encoding="utf-8")
    other = media / "items" / "second"
    other.mkdir(parents=True)
    (other / "index.html").write_text("other", encoding="utf-8")

    assert html_package_root_for_url(
        media, "/user-assets/items/first/pages/index.html"
    ) == package
    guest = media / "guest" / "items" / "visitor"
    guest.mkdir(parents=True)
    (guest / "index.htm").write_text("guest", encoding="utf-8")
    assert html_package_root_for_url(
        media, "/user-assets/guest/items/visitor/index.htm"
    ) == guest
    assert html_package_root_for_url(media, "about:blank") is None
    assert html_package_root_for_url(media, "http://127.0.0.1/output") is None

    invalid = [
        "/user-assets/items/first/../second/index.html",
        "/user-assets/items/first/%2e%2e/second/index.html",
        "/user-assets/items/first/pages/missing.html",
        "/user-assets/items/first/pages/index.html?outside=1",
        "/user-assets/html-scene-assets/other/index.html",
    ]
    link = package / "outside.html"
    link.symlink_to(other / "index.html")
    invalid.append("/user-assets/items/first/outside.html")
    for url in invalid:
        try:
            html_package_root_for_url(media, url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Accepted invalid HTML entry: {url}")

    spaced = media / "items" / "space package"
    spaced.mkdir(parents=True)
    (spaced / "index.html").write_text("space", encoding="utf-8")
    url = "/user-assets/items/" + quote("space package") + "/index.html"
    assert html_package_root_for_url(media, url) == spaced

print("HTML package policy contract tests passed.")
