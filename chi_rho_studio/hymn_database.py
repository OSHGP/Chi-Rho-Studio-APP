from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


SECTION_HEADING_RE = re.compile(r"^#(?!>)\s*(.+?)\s*$")
SECTION_REPEAT_RE = re.compile(r"^#>\s*(.+?)\s*$")

_HYMN_METADATA_ALIASES = {
    "title": "title",
    "alternate title": "alternate_title",
    "alternate_title": "alternate_title",
    "author": "author",
    "composer": "composer",
    "tune": "tune",
    "language": "language",
    "rights": "rights_status",
    "rights status": "rights_status",
    "rights_status": "rights_status",
    "source": "source",
    "attribution": "attribution",
    "license": "attribution",
    "tags": "tags",
    "hymnal": "hymnal",
    "number": "number",
    "hymn number": "number",
    "page": "number",
    "page number": "number",
}



def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_scalar(value: object) -> str:
    return str(value or "").strip()


def _search_text(value: object) -> str:
    """Normalize hymn-library text for forgiving multilingual search."""

    decomposed = unicodedata.normalize("NFKD", str(value or "")).casefold()
    without_marks = "".join(
        character
        for character in decomposed
        if not unicodedata.category(character).startswith("M")
    )
    return " ".join(without_marks.split())



_HYMN_IDENTITY_SCALAR_FIELDS = (
    "title",
    "author",
    "composer",
    "tune",
    "language",
)


def _hymn_identity_scalar(value: object) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return " ".join(text.split()).casefold()


def _hymn_identity_lyrics(value: object) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip(" \t") for line in text.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines).casefold()


def hymn_identity_fingerprint(hymn: dict) -> str:
    """Return a conservative semantic identity for one Hymn record."""
    if not isinstance(hymn, dict):
        raise TypeError("Hymn identity requires a hymn record.")

    sections = []
    for raw_section in list(hymn.get("sections") or []):
        if not isinstance(raw_section, dict):
            continue
        sections.append(
            {
                "section_type": _hymn_identity_scalar(
                    raw_section.get("section_type", "")
                ),
                "label": _hymn_identity_scalar(raw_section.get("label", "")),
                "text": _hymn_identity_lyrics(raw_section.get("text", "")),
            }
        )

    if not _hymn_identity_scalar(hymn.get("title", "")) or not sections:
        raise ValueError("Hymn identity requires a title and lyric sections.")

    payload = {
        "identity_version": 1,
        "fields": {
            field: _hymn_identity_scalar(hymn.get(field, ""))
            for field in _HYMN_IDENTITY_SCALAR_FIELDS
        },
        "sections": sections,
    }
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _natural_sort_key(value: object) -> tuple:
    """Sort hymn/page labels naturally so 2 comes before 10."""

    text = _search_text(value)
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in re.split(r"(\d+)", text)
        if part
    )


def _sort_hymn_rows(
    hymns: list[dict], sort_key: str, descending: bool
) -> list[dict]:
    """Return stable front-library ordering while keeping blank fields last."""

    key_name = (
        str(sort_key)
        if str(sort_key) in {"number", "title", "first_line", "author"}
        else "title"
    )

    def value_for(hymn: dict) -> str:
        return str(hymn.get(key_name, "") or "").strip()

    populated = [hymn for hymn in hymns if value_for(hymn)]
    empty = [hymn for hymn in hymns if not value_for(hymn)]

    if key_name == "number":
        populated.sort(
            key=lambda hymn: (
                _natural_sort_key(hymn.get("number", "")),
                _search_text(hymn.get("title", "")),
                int(hymn.get("id", 0)),
            ),
            reverse=bool(descending),
        )
    else:
        populated.sort(
            key=lambda hymn: (
                _search_text(hymn.get(key_name, "")),
                _search_text(hymn.get("title", "")),
                int(hymn.get("id", 0)),
            ),
            reverse=bool(descending),
        )

    # Missing page/author/first-line values remain at the bottom in both
    # directions instead of jumping to the top when descending.
    empty.sort(
        key=lambda hymn: (
            _search_text(hymn.get("title", "")),
            int(hymn.get("id", 0)),
        )
    )
    return populated + empty



_ESCAPED_SECTION_HEADING_RE = re.compile(
    r"^\s*\\#\s*(?:verse|chorus|refrain|bridge|intro|ending)\b",
    re.IGNORECASE,
)


def prepare_hymn_text_for_import(text: str) -> tuple[str, list[str]]:
    """Return import text plus high-confidence structural review warnings."""

    source = str(text).replace("\r\n", "\n").replace("\r", "\n")
    kept: list[str] = []
    warnings: list[str] = []

    for line_number, raw in enumerate(source.split("\n"), start=1):
        stripped = raw.strip()

        if stripped == "#>":
            warnings.append(
                f'Line {line_number}: found "#>" without a section name; '
                'the malformed repeat marker was ignored. '
                'Use "#> Chorus" or "#> Refrain".'
            )
            continue

        if _ESCAPED_SECTION_HEADING_RE.match(raw):
            warnings.append(
                f'Line {line_number}: found "{stripped}", which looks like '
                "an escaped section heading; it was imported as lyric text."
            )

        kept.append(raw)

    return "\n".join(kept), warnings


def _import_alias_map(defaults: dict[str, str], import_aliases: dict | None, group: str) -> dict[str, str]:
    """Merge locale aliases without overriding English or guessing collisions."""
    result = dict(defaults)
    groups = import_aliases.get(group, {}) if isinstance(import_aliases, dict) else {}
    candidates: dict[str, set[str]] = {}
    if isinstance(groups, dict):
        for canonical, aliases in groups.items():
            if canonical not in set(defaults.values()) or not isinstance(aliases, list):
                continue
            for alias in aliases:
                if not isinstance(alias, str):
                    continue
                normalized = " ".join(unicodedata.normalize("NFC", alias).casefold().split())
                if normalized:
                    candidates.setdefault(normalized, set()).add(canonical)
    for alias, meanings in candidates.items():
        if alias not in result and len(meanings) == 1:
            result[alias] = next(iter(meanings))
    return result


def parse_hymn_text(text: str, *, import_aliases: dict | None = None) -> dict:
    """Parse the human-editable Chi Rho Studio hymn text format."""
    source = str(text).replace("\r\n", "\n").replace("\r", "\n")
    metadata_aliases = _import_alias_map(_HYMN_METADATA_ALIASES, import_aliases, "metadata")
    metadata: dict[str, str] = {}
    sections: list[dict] = []
    current_label = ""
    current_lines: list[str] = []
    body_started = False

    def flush() -> None:
        nonlocal current_label, current_lines
        lyric = "\n".join(current_lines).strip()
        if current_label and lyric:
            sections.append({
                "label": current_label,
                "section_type": section_type_from_label(current_label, import_aliases=import_aliases),
                "text": lyric,
            })
        current_label = ""
        current_lines = []

    def repeat_section(label: str) -> None:
        wanted = _hymn_identity_scalar(label)
        if not wanted:
            raise ValueError("A hymn repeat marker needs a section label.")
        for section in reversed(sections):
            if _hymn_identity_scalar(section.get("label", "")) == wanted:
                sections.append({
                    "label": str(section.get("label", "") or ""),
                    "section_type": str(section.get("section_type", "") or section_type_from_label(label, import_aliases=import_aliases)),
                    "text": str(section.get("text", "") or ""),
                })
                return
        raise ValueError(f"Repeat section not found: {label}")

    for raw in source.splitlines():
        repeat = SECTION_REPEAT_RE.match(raw)
        heading = SECTION_HEADING_RE.match(raw)
        if repeat:
            body_started = True
            flush()
            repeat_section(repeat.group(1).strip())
            continue
        if heading:
            body_started = True
            flush()
            current_label = heading.group(1).strip()
            continue
        if not body_started:
            line = raw.strip()
            if not line:
                continue
            if ":" in line:
                key, value = line.split(":", 1)
                alias = metadata_aliases.get(" ".join(unicodedata.normalize("NFC", key).strip().casefold().split()))
                if alias:
                    metadata[alias] = value.strip()
            continue
        if current_label:
            current_lines.append(raw[1:] if raw.startswith(r"\#") else raw.rstrip())

    flush()
    return {
        "title": metadata.get("title", ""),
        "alternate_title": metadata.get("alternate_title", ""),
        "author": metadata.get("author", ""),
        "composer": metadata.get("composer", ""),
        "tune": metadata.get("tune", ""),
        "language": metadata.get("language", "English") or "English",
        "rights_status": metadata.get("rights_status", "unknown") or "unknown",
        "source": metadata.get("source", ""),
        "attribution": metadata.get("attribution", ""),
        "tags": metadata.get("tags", ""),
        "hymnal": metadata.get("hymnal", ""),
        "number": metadata.get("number", ""),
        "sections": sections,
    }



OPENLYRICS_NAMESPACE = "http://openlyrics.info/namespace/2009/song"
OPENLYRICS_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
OPENLYRICS_SUPPORTED_VERSIONS = frozenset({"0.8", "0.9"})

_OPENLYRICS_LANGUAGE_NAMES = {
    "cs": "Czech",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "fi": "Finnish",
    "fr": "French",
    "he": "Hebrew",
    "hu": "Hungarian",
    "it": "Italian",
    "la": "Latin",
    "nl": "Dutch",
    "no": "Norwegian",
    "pl": "Polish",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "sk": "Slovak",
    "sv": "Swedish",
    "uk": "Ukrainian",
}

_OPENLYRICS_SECTION_NAMES = {
    "i": ("Intro", "intro"),
    "v": ("Verse", "verse"),
    "p": ("Pre-Chorus", "custom"),
    "c": ("Chorus", "chorus"),
    "s": ("Solo", "custom"),
    "b": ("Bridge", "bridge"),
    "m": ("Middle", "custom"),
    "o": ("Other", "custom"),
    "e": ("Ending", "ending"),
}


def _xml_local_name(tag: object) -> str:
    value = str(tag or "")
    return value.rsplit("}", 1)[-1] if "}" in value else value


def _xml_namespace(tag: object) -> str:
    value = str(tag or "")
    if value.startswith("{") and "}" in value:
        return value[1:].split("}", 1)[0]
    return ""


def _xml_child(parent: ET.Element | None, name: str) -> ET.Element | None:
    if parent is None:
        return None
    for child in list(parent):
        if _xml_local_name(child.tag) == name:
            return child
    return None


def _xml_children(parent: ET.Element | None, name: str) -> list[ET.Element]:
    if parent is None:
        return []
    return [
        child
        for child in list(parent)
        if _xml_local_name(child.tag) == name
    ]


def _xml_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def _openlyrics_language(value: object) -> str:
    raw = _clean_scalar(value).replace("_", "-")
    if not raw:
        return ""
    base = raw.split("-", 1)[0].casefold()
    return _OPENLYRICS_LANGUAGE_NAMES.get(base, raw)


def _openlyrics_target_language(
    root: ET.Element,
    titles: list[ET.Element],
    verses: list[ET.Element],
) -> str:
    root_language = _clean_scalar(root.get(OPENLYRICS_XML_LANG))
    if root_language:
        return root_language
    for element in [*verses, *titles]:
        if _clean_scalar(element.get("translit")):
            continue
        language = _clean_scalar(element.get("lang"))
        if language:
            return language
    return ""


def _openlyrics_variant_rank(
    element: ET.Element,
    target_language: str,
) -> int:
    if _clean_scalar(element.get("translit")):
        return 3
    language = _clean_scalar(element.get("lang"))
    if target_language and language.casefold() == target_language.casefold():
        return 0
    if not language:
        return 1
    if not target_language:
        return 0
    return 2


def _openlyrics_visible_text(element: ET.Element) -> str:
    pieces: list[str] = []

    def walk(node: ET.Element) -> None:
        if node.text:
            pieces.append(node.text)
        for child in list(node):
            name = _xml_local_name(child.tag)
            if name == "br":
                pieces.append("\n")
            elif name in {"chord", "beat", "comment"}:
                pass
            else:
                walk(child)
            if child.tail:
                pieces.append(child.tail)

    walk(element)
    source = "".join(pieces).replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in source.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _openlyrics_section_label(name: str) -> tuple[str, str]:
    clean = _clean_scalar(name)
    match = re.fullmatch(
        r"([ivpcsbmoe])(\d*)([a-z]*)",
        clean.casefold().replace(" ", ""),
    )
    if not match:
        return clean or "Section", "custom"
    prefix, number, part = match.groups()
    base, section_type = _OPENLYRICS_SECTION_NAMES[prefix]
    suffix = ""
    if number:
        suffix += f" {number}"
    if part:
        suffix += part.upper() if number else f" {part.upper()}"
    return f"{base}{suffix}", section_type


def _openlyrics_unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        clean = _clean_scalar(value)
        key = clean.casefold()
        if clean and key not in seen:
            seen.add(key)
            result.append(clean)
    return result


def _openlyrics_join_unique(
    values: list[str],
    separator: str = "; ",
) -> str:
    return separator.join(_openlyrics_unique(values))


def parse_openlyrics_xml(data: str | bytes) -> dict:
    """Normalize one OpenLyrics XML document into a CRS Hymn record."""

    raw = data if isinstance(data, bytes) else str(data).encode("utf-8")
    if b"<!DOCTYPE" in raw.lstrip().upper():
        raise ValueError(
            "OpenLyrics files with DOCTYPE declarations are not supported."
        )

    try:
        root = ET.fromstring(data)
    except (ET.ParseError, ValueError, TypeError) as error:
        raise ValueError(f"Invalid OpenLyrics XML: {error}") from error

    if _xml_local_name(root.tag) != "song":
        raise ValueError("OpenLyrics XML must have a <song> root element.")

    namespace = _xml_namespace(root.tag)
    version = _clean_scalar(root.get("version"))
    if namespace not in {"", OPENLYRICS_NAMESPACE}:
        raise ValueError(f"Unsupported OpenLyrics namespace: {namespace}")
    if not namespace and version not in OPENLYRICS_SUPPORTED_VERSIONS:
        raise ValueError("XML is not recognized as an OpenLyrics song.")
    if version and version not in OPENLYRICS_SUPPORTED_VERSIONS:
        raise ValueError(f"Unsupported OpenLyrics version: {version}")

    properties = _xml_child(root, "properties")
    titles_group = _xml_child(properties, "titles")
    title_elements = _xml_children(titles_group, "title")
    lyrics = _xml_child(root, "lyrics")
    verse_elements = _xml_children(lyrics, "verse")
    if not title_elements:
        raise ValueError("OpenLyrics song is missing a title.")
    if not verse_elements:
        raise ValueError("OpenLyrics song is missing lyric verses.")

    target_language = _openlyrics_target_language(
        root,
        title_elements,
        verse_elements,
    )

    title_candidates = [
        element
        for element in title_elements
        if not _clean_scalar(element.get("translit"))
    ] or title_elements
    title_candidates = [
        element
        for _index, element in sorted(
            enumerate(title_candidates),
            key=lambda item: (
                _openlyrics_variant_rank(item[1], target_language),
                item[0],
            ),
        )
    ]
    if target_language:
        matching_titles = [
            element
            for element in title_candidates
            if (
                _clean_scalar(element.get("lang")).casefold()
                == target_language.casefold()
                or not _clean_scalar(element.get("lang"))
            )
        ]
        if matching_titles:
            title_candidates = matching_titles

    title_values = _openlyrics_unique(
        [_xml_text(element) for element in title_candidates]
    )
    if not title_values:
        raise ValueError("OpenLyrics song title is empty.")

    lyric_authors: list[str] = []
    composers: list[str] = []
    attribution_parts: list[str] = []
    for author in _xml_children(_xml_child(properties, "authors"), "author"):
        name = _xml_text(author)
        if not name:
            continue
        author_type = _clean_scalar(author.get("type")).casefold()
        if author_type in {"", "words"}:
            lyric_authors.append(name)
        elif author_type == "music":
            composers.append(name)
        elif author_type in {"translation", "translator"}:
            attribution_parts.append(f"Translator: {name}")
        elif author_type == "arrangement":
            attribution_parts.append(f"Arrangement: {name}")
        else:
            attribution_parts.append(
                f"OpenLyrics author ({author_type}): {name}"
            )

    copyright_text = _xml_text(_xml_child(properties, "copyright"))
    if copyright_text:
        attribution_parts.insert(0, copyright_text)

    ccli_number = _xml_text(_xml_child(properties, "ccliNo"))
    if ccli_number:
        attribution_parts.append(f"CCLI Song No. {ccli_number}")

    publisher = _xml_text(_xml_child(properties, "publisher"))
    if publisher:
        attribution_parts.append(f"Publisher: {publisher}")

    keyword_text = _xml_text(_xml_child(properties, "keywords"))
    tag_parts = [
        part.strip()
        for part in keyword_text.split(",")
        if part.strip()
    ]
    tag_parts.extend(
        _xml_text(theme)
        for theme in _xml_children(
            _xml_child(properties, "themes"),
            "theme",
        )
        if _xml_text(theme)
    )

    songbook_refs: list[dict[str, str]] = []
    for songbook in _xml_children(
        _xml_child(properties, "songbooks"),
        "songbook",
    ):
        hymnal = _clean_scalar(songbook.get("name"))
        number = _clean_scalar(songbook.get("entry"))
        if hymnal or number:
            songbook_refs.append(
                {"hymnal": hymnal, "number": number}
            )

    grouped: dict[str, list[tuple[int, ET.Element]]] = {}
    ordered_names: list[str] = []
    for index, verse in enumerate(verse_elements):
        name = _clean_scalar(verse.get("name"))
        if not name:
            continue
        key = name.casefold()
        if key not in grouped:
            grouped[key] = []
            ordered_names.append(key)
        grouped[key].append((index, verse))

    section_by_name: dict[str, dict] = {}
    selected_language = target_language
    for key in ordered_names:
        variants = sorted(
            grouped[key],
            key=lambda item: (
                _openlyrics_variant_rank(item[1], target_language),
                item[0],
            ),
        )
        verse = variants[0][1]
        if not selected_language:
            selected_language = _clean_scalar(verse.get("lang"))

        line_blocks: list[str] = []
        for lines_element in _xml_children(verse, "lines"):
            block = _openlyrics_visible_text(lines_element)
            if not block:
                continue
            try:
                repeat = max(
                    1,
                    int(_clean_scalar(lines_element.get("repeat")) or "1"),
                )
            except ValueError:
                repeat = 1
            line_blocks.extend([block] * repeat)

        lyric_text = "\n".join(line_blocks).strip()
        if not lyric_text:
            continue

        label, section_type = _openlyrics_section_label(
            _clean_scalar(verse.get("name"))
        )
        section_by_name[key] = {
            "label": label,
            "section_type": section_type,
            "text": lyric_text,
        }

    if not section_by_name:
        raise ValueError("OpenLyrics song has no visible lyric sections.")

    verse_order = _xml_text(_xml_child(properties, "verseOrder"))
    sections: list[dict] = []
    referenced: set[str] = set()
    if verse_order:
        for token in verse_order.split():
            key = token.casefold()
            section = section_by_name.get(key)
            if section is not None:
                sections.append(dict(section))
                referenced.add(key)

    for key in ordered_names:
        section = section_by_name.get(key)
        if section is not None and (
            not verse_order or key not in referenced
        ):
            sections.append(dict(section))

    normalized_copyright = " ".join(
        copyright_text.casefold().split()
    ).rstrip(".")
    rights_status = (
        "public-domain"
        if normalized_copyright in {"public domain", "public-domain"}
        else "unknown"
    )

    primary_reference = (
        songbook_refs[0]
        if songbook_refs
        else {"hymnal": "", "number": ""}
    )
    return {
        "title": title_values[0],
        "alternate_title": (
            title_values[1] if len(title_values) > 1 else ""
        ),
        "author": _openlyrics_join_unique(lyric_authors),
        "composer": _openlyrics_join_unique(composers),
        "tune": "",
        "language": _openlyrics_language(selected_language) or "English",
        "rights_status": rights_status,
        "source": "",
        "attribution": _openlyrics_join_unique(
            attribution_parts,
            "\n",
        ),
        "tags": _openlyrics_join_unique(tag_parts, ", "),
        "hymnal": primary_reference["hymnal"],
        "number": primary_reference["number"],
        "number_references": songbook_refs,
        "sections": sections,
    }


def parse_hymn_file(path: Path, *, import_aliases: dict | None = None) -> dict:
    """Parse a supported external Hymn file into the normalized CRS record."""

    source = Path(path)
    suffix = source.suffix.casefold()
    if suffix in {".md", ".txt"}:
        return parse_hymn_text(source.read_text(encoding="utf-8"), import_aliases=import_aliases)
    if suffix == ".xml":
        return parse_openlyrics_xml(source.read_bytes())
    raise ValueError(
        f"Unsupported hymn file format: {suffix or '(none)'}"
    )

def parse_hymn_markdown(text: str, *, import_aliases: dict | None = None) -> dict:
    """Compatibility name used by existing UI code."""
    return parse_hymn_text(text, import_aliases=import_aliases)


def section_type_from_label(label: str, *, import_aliases: dict | None = None) -> str:
    normalized = " ".join(unicodedata.normalize("NFC", _clean_scalar(label)).casefold().split())
    defaults = {name: name for name in ("verse", "chorus", "refrain", "bridge", "intro", "ending")}
    # Preserve established English heading recognition.
    for name in defaults:
        if normalized.startswith(name):
            return name
    aliases = _import_alias_map(defaults, import_aliases, "sections")
    for alias in sorted(aliases, key=len, reverse=True):
        if not normalized.startswith(alias):
            continue
        suffix = normalized[len(alias):]
        # Accept Verse1 / Куплет1 as well as spaced numbering, without treating
        # a longer unrelated word such as "choruslike" as a standard heading.
        if not suffix or suffix[0].isspace() or suffix[0].isdigit() or suffix[0] in ".:-–—(":
            return aliases[alias]
    return "custom"


def export_hymn_text(hymn: dict) -> str:
    """Export one hymn in the canonical human-editable CRS text format."""
    rows = [
        ("Title", hymn.get("title")),
        ("Alternate Title", hymn.get("alternate_title")),
        ("Author", hymn.get("author")),
        ("Composer", hymn.get("composer")),
        ("Tune", hymn.get("tune")),
        ("Language", hymn.get("language") or "English"),
        ("Rights", hymn.get("rights_status") or "unknown"),
        ("Source", hymn.get("source")),
        ("Attribution", hymn.get("attribution")),
        ("Tags", hymn.get("tags")),
        ("Hymnal", hymn.get("hymnal")),
        ("Number", hymn.get("number")),
    ]
    lines: list[str] = []
    for label, value in rows:
        clean = _clean_scalar(value)
        if label in {"Title", "Language", "Rights"} or clean:
            lines.append(f"{label}: {clean}")
    lines.append("")
    for section in hymn.get("sections", []):
        label = _clean_scalar(section.get("label")) or "Section"
        text = str(section.get("text", "") or "").replace("\r\n", "\n").replace("\r", "\n")
        escaped = "\n".join(f"\\{line}" if line.startswith("#") else line for line in text.split("\n"))
        lines.extend([f"# {label}", "", escaped, ""])
    return "\n".join(lines).rstrip() + "\n"


def export_hymn_markdown(hymn: dict) -> str:
    """Compatibility name used by existing UI code."""
    return export_hymn_text(hymn)


class HymnDatabase:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def connect(self) -> sqlite3.Connection:
        """Return a caller-owned connection; transaction exit alone does not close it."""
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("hymn_search_text", 1, _search_text)
        return connection

    def _initialize(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS hymns (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    alternate_title TEXT NOT NULL DEFAULT '',
                    author TEXT NOT NULL DEFAULT '',
                    composer TEXT NOT NULL DEFAULT '',
                    tune TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'English',
                    rights_status TEXT NOT NULL DEFAULT 'unknown',
                    source TEXT NOT NULL DEFAULT '',
                    attribution TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hymn_numbers (
                    id INTEGER PRIMARY KEY,
                    hymn_id INTEGER NOT NULL,
                    hymnal TEXT NOT NULL DEFAULT '',
                    number TEXT NOT NULL,
                    UNIQUE(hymn_id, hymnal, number),
                    FOREIGN KEY(hymn_id) REFERENCES hymns(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS hymn_sections (
                    id INTEGER PRIMARY KEY,
                    hymn_id INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    section_type TEXT NOT NULL DEFAULT 'custom',
                    label TEXT NOT NULL,
                    text TEXT NOT NULL,
                    FOREIGN KEY(hymn_id) REFERENCES hymns(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_hymns_title ON hymns(title);
                CREATE INDEX IF NOT EXISTS idx_hymn_numbers_number ON hymn_numbers(number);
                CREATE INDEX IF NOT EXISTS idx_hymn_sections_hymn ON hymn_sections(hymn_id, position);
                """
            )

    def save(self, hymn: dict, hymn_id: int | None = None) -> int:
        title = _clean_scalar(hymn.get("title"))
        sections = list(hymn.get("sections") or [])
        if not title:
            raise ValueError("A hymn title is required.")
        if not sections:
            raise ValueError("Add at least one lyric section.")
        for section in sections:
            if not _clean_scalar(section.get("label")) or not _clean_scalar(section.get("text")):
                raise ValueError("Each hymn section needs a heading and lyrics.")

        timestamp = _now()
        values = (
            title,
            _clean_scalar(hymn.get("alternate_title")),
            _clean_scalar(hymn.get("author")),
            _clean_scalar(hymn.get("composer")),
            _clean_scalar(hymn.get("tune")),
            _clean_scalar(hymn.get("language")) or "English",
            _clean_scalar(hymn.get("rights_status")) or "unknown",
            _clean_scalar(hymn.get("source")),
            _clean_scalar(hymn.get("attribution")),
            _clean_scalar(hymn.get("tags")),
        )
        with closing(self.connect()) as db, db:
            if hymn_id is None:
                cursor = db.execute(
                    """INSERT INTO hymns
                       (title, alternate_title, author, composer, tune, language,
                        rights_status, source, attribution, tags, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (*values, timestamp, timestamp),
                )
                hymn_id = int(cursor.lastrowid)
            else:
                existing = db.execute("SELECT id FROM hymns WHERE id = ?", (int(hymn_id),)).fetchone()
                if not existing:
                    raise KeyError(f"Unknown hymn id: {hymn_id}")
                db.execute(
                    """UPDATE hymns SET
                       title=?, alternate_title=?, author=?, composer=?, tune=?,
                       language=?, rights_status=?, source=?, attribution=?, tags=?,
                       updated_at=? WHERE id=?""",
                    (*values, timestamp, int(hymn_id)),
                )
                db.execute("DELETE FROM hymn_numbers WHERE hymn_id = ?", (int(hymn_id),))
                db.execute("DELETE FROM hymn_sections WHERE hymn_id = ?", (int(hymn_id),))

            hymnal = _clean_scalar(hymn.get("hymnal"))
            number = _clean_scalar(hymn.get("number"))
            if hymnal or number:
                db.execute(
                    "INSERT INTO hymn_numbers (hymn_id, hymnal, number) VALUES (?, ?, ?)",
                    (int(hymn_id), hymnal, number),
                )
            for position, section in enumerate(sections):
                label = _clean_scalar(section.get("label"))
                db.execute(
                    """INSERT INTO hymn_sections
                       (hymn_id, position, section_type, label, text)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        int(hymn_id),
                        position,
                        _clean_scalar(section.get("section_type")) or section_type_from_label(label),
                        label,
                        _clean_scalar(section.get("text")),
                    ),
                )
        return int(hymn_id)

    def get(self, hymn_id: int) -> dict | None:
        with closing(self.connect()) as db, db:
            hymn = db.execute("SELECT * FROM hymns WHERE id = ?", (int(hymn_id),)).fetchone()
            if not hymn:
                return None
            number = db.execute(
                "SELECT hymnal, number FROM hymn_numbers WHERE hymn_id = ? ORDER BY id LIMIT 1",
                (int(hymn_id),),
            ).fetchone()
            sections = db.execute(
                """SELECT id, position, section_type, label, text
                   FROM hymn_sections WHERE hymn_id = ? ORDER BY position, id""",
                (int(hymn_id),),
            ).fetchall()
        result = dict(hymn)
        result["hymnal"] = str(number["hymnal"]) if number else ""
        result["number"] = str(number["number"]) if number else ""
        result["sections"] = [dict(section) for section in sections]
        return result

    def search(
        self,
        query: str = "",
        *,
        sort_key: str = "title",
        descending: bool = False,
    ) -> list[dict]:
        term = _search_text(query)
        with closing(self.connect()) as db, db:
            if term:
                rows = db.execute(
                    """SELECT DISTINCT h.*,
                              COALESCE((SELECT hn.number FROM hymn_numbers hn
                                        WHERE hn.hymn_id=h.id ORDER BY hn.id LIMIT 1), '') AS number,
                              COALESCE((SELECT hn.hymnal FROM hymn_numbers hn
                                        WHERE hn.hymn_id=h.id ORDER BY hn.id LIMIT 1), '') AS hymnal,
                              COALESCE((SELECT hs.text FROM hymn_sections hs
                                        WHERE hs.hymn_id=h.id
                                        ORDER BY hs.position, hs.id LIMIT 1), '') AS first_section_text
                       FROM hymns h
                       LEFT JOIN hymn_numbers n ON n.hymn_id = h.id
                       LEFT JOIN hymn_sections s ON s.hymn_id = h.id
                       WHERE instr(hymn_search_text(h.title), ?) > 0
                          OR instr(hymn_search_text(h.alternate_title), ?) > 0
                          OR instr(hymn_search_text(h.author), ?) > 0
                          OR instr(hymn_search_text(h.composer), ?) > 0
                          OR instr(hymn_search_text(h.tune), ?) > 0
                          OR instr(hymn_search_text(h.tags), ?) > 0
                          OR instr(hymn_search_text(n.number), ?) > 0
                          OR instr(hymn_search_text(n.hymnal), ?) > 0
                          OR instr(hymn_search_text(s.text), ?) > 0
                       ORDER BY h.title COLLATE NOCASE""",
                    (term,) * 9,
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT h.*,
                              COALESCE((SELECT hn.number FROM hymn_numbers hn
                                        WHERE hn.hymn_id=h.id ORDER BY hn.id LIMIT 1), '') AS number,
                              COALESCE((SELECT hn.hymnal FROM hymn_numbers hn
                                        WHERE hn.hymn_id=h.id ORDER BY hn.id LIMIT 1), '') AS hymnal,
                              COALESCE((SELECT hs.text FROM hymn_sections hs
                                        WHERE hs.hymn_id=h.id
                                        ORDER BY hs.position, hs.id LIMIT 1), '') AS first_section_text
                       FROM hymns h ORDER BY h.title COLLATE NOCASE"""
                ).fetchall()

        hymns = [dict(row) for row in rows]
        for hymn in hymns:
            first_section = str(hymn.pop("first_section_text", "") or "")
            hymn["first_line"] = next(
                (
                    line.strip()
                    for line in first_section.splitlines()
                    if line.strip()
                ),
                "",
            )
        return _sort_hymn_rows(hymns, sort_key, bool(descending))

    def preview_hymn(
        self, preferred_languages: Iterable[str] = (), section_limit: int = 5, *, section_score=None
    ) -> dict | None:
        """Return a real hymn suitable for the Appearance preview.

        Prefer the first alphabetic hymn with at least three lyric sections in
        one of the requested languages.  Fall back to the first multi-section
        hymn, then to the first hymn with any lyric section. An optional
        ``section_score(text)`` selects one section with the greatest measured
        height in the first available preferred language.
        """
        try:
            limit = max(1, min(12, int(section_limit)))
        except (TypeError, ValueError):
            limit = 5
        preferred: list[str] = []
        seen_languages: set[str] = set()
        for value in preferred_languages:
            normalized = _clean_scalar(value).casefold()
            if normalized and normalized not in seen_languages:
                seen_languages.add(normalized)
                preferred.append(normalized)
        with closing(self.connect()) as db, db:
            candidates = list(
                db.execute(
                    """SELECT h.id, h.language, COUNT(s.id) AS section_count
                       FROM hymns h
                       JOIN hymn_sections s ON s.hymn_id = h.id
                       WHERE trim(s.text) <> ''
                       GROUP BY h.id
                       ORDER BY h.title COLLATE NOCASE, h.id"""
                )
            )
        if not candidates:
            return None

        def choose(minimum_sections: int, language: str = "") -> int | None:
            for row in candidates:
                if int(row["section_count"] or 0) < minimum_sections:
                    continue
                if language and str(row["language"] or "").strip().casefold() != language:
                    continue
                return int(row["id"])
            return None

        if section_score is not None:
            # Compare all sections in the first available preferred language.
            # The scorer accounts for wrapping at the chosen preview width.
            pool = candidates
            for language in preferred:
                matching = [row for row in candidates if str(row["language"] or "").strip().casefold() == language]
                if matching:
                    pool = matching
                    break
            ids = {int(row["id"]) for row in pool}
            with closing(self.connect()) as db, db:
                sections = list(db.execute("SELECT hymn_id, position, text FROM hymn_sections WHERE trim(text) <> '' ORDER BY hymn_id, position"))
            eligible = [row for row in sections if int(row["hymn_id"]) in ids]
            if not eligible:
                return None
            longest = max(eligible, key=lambda row: section_score(str(row["text"])))
            hymn = self.get(int(longest["hymn_id"]))
            if hymn is None:
                return None
            hymn["sections"] = [dict(section) for section in hymn.get("sections", [])
                                if int(section["position"]) == int(longest["position"])]
            return hymn

        hymn_id = None
        # Respect preference order: application language aliases are supplied
        # first, with the Default Bible language as a later fallback.
        for language in preferred:
            hymn_id = choose(3, language)
            if hymn_id is not None:
                break
        if hymn_id is None:
            for language in preferred:
                hymn_id = choose(1, language)
                if hymn_id is not None:
                    break
        hymn_id = hymn_id or choose(3) or choose(1)
        if hymn_id is None:
            return None
        hymn = self.get(hymn_id)
        if not hymn:
            return None
        hymn["sections"] = [
            dict(section) for section in list(hymn.get("sections") or [])[:limit]
        ]
        return hymn

    def delete(self, hymn_id: int) -> None:
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM hymns WHERE id = ?", (int(hymn_id),))

    def find_identity_match(self, hymn: dict) -> int | None:
        """Return an installed Hymn with the same canonical semantic identity."""

        target = hymn_identity_fingerprint(hymn)
        with closing(self.connect()) as db, db:
            hymn_ids = [
                int(row["id"])
                for row in db.execute("SELECT id FROM hymns ORDER BY id").fetchall()
            ]
        for hymn_id in hymn_ids:
            existing = self.get(hymn_id)
            if not existing:
                continue
            try:
                if hymn_identity_fingerprint(existing) == target:
                    return hymn_id
            except (TypeError, ValueError):
                continue
        return None

    def _number_references(
        self,
        hymn: dict,
    ) -> list[tuple[str, str]]:
        """Return unique collection/page references carried by a Hymn."""

        references: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()

        def add(hymnal: object, number: object) -> None:
            pair = (_clean_scalar(hymnal), _clean_scalar(number))
            if pair == ("", "") or pair in seen:
                return
            seen.add(pair)
            references.append(pair)

        add(hymn.get("hymnal"), hymn.get("number"))
        for raw in list(hymn.get("number_references") or []):
            if isinstance(raw, dict):
                add(raw.get("hymnal"), raw.get("number"))
            elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
                add(raw[0], raw[1])
        return references

    def _add_number_references(
        self,
        hymn_id: int,
        hymn: dict,
    ) -> None:
        """Preserve every collection/page reference carried by a Hymn."""

        references = self._number_references(hymn)
        if not references:
            return
        with closing(self.connect()) as db, db:
            db.executemany(
                """INSERT OR IGNORE INTO hymn_numbers
                   (hymn_id, hymnal, number)
                   VALUES (?, ?, ?)""",
                [
                    (int(hymn_id), hymnal, number)
                    for hymnal, number in references
                ],
            )

    def _add_number_reference(self, hymn_id: int, hymn: dict) -> None:
        """Compatibility wrapper for the original single-reference path."""

        self._add_number_references(hymn_id, hymn)

    def import_record_deduplicated(
        self,
        hymn: dict,
    ) -> tuple[int, bool]:
        """Install one normalized Hymn record, reusing exact semantic matches."""

        existing_id = self.find_identity_match(hymn)
        if existing_id is not None:
            self._add_number_references(existing_id, hymn)
            return existing_id, False

        hymn_id = self.save(hymn)
        self._add_number_references(hymn_id, hymn)
        return hymn_id, True

    def import_file_deduplicated(
        self,
        path: Path,
        *,
        import_aliases: dict | None = None,
    ) -> tuple[int, bool]:
        """Import a supported Hymn file, reusing exact semantic matches."""

        return self.import_record_deduplicated(parse_hymn_file(Path(path), import_aliases=import_aliases))

    def list_hymnals(self) -> list[str]:
        """Return the distinct named Hymnal collections in this library."""
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT DISTINCT hymnal
                   FROM hymn_numbers
                   WHERE trim(hymnal) <> ''
                   ORDER BY hymnal COLLATE NOCASE, hymnal"""
            ).fetchall()
        return [str(row["hymnal"]) for row in rows]


    def hymn_ids_without_hymnal(self) -> set[int]:
        """Return hymns without any named primary or secondary collection."""
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT h.id FROM hymns AS h
                   WHERE NOT EXISTS (
                         SELECT 1 FROM hymn_numbers AS n
                         WHERE n.hymn_id = h.id AND trim(n.hymnal) <> ''
                     )"""
            ).fetchall()
        return {int(row["id"]) for row in rows}

    def hymn_ids_for_hymnals(
        self,
        hymnals: Iterable[str],
    ) -> set[int]:
        """Return selected memberships; an empty name selects No Hymnal."""

        hymnals = list(hymnals)
        unnamed_ids = (self.hymn_ids_without_hymnal()
                       if any(not str(value or "").strip() for value in hymnals)
                       else set())

        selected = {
            str(value or "").strip()
            for value in hymnals
            if str(value or "").strip()
        }
        if not selected:
            return unnamed_ids

        placeholders = ", ".join(
            "?" for _value in selected
        )

        with closing(self.connect()) as db, db:
            rows = db.execute(
                f"""SELECT DISTINCT hymn_id
                    FROM hymn_numbers
                    WHERE hymnal COLLATE NOCASE
                          IN ({placeholders})""",
                tuple(
                    sorted(
                        selected,
                        key=str.casefold,
                    )
                ),
            ).fetchall()

        return {int(row["hymn_id"]) for row in rows} | unnamed_ids

    def hymns_for_hymnal(self, hymnal: str) -> list[dict]:
        """Return each reference in one Hymnal using that collection's number."""
        selected = _clean_scalar(hymnal)
        if not selected:
            return []

        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT hymn_id, hymnal, number, id
                   FROM hymn_numbers
                   WHERE hymnal = ?
                   ORDER BY id""",
                (selected,),
            ).fetchall()

        records: list[dict] = []
        for row in rows:
            hymn = self.get(int(row["hymn_id"]))
            if not hymn:
                continue
            hymn["hymnal"] = str(row["hymnal"])
            hymn["number"] = str(row["number"])
            hymn["_hymnal_reference_id"] = int(row["id"])
            records.append(hymn)

        records.sort(
            key=lambda hymn: (
                0 if _clean_scalar(hymn.get("number")) else 1,
                _natural_sort_key(hymn.get("number")),
                _search_text(hymn.get("title")),
                int(hymn.get("_hymnal_reference_id", 0)),
            )
        )
        return records

    @staticmethod
    def _split_hymnal_label(hymnal: str) -> tuple[str, str]:
        """Split a conventional 'Title (Edition)' collection label for export."""

        selected = _clean_scalar(hymnal)
        match = re.fullmatch(r"(.+?)\s+\(([^()]+)\)", selected)
        if match:
            return match.group(1).strip(), match.group(2).strip()
        return selected, ""

    @staticmethod
    def _common_hymnal_value(hymns: list[dict], field: str) -> str:
        """Return one shared non-empty value, otherwise an empty package default."""

        values = [_clean_scalar(hymn.get(field)) for hymn in hymns]
        if not values or any(not value for value in values):
            return ""
        first = values[0]
        return first if all(value.casefold() == first.casefold() for value in values) else ""

    @classmethod
    def _hymnal_manifest_text(cls, hymnal: str, hymns: list[dict]) -> str:
        title, edition = cls._split_hymnal_label(hymnal)
        rows = [
            ("Format", "Chi Rho Studio Hymnal"),
            ("Version", "1"),
            ("Title", title),
            ("Edition", edition),
            ("Publisher", ""),
            ("Language", cls._common_hymnal_value(hymns, "language") or "Multiple"),
            ("Rights", cls._common_hymnal_value(hymns, "rights_status")),
            ("Source", cls._common_hymnal_value(hymns, "source")),
            ("Description", ""),
        ]
        return "\n".join(f"{label}: {value}" for label, value in rows) + "\n"

    @staticmethod
    def _bulk_hymn_text(hymn: dict) -> str:
        """Export one Hymn inside a CRS Hymnal package.

        Hymnal identity lives in hymnal.md. The member carries only its Page
        reference plus normal Hymn metadata and lyrics.
        """

        rows = [
            ("Title", hymn.get("title")),
            ("Alternate Title", hymn.get("alternate_title")),
            ("Author", hymn.get("author")),
            ("Composer", hymn.get("composer")),
            ("Tune", hymn.get("tune")),
            ("Language", hymn.get("language") or "English"),
            ("Rights", hymn.get("rights_status") or "unknown"),
            ("Source", hymn.get("source")),
            ("Attribution", hymn.get("attribution")),
            ("Tags", hymn.get("tags")),
            ("Hymn Number", hymn.get("number")),
        ]
        lines: list[str] = []
        for label, value in rows:
            clean = _clean_scalar(value)
            if label in {"Title", "Language", "Rights", "Hymn Number"} or clean:
                lines.append(f"{label}: {clean}")
        lines.append("")
        for section in hymn.get("sections", []):
            label = _clean_scalar(section.get("label")) or "Section"
            text = (
                str(section.get("text", "") or "")
                .replace("\r\n", "\n")
                .replace("\r", "\n")
            )
            escaped = "\n".join(
                f"\\{line}" if line.startswith("#") else line
                for line in text.split("\n")
            )
            lines.extend([f"# {label}", "", escaped, ""])
        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _parse_hymnal_manifest(text: str, *, import_aliases: dict | None = None) -> dict[str, str]:
        """Parse and validate root hymnal.md metadata."""

        aliases = {
            "format": "format",
            "version": "version",
            "title": "title",
            "edition": "edition",
            "publisher": "publisher",
            "language": "language",
            "rights": "rights",
            "source": "source",
            "description": "description",
        }
        if isinstance(import_aliases, dict) and isinstance(import_aliases.get("metadata"), dict):
            import_aliases = dict(import_aliases)
            metadata_aliases = dict(import_aliases["metadata"])
            metadata_aliases["rights"] = metadata_aliases.get("rights_status", [])
            import_aliases["metadata"] = metadata_aliases
        aliases = _import_alias_map(aliases, import_aliases, "metadata")
        metadata: dict[str, str] = {}
        for raw in str(text).replace("\r\n", "\n").replace("\r", "\n").splitlines():
            line = raw.strip()
            if not line or ":" not in line:
                continue
            key, value = line.split(":", 1)
            normalized = " ".join(key.lstrip("\ufeff").strip().casefold().split())
            canonical = aliases.get(normalized)
            if canonical:
                metadata[canonical] = value.strip()

        title = _clean_scalar(metadata.get("title"))
        if not title:
            raise ValueError("Hymnal package Title is required.")

        package_format = _clean_scalar(metadata.get("format"))
        if package_format and package_format.casefold() != "chi rho studio hymnal":
            raise ValueError(f"Unsupported Hymnal package Format: {package_format}")

        version = _clean_scalar(metadata.get("version"))
        if version and version != "1":
            raise ValueError(f"Unsupported Hymnal package Version: {version}")

        if not _clean_scalar(metadata.get("language")):
            raise ValueError(
                "Hymnal manifest requires a non-empty Language."
            )

        return metadata

    @staticmethod
    def _bulk_hymn_header(text: str, *, import_aliases: dict | None = None) -> tuple[dict[str, str], set[str]]:
        """Return explicit pre-lyric metadata and raw field names."""

        aliases = _import_alias_map(_HYMN_METADATA_ALIASES, import_aliases, "metadata")
        metadata: dict[str, str] = {}
        raw_keys: set[str] = set()
        for raw in str(text).replace("\r\n", "\n").replace("\r", "\n").splitlines():
            if SECTION_REPEAT_RE.match(raw) or SECTION_HEADING_RE.match(raw):
                break
            line = raw.strip()
            if not line or ":" not in line:
                continue
            key, value = line.split(":", 1)
            normalized = " ".join(key.lstrip("\ufeff").strip().casefold().split())
            raw_keys.add(normalized)
            alias = aliases.get(normalized)
            if alias:
                metadata[alias] = value.strip()
        return metadata, raw_keys

    @staticmethod
    def _hymnal_collection_label(manifest: dict[str, str]) -> str:
        title = _clean_scalar(manifest.get("title"))
        edition = _clean_scalar(manifest.get("edition"))
        if edition and edition.casefold() not in title.casefold():
            return f"{title} ({edition})"
        return title

    def export_hymnal_zip(self, hymnal: str, path: Path) -> int:
        """Export one complete Hymnal using the CRS Hymnal package format."""

        selected = _clean_scalar(hymnal)
        hymns = self.hymns_for_hymnal(selected)
        if not hymns:
            raise ValueError(f"No Hymns found for Hymnal: {selected}")

        for hymn in hymns:
            if not _clean_scalar(hymn.get("number")):
                raise ValueError(
                    f"Hymn has no Page in {selected}: "
                    f"{_clean_scalar(hymn.get('title')) or 'Untitled Hymn'}"
                )

        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        width = max(4, len(str(len(hymns))))

        with zipfile.ZipFile(
            destination,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            archive.writestr(
                "hymnal.md",
                self._hymnal_manifest_text(selected, hymns).encode("utf-8"),
            )
            for index, hymn in enumerate(hymns, start=1):
                archive.writestr(
                    f"hymns/{index:0{width}d}.md",
                    self._bulk_hymn_text(hymn).encode("utf-8"),
                )
        return len(hymns)

    def import_hymnal_zip(
        self,
        path: Path,
        *,
        include_warnings: bool = False,
        import_aliases: dict | None = None,
    ) -> (
        tuple[list[int], list[int], list[str]]
        | tuple[list[int], list[int], list[str], list[str]]
    ):
        """Import a CRS Hymnal package without extracting it to disk.

        Returns (imported_ids, reused_ids, failures). A malformed Hymn member
        is reported and skipped without aborting the rest of the package.
        """

        imported: list[int] = []
        reused: list[int] = []
        failures: list[str] = []
        warnings: list[str] = []
        source = Path(path)

        try:
            archive = zipfile.ZipFile(source, "r")
        except (OSError, zipfile.BadZipFile) as error:
            raise ValueError(f"Invalid Hymnal archive: {error}") from error

        with archive:
            names = archive.namelist()
            normalized_names = {
                name: name.replace("\\", "/").lstrip("/")
                for name in names
            }

            # Canonical CRS packages put hymnal.md at the ZIP root. For
            # hand-built packages, also accept one harmless wrapper directory
            # created when a user zips the containing folder.
            manifest_candidates = [
                (name, normalized)
                for name, normalized in normalized_names.items()
                if normalized.casefold() == "hymnal.md"
                or (
                    normalized.count("/") == 1
                    and normalized.casefold().endswith("/hymnal.md")
                )
            ]
            if len(manifest_candidates) != 1:
                raise ValueError(
                    "Hymnal archive needs exactly one hymnal.md "
                    "at the root or inside one wrapper folder."
                )

            manifest_name, normalized_manifest = manifest_candidates[0]
            package_prefix = normalized_manifest[:-len("hymnal.md")]

            try:
                manifest_text = archive.read(manifest_name).decode("utf-8-sig")
            except (KeyError, UnicodeError) as error:
                raise ValueError(f"Could not read hymnal.md: {error}") from error

            manifest = self._parse_hymnal_manifest(manifest_text, import_aliases=import_aliases)
            collection = self._hymnal_collection_label(manifest)

            members: list[str] = []
            hymn_prefix = f"{package_prefix}hymns/"
            for name, normalized in normalized_names.items():
                lowered = normalized.casefold()
                if (
                    lowered.startswith(hymn_prefix.casefold())
                    and not normalized.endswith("/")
                    and lowered.endswith((".md", ".txt"))
                ):
                    members.append(name)

            if not members:
                raise ValueError(
                    "Hymnal archive contains no .md/.txt Hymn files "
                    "under hymns/."
                )

            members.sort(key=_natural_sort_key)
            for member in members:
                display_name = member.replace("\\", "/")
                try:
                    text = archive.read(member).decode("utf-8-sig")
                    header, raw_keys = self._bulk_hymn_header(text, import_aliases=import_aliases)
                    prepared_text, member_warnings = (
                        prepare_hymn_text_for_import(text)
                    )
                    warning_title = (
                        _clean_scalar(header.get("title"))
                        or Path(display_name).name
                    )

                    # Export writes Hymn Number:, but hand-built imports may use any
                    # supported CRS number alias (Hymn Number, Page, Number, Page Number).
                    # A per-Hymn Hymnal field is harmless legacy/self-contained
                    # metadata; the package manifest remains authoritative.
                    page = _clean_scalar(header.get("number"))
                    if not page:
                        raise ValueError(
                            "Bulk Hymn file requires a non-empty "
                            "Hymn Number:/Page:/Number:/Page Number:."
                        )

                    parsed = parse_hymn_text(prepared_text, import_aliases=import_aliases)
                    if not _clean_scalar(parsed.get("title")):
                        raise ValueError("A hymn title is required.")
                    sections = [
                        section
                        for section in list(parsed.get("sections") or [])
                        if _clean_scalar(section.get("text"))
                    ]
                    if not sections:
                        raise ValueError("Add at least one non-empty lyric section.")

                    parsed["hymnal"] = collection
                    parsed["number"] = page
                    parsed["sections"] = sections

                    # Package defaults fill omitted OR blank per-Hymn values.
                    if (
                        not _clean_scalar(header.get("language"))
                        and _clean_scalar(manifest.get("language"))
                    ):
                        parsed["language"] = _clean_scalar(manifest.get("language"))
                    if (
                        not _clean_scalar(header.get("rights_status"))
                        and _clean_scalar(manifest.get("rights"))
                    ):
                        parsed["rights_status"] = _clean_scalar(manifest.get("rights"))
                    if (
                        not _clean_scalar(header.get("source"))
                        and _clean_scalar(manifest.get("source"))
                    ):
                        parsed["source"] = _clean_scalar(manifest.get("source"))

                    hymn_id, created = self.import_record_deduplicated(parsed)
                    (imported if created else reused).append(hymn_id)
                    warnings.extend(
                        f"{warning_title}: {warning}"
                        for warning in member_warnings
                    )
                except (
                    KeyError,
                    UnicodeError,
                    ValueError,
                    sqlite3.Error,
                ) as error:
                    failures.append(f"{display_name}: {error}")

        if include_warnings:
            return imported, reused, failures, warnings
        return imported, reused, failures

    def import_text(self, path: Path, *, import_aliases: dict | None = None) -> int:
        parsed = parse_hymn_text(Path(path).read_text(encoding="utf-8"), import_aliases=import_aliases)
        return self.save(parsed)

    def export_text(self, hymn_id: int, path: Path) -> None:
        hymn = self.get(hymn_id)
        if not hymn:
            raise KeyError(f"Unknown hymn id: {hymn_id}")
        Path(path).write_text(export_hymn_text(hymn), encoding="utf-8")

    def import_many_text(self, paths: Iterable[Path]) -> list[int]:
        return [self.import_text(path) for path in paths]

    def import_markdown(self, path: Path, *, import_aliases: dict | None = None) -> int:
        return self.import_text(path, import_aliases=import_aliases)

    def export_markdown(self, hymn_id: int, path: Path) -> None:
        self.export_text(hymn_id, path)

    def import_many_markdown(self, paths: Iterable[Path]) -> list[int]:
        return self.import_many_text(paths)
