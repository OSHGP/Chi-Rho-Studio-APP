"""Keep native CRS package formats visible first, without dropping ZIP imports."""
import hashlib
from pathlib import Path
import re


# Existing downloadable locale packs may list only ZIP or combine ZIP with
# the new extensions. Retain their labels and split the ZIP pattern out.
_PACKAGE_FILTER_ALIASES = {
    "media.supported_filter": "*.chirho-html",
    "media.html_filter": "*.chirho-html",
    "hymns.import_file_types": "*.chirho-hymnal",
    "hymns.hymnal_zip_files": "*.chirho-hymnal",
    "settings.templates.package_filter": "*.chirho-bcc",
}

# ZIP is a language-neutral format name. Do not introduce an English-only
# phrase into every installed locale just to label the legacy format.
LEGACY_ZIP_FILTER = "ZIP (*.zip)"


def _filter_parts(group: str) -> tuple[str, list[str]]:
    label, separator, patterns = group.rpartition("(")
    if not separator or not patterns.endswith(")"):
        return group, []
    return label, patterns[:-1].split()


def with_package_filter_alias(key: str, text: str) -> str:
    alias = _PACKAGE_FILTER_ALIASES.get(key)
    if not alias:
        return text

    groups = []
    found_package = False
    for group in text.split(";;"):
        if group.strip() == LEGACY_ZIP_FILTER:
            continue
        label, patterns = _filter_parts(group)
        if "*.zip" in patterns:
            patterns = [pattern for pattern in patterns if pattern != "*.zip"]
            if alias not in patterns:
                patterns.append(alias)
            group = f"{label}({' '.join(patterns)})"
        if alias in patterns:
            found_package = True
        groups.append(group)

    if not found_package:
        # An unrecognized or malformed translation should not lose its
        # original file filters.
        return text

    # Keep an existing translated All files group last. Some dialogs (e.g.
    # scene packages) do not previously offer All files; don't invent one.
    insert_at = next((i for i, group in enumerate(groups)
                      if _filter_parts(group)[1] == ["*"]), len(groups))
    groups.insert(insert_at, LEGACY_ZIP_FILTER)
    return ";;".join(groups)


def hymnal_export_path(path: str | Path, selected_filter: str) -> Path:
    """Resolve the save choice, including older native-dialog suffix behavior."""
    destination = Path(path)
    suffix = destination.suffix.casefold()
    if selected_filter.strip() == LEGACY_ZIP_FILTER:
        if suffix != ".zip":
            return destination.with_suffix(".zip")
    elif suffix not in {".chirho-hymnal", ".zip"}:
        return destination.with_suffix(".chirho-hymnal")
    return destination


# Keep a suggested basename modest on both UTF-8 and UTF-16 filesystems.
# This limits only the proposed filename, not what users may name their
# Hymnal or the metadata stored inside its archive.
MAX_HYMNAL_EXPORT_STEM_BYTES = 100


def hymnal_export_filename(title: str) -> str:
    """Generate a portable, bounded suggestion while preserving short names."""
    title = str(title)
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", title).strip(" .") or "Hymnal"
    first, separator, remainder = stem.partition(".")
    reserved = {"con", "prn", "aux", "nul", "conin$", "conout$",
                *(f"com{n}" for n in "123456789¹²³"),
                *(f"lpt{n}" for n in "123456789¹²³")}
    if first.rstrip(" ").casefold() in reserved:
        stem = first.rstrip(" ") + "_" + separator + remainder

    encoded = stem.encode("utf-8")
    if len(encoded) > MAX_HYMNAL_EXPORT_STEM_BYTES:
        suffix = "-" + hashlib.sha256(title.encode("utf-8")).hexdigest()[:10]
        # Decode only complete code points, then trim invalid trailing dots/spaces.
        prefix = encoded[:MAX_HYMNAL_EXPORT_STEM_BYTES - len(suffix)].decode("utf-8", "ignore")
        stem = (prefix.rstrip(" .") or "Hymnal") + suffix
    return stem + ".chirho-hymnal"
