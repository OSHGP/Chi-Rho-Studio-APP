"""Generate Qt third-party credits from the tagged Qt 6.12.0 source records."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import posixpath
import re


METADATA_SHA256 = "a7a62a4064c7ea2653bcf4f8fad62a1c5ba31b8c7b19e7347e5849838acb86ba"
LICENSE_FILES_SHA256 = "d4375b899673fdf5e593235eba0b0bb807d4d1fe15185beb178696d9d927421d"
COMMON_LICENSES_SHA256 = "18ef00dc8dbc5497326e21f232b4e77c954c37871cfeaa6000ad23c31e9337be"
LIBJPEG_COPYRIGHT_SHA256 = "e5b349c6a98d997a8d0f5fcfe5cc900b1f76bbc32743674c52a70981498748c0"
WINDOWS_EXCLUSIONS = {"QEventDispatcher on macOS", "X Server helper"}
REQUIRED_DLLS = {
    "Qt6Core.dll", "Qt6Gui.dll", "Qt6Network.dll", "Qt6Multimedia.dll",
    "Qt6Qml.dll", "Qt6Quick.dll", "Qt6Svg.dll", "Qt6WebSockets.dll",
    "Qt6Widgets.dll",
}


def _read_pinned(path: Path, expected: str) -> dict:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Qt attribution source changed: " + path.name)
    return json.loads(data)


def collect(package: Path, *, source: Path | None = None) -> dict:
    base = source or Path(__file__).resolve().parent / "release_licenses" / "Qt"
    qt = package / "_internal" / "PySide6"
    if not all((qt / name).is_file() for name in REQUIRED_DLLS):
        raise ValueError("Qt DLL inventory changed; review third-party appendix")
    metadata = _read_pinned(base / "attribution-metadata-raw.json", METADATA_SHA256)
    licenses = _read_pinned(base / "third-party-license-files.json", LICENSE_FILES_SHA256)
    common = _read_pinned(base / "common-license-files.json", COMMON_LICENSES_SHA256)
    if any(x["source_tag"] != "v6.12.0" for x in (metadata, licenses, common)):
        raise ValueError("Qt attribution source tag changed")
    provided = {(file["repo"], file["path"]): file["content"] for file in licenses["files"]}
    destination = package / "third_party_licenses" / "Qt" / "third_party"
    destination.mkdir(parents=True, exist_ok=True)
    terms = package / "third_party_licenses" / "Qt" / "terms"
    terms.mkdir(parents=True, exist_ok=True)
    term_paths = {}
    for file in common["files"]:
        name = Path(file["path"]).name
        target = terms / file["repo"] / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(file["content"], encoding="utf-8")
        if name.endswith(".txt"):
            term_paths[name[:-4]] = target.relative_to(package).as_posix()
    for item in ("BSD-Source-Code", "ISC"):
        term_paths[item] = (terms / "qtmultimedia" / ("LICENSE." + item + ".txt")).relative_to(package).as_posix()
    libjpeg = (base / "libjpeg-copyright.txt").read_bytes()
    if hashlib.sha256(libjpeg).hexdigest() != LIBJPEG_COPYRIGHT_SHA256:
        raise ValueError("LibJPEG-turbo copyright text changed")
    copyright_path = destination / "qtbase" / "src" / "3rdparty" / "libjpeg" / "COPYRIGHT.txt"
    copyright_path.parent.mkdir(parents=True, exist_ok=True)
    copyright_path.write_bytes(libjpeg)
    entries = []
    for record in metadata["records"]:
        parsed = json.loads(record["raw"], strict=False)  # Qt upstream has literal newlines in a few fields.
        for item in parsed if isinstance(parsed, list) else [parsed]:
            if item["Name"] in WINDOWS_EXCLUSIONS:
                continue
            row = {key: item.get(key) for key in ("Name", "Version", "Copyright", "LicenseId")}
            if row["Name"] == "LibJPEG-turbo":
                row["Copyright"] = "See `" + copyright_path.relative_to(package).as_posix() + "`"
            row["source"] = ("https://github.com/qt/" + record["repo"] +
                             "/blob/v6.12.0/" + record["path"])
            license_name = item.get("LicenseFile")
            if license_name:
                relative = posixpath.normpath(posixpath.join(
                    posixpath.dirname(record["path"]), license_name))
                if relative.startswith("../") or relative.startswith("/"):
                    raise ValueError("Qt license path escapes source module")
                key = record["repo"], relative
                if key not in provided:
                    raise ValueError("Qt third-party license missing: " + str(key))
                target = destination / record["repo"] / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(provided[key], encoding="utf-8")
                row["license_file"] = target.relative_to(package).as_posix()
            row["terms"] = [term_paths[token] for token in re.split(r"\s+(?:AND|OR)\s+", row["LicenseId"])
                            if token in term_paths]
            entries.append(row)
    if len(entries) != 53:
        raise ValueError("Qt third-party attribution inventory changed")
    lines = ["# Qt 6.12.0 third-party attributions", "",
             "These are the tagged Qt source attributions for the modules in this Windows build.",
             "Entries exclusive to macOS and X11 were omitted. Each linked file preserves the",
             "upstream license text. See the corresponding-source package for the Qt source",
             "and `SOURCE_AND_REPLACEMENT.md` for replacement instructions.", ""]
    for row in entries:
        lines += ["## " + row["Name"], "",
                  "License: " + str(row["LicenseId"]),
                  "Copyright: " + "; ".join(row["Copyright"] if isinstance(row["Copyright"], list)
                                               else [str(row["Copyright"])]),
                  "Qt source record: " + row["source"]]
        if row.get("license_file"):
            lines.append("License text: `" + row["license_file"] + "`")
        for term in row["terms"]:
            lines.append("License term: `" + term + "`")
        lines.append("")
    (package / "third_party_licenses" / "Qt" / "THIRD_PARTY.md").write_text(
        "\n".join(lines), encoding="utf-8")
    return {"source_tag": "v6.12.0", "attribution_count": len(entries),
            "index": "third_party_licenses/Qt/THIRD_PARTY.md"}
