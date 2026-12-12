"""Create valid baseline and deliberately rejected import fixtures."""
import base64
import json
from pathlib import Path
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
REJECTIONS = {
    "network-image": {"style.css": '.crs-card{background-image:url("https://example.invalid/probe.png")}'},
    "network-css-import": {"style.css": '@import url("https://example.invalid/probe.css");'},
    "outside-package": {"style.css": '.crs-card{background-image:url("../outside.png")}'},
    "missing-package-image": {"style.css": '.crs-card{background-image:url("missing.png")}'},
    "navigation-markup": {"fragment.html": '<a href="marker.png">Not decorative markup</a>'},
    "declared-script": {"script": "page.js", "page.js": 'document.body.dataset.test="executed";'},
}


def build(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    source = HERE / "baseline"
    manifest = json.loads((source / "manifest.json").read_text())
    base = {p.relative_to(source).as_posix(): p.read_bytes()
            for p in source.rglob("*") if p.is_file() and p.name != "marker.base64"}
    base["marker.png"] = base64.b64decode((source / "marker.base64").read_text(), validate=False)
    packages = []
    for name, overrides in [("baseline", {}), *REJECTIONS.items()]:
        files = dict(base)
        metadata = dict(manifest)
        if name != "baseline":
            metadata["id"] = "oshgp.card-css.reject-" + name
            metadata["name"] = "REJECT TEST -- " + name
        for key, value in overrides.items():
            if key == "script":
                metadata[key] = value
            else:
                files[key] = value.encode()
        files["manifest.json"] = (json.dumps(metadata, indent=2) + "\n").encode()
        path = destination / ("CRS_card_css_" + name.replace("-", "_") + ".chirho-card")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for filename, body in sorted(files.items()):
                archive.writestr(filename, body)
        packages.append(path)
    return packages


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    for package in build(args.destination):
        print(package)
