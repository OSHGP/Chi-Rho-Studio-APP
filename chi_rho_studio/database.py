from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import sqlite3
from contextlib import closing
from itertools import zip_longest
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from . import __version__
from .bible_schema import (
    BibleSchemaError, VERSE_SCHEMA_VERSION, create_verse_indexes,
    create_verse_table, migrate_verses,
)
from .bible_messages import BibleMessage
from .download import download_to
from .download_messages import DownloadValidationError
from .bible_alignment import overlaps
from .bible_selection import (
    SIMPLE_SOURCE_VERSE, SOURCE_VERSE_LABEL, resolve_selection,
    verse_choice, verse_coverage, verse_identity, verse_index,
)
from .reference_parser import (
    PassageRange, ReferenceParseError, parse_verse_selection, saved_verse_selection,
)
from .book_data import (
    BOOK_ALIASES,
    BOOK_CODE_TO_NAME,
    BOOK_NAME_TO_CODE,
    BOOK_ORDER,
    OLD_TESTAMENT_BOOK_CODES,
    NEW_TESTAMENT_BOOK_CODES,
)


def _normalize_translation_identity(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(character for character in text if character.isalnum())


def package_sha256(path: Path) -> str:
    source = Path(path)
    if not source.is_file():
        return ""
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()

PARAGRAPH_MARKERS = {
    "p", "m", "pi", "pi1", "pi2", "pi3", "q", "q1", "q2", "q3", "q4",
    "qr", "qc", "qa", "li", "li1", "li2", "li3", "b", "nb",
}

_NUMBERING_MARKERS = {"ca", "cp", "va", "vp"}


_BibleLocation = str | tuple[str, str, int]


def _location_message(location: _BibleLocation) -> str:
    if isinstance(location, str):
        return location
    kind, source, number = location
    if kind == "line":
        return BibleMessage("bible_import_location.line", "{source}:{line}", source=source, line=number)
    if kind == "verse_element":
        return BibleMessage(
            "bible_import_location.verse_element", "{source}, verse element {element}",
            source=source, element=number,
        )
    return BibleMessage(
        "bible_import_location.stored_row", "{abbreviation} row {position}",
        abbreviation=source, position=number,
    )


def _verse_anchor(label: str, location: _BibleLocation, *, bridges: bool = True) -> int:
    grammar = SOURCE_VERSE_LABEL if bridges else SIMPLE_SOURCE_VERSE
    try:
        if label.isascii() and label.isdecimal():
            anchor = int(label)
            if anchor <= 2**63 - 1:
                return anchor
            raise ValueError
        if not grammar.fullmatch(label):
            raise ValueError
        anchor = None
        for span in label.split(","):
            terms = []
            for term in span.split("-"):
                number = term.rstrip("abcdefghijklmnopqrstuvwxyz")
                terms.append((int(number), term[len(number):]))
            if terms[-1] < terms[0] or terms[-1][0] > 2**63 - 1:
                raise ValueError
            if anchor is None:
                anchor = terms[0][0]
        return anchor
    except ValueError as error:
        raise DownloadValidationError(
            "Invalid Bible verse label {label} at {location}.",
            label=repr(label), location=_location_message(location),
        ) from error


def _record_verse(seen: dict, book: str, chapter: int, label: str, location: _BibleLocation) -> None:
    key = (book, chapter, label)
    if key in seen:
        raise DownloadValidationError(
            "Repeated Bible verse {book} {chapter}:{label} at {first} and {second}.",
            book=book, chapter=chapter, label=label,
            first=_location_message(seen[key]), second=_location_message(location),
        )
    seen[key] = location


def _chapter_number(token: str, location: _BibleLocation) -> int:
    try:
        if token.isascii() and token.isdecimal():
            number = int(token)
            if number <= 2**63 - 1:
                return number
    except ValueError:
        pass
    raise DownloadValidationError(
        "Invalid Bible chapter {chapter} at {location}.",
        chapter=repr(token), location=_location_message(location),
    )


def _without_usfm_numbering(text: str, location: _BibleLocation) -> str:
    cleaned = re.sub(r"\\(va|vp)\s.*?\\\1\*", " ", text)
    if re.search(r"\\(?:va|vp)(?=\s|\*|$)", cleaned):
        raise DownloadValidationError(
            "Unclosed Bible numbering marker at {location}.", location=_location_message(location),
        )
    return cleaned


def _fingerprint_fields(book_code, book_order, chapter, verse, label, text) -> list:
    return [
        str(book_code or "").strip().upper(),
        int(book_order), int(chapter), int(verse),
        unicodedata.normalize("NFC", str(label or "")),
        unicodedata.normalize("NFC", str(text or "")),
    ]


def bible_content_fingerprint(ordered_fields: Iterable[tuple]) -> str:
    """Hash ordered identities and text without depending on SQLite row IDs.

    Each input record carries book code, book order, chapter, anchor, label,
    and text. The two domains and literal backslash-n separators are retained.
    """
    canonical = hashlib.sha256(b"chi-rho-studio:bible-content:v1\\n")
    source_order = hashlib.sha256(b"chi-rho-studio:bible-content:v2\\n")
    previous = None
    v1_order = True
    for fields in ordered_fields:
        key = (fields[1], fields[0], fields[2], fields[3])
        if previous is not None and key < previous:
            v1_order = False
        previous = key
        encoded = (json.dumps(_fingerprint_fields(*fields), ensure_ascii=False,
                              separators=(",", ":")) + "\\n").encode("utf-8")
        if v1_order:
            canonical.update(encoded)
        source_order.update(encoded)
    return (canonical if v1_order else source_order).hexdigest() if previous is not None else ""


PACKAGED_BIBLE_UNAVAILABLE = "packaged_bible_unavailable"


def packaged_bible_content_fingerprint(rows: Iterable[tuple]) -> str:
    return bible_content_fingerprint((row[0], *row[2:7]) for row in rows)


def _clean_usfm_text(text: str) -> str:
    # Remove note-like fields completely. Nested character markers use a leading
    # plus sign in USFM (for example ``\\+w`` inside ``\\wj``), so every
    # character-marker expression below accepts both normal and nested forms.
    text = re.sub(r"\\\+?f\s.*?\\\+?f\*", "", text)
    text = re.sub(r"\\\+?x\s.*?\\\+?x\*", "", text)
    text = re.sub(r"\\\+?fig\s.*?\\\+?fig\*", "", text)

    # Word fields contain visible text before the pipe and optional attributes
    # after it, such as: \+w LORD|strong="H3068" \+w*
    # Preserve only the visible word.
    text = re.sub(
        r"\\\+?w\s+([^|\\]+?)(?:\|[^\\]*?)?\s*\\\+?w\*",
        r"\1",
        text,
    )

    # Keep the content of ordinary paired character styles while removing their
    # opening and closing markers.
    text = re.sub(
        r"\\\+?(?:add|nd|pn|qt|wj|em|bd|it|bdit|no|sc|sup|k|sig|sls)\*?\s*",
        " ",
        text,
    )
    text = re.sub(r"\\\+?[a-zA-Z0-9-]+\*?\s*", " ", text)
    text = text.replace("~", " ")
    text = re.sub(r"\s+", " ", text).strip()
    # Marker removal can leave a space before punctuation.
    return re.sub(r"\s+([,.;:!?])", r"\1", text)


def scripture_display_text(text: str) -> str:
    """Remove leaked inline USFM markers without changing stored Scripture."""
    if "\\" not in text and "|strong=" not in text and "|lemma=" not in text:
        return text
    return _clean_usfm_text(text) or text


def sanitize_passage_item(item: dict) -> bool:
    """Clean leaked inline USFM markers from a detached passage in place."""
    changed = False
    passage_objects = [item]
    parallel = item.get("parallel")
    if isinstance(parallel, dict):
        passage_objects.append(parallel)
    for passage in passage_objects:
        verses = passage.get("verses", [])
        if not isinstance(verses, list):
            continue
        for verse in verses:
            if not isinstance(verse, dict) or not isinstance(verse.get("text"), str):
                continue
            original = verse["text"]
            cleaned = scripture_display_text(original)
            if cleaned != original:
                verse["text"] = cleaned
                changed = True
    return changed


def _book_from_name(value: str) -> tuple[str, str] | None:
    cleaned = re.sub(r"\s+", " ", value.strip())
    cleaned = BOOK_ALIASES.get(cleaned, cleaned)
    code = BOOK_NAME_TO_CODE.get(cleaned)
    if code:
        return code, cleaned
    upper = cleaned.upper()
    # Accept any syntactically valid USFM book ID. Known canonical IDs keep
    # their English fallback name; unfamiliar IDs use the ID itself until a
    # source format supplies its own visible name.
    if re.fullmatch(r"[0-9A-Z]{3}", upper):
        return upper, BOOK_CODE_TO_NAME.get(upper, upper)
    for name, candidate in BOOK_NAME_TO_CODE.items():
        if name.casefold() == cleaned.casefold():
            return candidate, name
    return None


def _usfm_header_value(source: str, marker: str) -> str:
    match = re.search(rf"(?m)^\\{re.escape(marker)}\s+(.+?)\s*$", source)
    if not match:
        return ""
    return _clean_usfm_text(match.group(1)).strip()


def _usfm_book_identity(source: str) -> tuple[str, str] | None:
    id_match = re.search(r"(?m)^\\id[ \t]+([0-9A-Z]{3})(?=\s|$)", source)
    if not id_match:
        return None
    book_code = id_match.group(1).upper()
    # USFM toc2 is the short table-of-contents name and is normally the best
    # operator-facing book label. Fall back through the other source metadata
    # before using the historic English name or raw ID.
    book_name = (
        _usfm_header_value(source, "toc2")
        or _usfm_header_value(source, "h")
        or _usfm_header_value(source, "toc1")
        or BOOK_CODE_TO_NAME.get(book_code, book_code)
    )
    return book_code, book_name


def _source_book_order(name: str, fallback: int) -> int:
    # eBible USFM packages conventionally prefix files with their intended
    # book order (02-GEN..., 41-TOB..., 70-MAT...). Preserve that order when
    # present. Otherwise preserve the package/directory encounter order.
    filename = Path(str(name)).name
    match = re.match(r"^(\d{1,3})(?:[-_. ]|$)", filename)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            pass
    return max(1, int(fallback))


class BibleDatabase:
    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize()
        except (OSError, sqlite3.Error) as error:
            raise BibleSchemaError(str(error), path=self.path) from error

    def connect(self) -> sqlite3.Connection:
        """Return a caller-owned connection; transaction exit alone does not close it."""
        # URI support also applies to the read-only migration backup attachment.
        connection = sqlite3.connect(self.path, uri=True)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def _ensure_column(self, db: sqlite3.Connection, table: str, name: str, declaration: str) -> None:
        columns = {str(row[1]) for row in db.execute(f"PRAGMA table_info({table})")}
        if name not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")

    def _initialize(self) -> None:
        with closing(self.connect()) as db, db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            has_verses = db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'verses'"
            ).fetchone() is not None
            if version == VERSE_SCHEMA_VERSION:
                if not has_verses:
                    raise BibleSchemaError(BibleMessage(
                        "bible_migration.verse_table_missing",
                        "The database is missing its Bible verse records table.",
                    ), path=self.path)
                return
            if version != 0:
                raise BibleSchemaError(BibleMessage(
                    "bible_migration.unsupported_version",
                    "Unsupported Bible database schema version {version}.", version=version,
                ), path=self.path)
            if has_verses:
                migrate_verses(db, self.path, self._ensure_translation_columns)
                return

            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """CREATE TABLE IF NOT EXISTS translations (
                    id INTEGER PRIMARY KEY,
                    abbreviation TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'English',
                    source TEXT NOT NULL DEFAULT '',
                    license TEXT NOT NULL DEFAULT '',
                    is_demo INTEGER NOT NULL DEFAULT 0
                )"""
            )
            create_verse_table(db)
            create_verse_indexes(db)
            self._ensure_translation_columns(db)
            db.execute(f"PRAGMA user_version = {VERSE_SCHEMA_VERSION}")

    def _ensure_translation_columns(self, db: sqlite3.Connection) -> None:
        additions = {
            "source_id": "TEXT NOT NULL DEFAULT ''",
            "language_code": "TEXT NOT NULL DEFAULT ''",
            "direction": "TEXT NOT NULL DEFAULT 'ltr'",
            "rights_status": "TEXT NOT NULL DEFAULT 'unknown'",
            "rights_url": "TEXT NOT NULL DEFAULT ''",
            "source_format": "TEXT NOT NULL DEFAULT ''",
            "scope": "TEXT NOT NULL DEFAULT 'Custom portions'",
            "user_supplied": "INTEGER NOT NULL DEFAULT 0",
            "installed_at": "TEXT NOT NULL DEFAULT ''",
            "package_checksum": "TEXT NOT NULL DEFAULT ''",
            "content_fingerprint": "TEXT NOT NULL DEFAULT ''",
        }
        for name, declaration in additions.items():
            self._ensure_column(db, "translations", name, declaration)

    @staticmethod
    def _translation_fingerprint_from_db(
        db: sqlite3.Connection,
        translation_id: int,
    ) -> str:
        """Return the canonical CRS fingerprint for one installed Bible.

        The fingerprint describes the Scripture content stored by Chi Rho
        Studio, not the package that delivered it and not operator-editable
        metadata.  Renaming a Bible therefore does not change its identity.

        Version 1 includes:
        - source book order
        - normalized USFM/USFX book code
        - chapter number
        - verse number
        - verse label
        - stored Scripture text

        Version 2 uses the same row payload, in source order, when it differs
        from the v1 order. The hash domains prevent reordered v1 matches.

        Book display names and paragraph formatting are deliberately omitted so
        harmless presentation/import metadata differences do not create a new
        Bible identity.
        """
        rows = db.execute(
            """SELECT book_code, book_order, chapter, verse, verse_label, text
               FROM verses WHERE translation_id=? ORDER BY source_position""",
            (int(translation_id),),
        )
        return bible_content_fingerprint(rows)

    @staticmethod
    def _packaged_verse_rows(db, translation_id):
        return db.execute(
            """SELECT book_code, book_name, book_order, chapter, verse, verse_label, text, paragraph_start
               FROM verses WHERE translation_id=? ORDER BY source_position""", (translation_id,),
        )

    @staticmethod
    def bible_installation_stamp(metadata: dict) -> tuple:
        """Identify a selected installation without exporting its verse table."""
        return tuple(metadata.get(field) for field in (
            "installed_at", "content_fingerprint", "direction",
        ))

    @staticmethod
    def _passage_translation(db, abbreviation, installation):
        """Resolve a passage's edition inside its caller's read snapshot."""
        if installation is None:
            return db.execute(
                "SELECT * FROM translations WHERE abbreviation = ?", (abbreviation,),
            ).fetchone()
        translation_id, stamp = installation
        row = db.execute(
            "SELECT * FROM translations WHERE id = ? AND abbreviation = ?",
            (translation_id, abbreviation),
        ).fetchone()
        if row is not None and BibleDatabase.bible_installation_stamp(dict(row)) == stamp:
            return row
        return None

    def bible_installation_matches(self, abbreviation, installation) -> bool:
        try:
            with closing(self.connect()) as db:
                return self._passage_translation(db, abbreviation, installation) is not None
        except sqlite3.Error:
            return False

    def bible_installations(self) -> tuple:
        """Version the repair cache without reading any verse records."""
        try:
            with closing(self.connect()) as db:
                return tuple(tuple(row) for row in db.execute(
                    "SELECT id, abbreviation, installed_at, content_fingerprint, direction "
                    "FROM translations ORDER BY id",
                ))
        except sqlite3.Error:
            return ()

    def packaged_bible_snapshot(self, translation_id: int, *, expected_installation=None) -> tuple[dict, list[tuple]]:
        """Capture metadata and exact stored rows under the same read snapshot."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            translation = db.execute("SELECT * FROM translations WHERE id=?", (translation_id,)).fetchone()
            if translation is None:
                raise KeyError(translation_id)
            metadata = dict(translation)
            metadata.pop("id")
            if expected_installation is not None and self.bible_installation_stamp(metadata) != expected_installation:
                raise KeyError(translation_id)
            rows = [tuple(row) for row in self._packaged_verse_rows(db, translation_id)]
        metadata["content_fingerprint"] = packaged_bible_content_fingerprint(rows)
        return metadata, rows

    def matches_packaged_verses(self, translation_id: int, rows: list[tuple]) -> bool:
        """Verify ordered Scripture before reusing a Host Bible for a v1 asset."""
        incoming = (
            _fingerprint_fields(row[0], *row[2:7])
            for row in sorted(rows, key=lambda row: row[2])
        )
        with closing(self.connect()) as db:
            installed = db.execute(
                """SELECT book_code, book_order, chapter, verse, verse_label, text
                   FROM verses WHERE translation_id = ? ORDER BY source_position""",
                (translation_id,),
            )
            return all(
                offered == stored
                for offered, stored in zip_longest(
                    incoming, (_fingerprint_fields(*row) for row in installed),
                )
            )

    def translation_fingerprint(
        self,
        translation_id: int,
        *,
        refresh: bool = False,
    ) -> str:
        """Return an installed Bible's canonical content fingerprint."""
        with closing(self.connect()) as db, db:
            row = db.execute(
                """SELECT content_fingerprint
                   FROM translations
                   WHERE id = ?""",
                (int(translation_id),),
            ).fetchone()
            if not row:
                raise KeyError(translation_id)

            stored = str(row["content_fingerprint"] or "").strip()
            if stored and not refresh:
                return stored

            fingerprint = self._translation_fingerprint_from_db(
                db,
                int(translation_id),
            )
            db.execute(
                """UPDATE translations
                   SET content_fingerprint = ?
                   WHERE id = ?""",
                (fingerprint, int(translation_id)),
            )
            return fingerprint

    def translations(self) -> list[sqlite3.Row]:
        with closing(self.connect()) as db, db:
            return list(db.execute("SELECT * FROM translations ORDER BY is_demo, language, name"))

    def translation_summaries(self) -> list[dict]:
        """Return installed Bible summaries with one grouped database query."""

        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT t.*, COUNT(DISTINCT v.book_code) AS book_count,
                          COUNT(v.id) AS verse_count
                   FROM translations t LEFT JOIN verses v ON v.translation_id = t.id
                   GROUP BY t.id ORDER BY t.is_demo, t.language, t.name"""
            )
            return [dict(row) for row in rows]

    def translation_id(self, abbreviation: str) -> int:
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT id FROM translations WHERE abbreviation = ?", (abbreviation,)).fetchone()
        if not row:
            raise KeyError(abbreviation)
        return int(row[0])

    def translation_by_abbreviation(self, abbreviation: str) -> dict:
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT * FROM translations WHERE abbreviation = ?", (abbreviation,)).fetchone()
        if not row:
            raise KeyError(abbreviation)
        return dict(row)

    def translation_summary(self, translation_id: int) -> dict:
        with closing(self.connect()) as db, db:
            row = db.execute(
                """SELECT t.*, COUNT(DISTINCT v.book_code) AS book_count,
                          COUNT(v.id) AS verse_count
                   FROM translations t LEFT JOIN verses v ON v.translation_id = t.id
                   WHERE t.id = ? GROUP BY t.id""", (translation_id,),
            ).fetchone()
        if not row:
            raise KeyError(translation_id)
        return dict(row)

    def find_install_conflict(self, metadata: dict, checksum: str = "") -> dict | None:
        incoming_abbreviation = str(metadata.get("abbreviation", "")).strip().upper()
        incoming_source_id = str(metadata.get("source_id", "")).strip()
        incoming_name = _normalize_translation_identity(metadata.get("name", ""))
        incoming_language = _normalize_translation_identity(metadata.get("language", ""))
        incoming_checksum = str(checksum or metadata.get("package_checksum", "")).strip().lower()
        with closing(self.connect()) as db, db:
            rows = list(db.execute(
                """SELECT t.*, COUNT(DISTINCT v.book_code) AS book_count, COUNT(v.id) AS verse_count
                   FROM translations t LEFT JOIN verses v ON v.translation_id = t.id
                   GROUP BY t.id ORDER BY t.id"""
            ))

        def result(kind: str, row: sqlite3.Row, matched_by: str) -> dict:
            return {"kind": kind, "matched_by": matched_by, "translation": dict(row)}

        if incoming_checksum:
            for row in rows:
                installed_checksum = str(
                    row["package_checksum"] or ""
                ).strip().lower()
                if installed_checksum and installed_checksum == incoming_checksum:
                    return result("exact", row, "checksum")

        if incoming_source_id:
            for row in rows:
                installed_source_id = str(
                    row["source_id"] or ""
                ).strip()
                if installed_source_id != incoming_source_id:
                    continue

                installed_checksum = str(
                    row["package_checksum"] or ""
                ).strip().lower()

                # The same source ID normally identifies the same published
                # Bible source. However, when both sides carry package
                # checksums and those checksums differ, do not silently call
                # the packages identical. The source may have been revised.
                if (
                    incoming_checksum
                    and installed_checksum
                    and incoming_checksum != installed_checksum
                ):
                    return result(
                        "abbreviation_conflict",
                        row,
                        "source_id_checksum",
                    )

                return result("exact", row, "source_id")

        if incoming_abbreviation:
            for row in rows:
                if str(row["abbreviation"]).upper() != incoming_abbreviation:
                    continue

                installed_source_id = str(
                    row["source_id"] or ""
                ).strip()
                installed_checksum = str(
                    row["package_checksum"] or ""
                ).strip().lower()

                # Once both packages have strong identity information, matching
                # visible initials/name/language cannot override evidence that
                # they are different resources. This is important for editions
                # such as the 66-book and 80-book KJV packages.
                if (
                    (incoming_source_id and installed_source_id)
                    or (incoming_checksum and installed_checksum)
                ):
                    return result(
                        "abbreviation_conflict",
                        row,
                        "abbreviation",
                    )

                same_name = (
                    not incoming_name
                    or _normalize_translation_identity(row["name"])
                    == incoming_name
                )
                same_language = (
                    not incoming_language
                    or _normalize_translation_identity(row["language"])
                    == incoming_language
                )
                if same_name and same_language:
                    return result("exact", row, "abbreviation")
                return result(
                    "abbreviation_conflict",
                    row,
                    "abbreviation",
                )
        if incoming_name and incoming_language:
            for row in rows:
                if (
                    _normalize_translation_identity(row["name"]) == incoming_name
                    and _normalize_translation_identity(row["language"]) == incoming_language
                ):
                    return result("exact", row, "name_language")
        return None

    def find_translation_by_fingerprint(
        self,
        fingerprint: str,
    ) -> dict | None:
        """Return the installed Bible having this canonical content fingerprint."""
        normalized = str(fingerprint or "").strip().casefold()
        if not normalized:
            return None

        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            rows = db.execute(
                """SELECT t.*, COUNT(DISTINCT v.book_code) AS book_count,
                          COUNT(v.id) AS verse_count
                   FROM translations t
                   LEFT JOIN verses v ON v.translation_id = t.id
                   WHERE lower(trim(COALESCE(t.content_fingerprint, ''))) IN (?, '')
                   GROUP BY t.id
                   ORDER BY t.id""",
                (normalized,),
            )
            for row in rows:
                if self._translation_fingerprint_from_db(db, row["id"]) == normalized:
                    return dict(row)
        return None

    def suggest_install_abbreviation(
        self,
        abbreviation: str,
    ) -> str:
        """Return ABBR or the next free ABBR(1), ABBR(2), ... alias."""
        base = str(abbreviation or "").strip().upper()
        if not base:
            raise ValueError("An abbreviation is required.")

        with closing(self.connect()) as db, db:
            used = {
                str(row["abbreviation"] or "").strip().casefold()
                for row in db.execute(
                    "SELECT abbreviation FROM translations"
                )
            }

        if base.casefold() not in used:
            return base

        index = 1
        while True:
            candidate = f"{base}({index})"
            if candidate.casefold() not in used:
                return candidate
            index += 1

    def installed_catalog_entry_ids(self, entries: Iterable[dict]) -> set[str]:
        """Return catalog resources represented by installed Bibles.

        Catalog SHA-256 and file size describe a particular published package.
        Providers such as eBible.org may rebuild those packages frequently.

        Source ID identifies the provider resource represented locally.
        Canonical Bible Fingerprint identifies the actual Scripture content.
        Visible name/abbreviation/language are only weak fallback metadata.
        """

        with closing(self.connect()) as db, db:
            installed = [
                dict(row)
                for row in db.execute(
                    """SELECT abbreviation, name, language, source_id,
                              package_checksum, content_fingerprint
                       FROM translations"""
                )
            ]

        matched: set[str] = set()

        for entry in entries:
            catalog_id = str(entry.get("id") or "").strip()
            if not catalog_id:
                continue

            checksum = str(
                entry.get(
                    "sha256",
                    entry.get("package_checksum", ""),
                )
                or ""
            ).strip().casefold()

            fingerprint = str(
                entry.get("content_fingerprint", "") or ""
            ).strip().casefold()
            if fingerprint and self.find_translation_by_fingerprint(fingerprint) is not None:
                matched.add(catalog_id)
                continue

            source_id = catalog_id
            abbreviation = str(
                entry.get("abbreviation") or ""
            ).strip().upper()
            name = _normalize_translation_identity(
                entry.get("name")
            )
            language = _normalize_translation_identity(
                entry.get("language")
            )

            for row in installed:
                installed_checksum = str(
                    row.get("package_checksum") or ""
                ).strip().casefold()

                installed_source_id = str(
                    row.get("source_id") or ""
                ).strip()

                # Exact package bytes are useful when they happen to match.
                if (
                    checksum
                    and installed_checksum
                    and checksum == installed_checksum
                ):
                    matched.add(catalog_id)
                    break

                # Stable provider Source ID remains meaningful even when the
                # provider rebuilt its ZIP and changed SHA/size.
                if source_id and installed_source_id:
                    if source_id == installed_source_id:
                        matched.add(catalog_id)
                        break

                    # Distinct known resources such as eng-kjv and
                    # eng-kjv2006 must not collapse because both say KJV.
                    continue

                # With no Source ID, differing known package hashes are still
                # evidence that weak visible metadata should not merge them.
                if (
                    checksum
                    and installed_checksum
                    and checksum != installed_checksum
                ):
                    continue

                installed_abbreviation = str(
                    row.get("abbreviation") or ""
                ).strip().upper()

                installed_name = _normalize_translation_identity(
                    row.get("name")
                )

                installed_language = _normalize_translation_identity(
                    row.get("language")
                )

                if (
                    abbreviation
                    and abbreviation == installed_abbreviation
                    and name == installed_name
                    and language == installed_language
                ):
                    matched.add(catalog_id)
                    break

                if (
                    name
                    and language
                    and name == installed_name
                    and language == installed_language
                ):
                    matched.add(catalog_id)
                    break

        return matched

    def update_translation_metadata(
        self, translation_id: int, metadata: dict, checksum: str = ""
    ) -> None:
        with closing(self.connect()) as db, db:
            existing = db.execute(
                "SELECT id, is_demo, package_checksum FROM translations WHERE id = ?",
                (translation_id,),
            ).fetchone()
            if not existing:
                raise KeyError(translation_id)
            package_checksum = str(checksum or metadata.get("package_checksum", "") or existing["package_checksum"])
            db.execute(
                """UPDATE translations SET name=?, language=?, source=?, license=?,
                   source_id=?, language_code=?, direction=?, rights_status=?, rights_url=?,
                   source_format=?, scope=?, user_supplied=?, package_checksum=? WHERE id=?""",
                (
                    str(metadata.get("name", "Imported Bible")),
                    str(metadata.get("language", "Unknown")),
                    str(metadata.get("source", "")),
                    str(metadata.get("license", "")),
                    str(metadata.get("source_id", "")),
                    str(metadata.get("language_code", "")),
                    "rtl" if str(metadata.get("direction", "ltr")) == "rtl" else "ltr",
                    str(metadata.get("rights_status", "unknown")),
                    str(metadata.get("rights_url", "")),
                    str(metadata.get("source_format", "")),
                    str(metadata.get("scope", "Custom portions")),
                    int(bool(metadata.get("user_supplied", True))),
                    package_checksum,
                    translation_id,
                ),
            )

    def update_translation_display_identity(
        self,
        translation_id: int,
        *,
        name: str,
        abbreviation: str,
    ) -> dict:
        """Update operator-facing Bible name/abbreviation without changing identity.

        The database row ID and content fingerprint remain stable.  Abbreviations
        are normalized to upper case and must be unique case-insensitively.
        """
        translation_name = str(name or "").strip()
        new_abbreviation = str(abbreviation or "").strip().upper()

        if not translation_name:
            raise ValueError("Translation Name is required.")
        if not new_abbreviation:
            raise ValueError("Abbreviation is required.")

        with closing(self.connect()) as db, db:
            existing = db.execute(
                """SELECT id, name, abbreviation
                   FROM translations
                   WHERE id = ?""",
                (int(translation_id),),
            ).fetchone()
            if not existing:
                raise KeyError(translation_id)

            conflicts = db.execute(
                """SELECT id, abbreviation
                   FROM translations
                   WHERE id <> ?""",
                (int(translation_id),),
            ).fetchall()

            folded = new_abbreviation.casefold()
            for row in conflicts:
                if str(row["abbreviation"] or "").strip().casefold() == folded:
                    raise ValueError(
                        f'A Bible with abbreviation "{new_abbreviation}" is already installed.'
                    )

            old_abbreviation = str(existing["abbreviation"] or "").strip()

            db.execute(
                """UPDATE translations
                   SET name = ?, abbreviation = ?
                   WHERE id = ?""",
                (
                    translation_name,
                    new_abbreviation,
                    int(translation_id),
                ),
            )

        return {
            "id": int(translation_id),
            "name": translation_name,
            "old_abbreviation": old_abbreviation,
            "abbreviation": new_abbreviation,
        }

    def remove_translation(self, translation_id: int) -> None:
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT is_demo FROM translations WHERE id = ?", (translation_id,)).fetchone()
            if not row:
                raise KeyError(translation_id)
            db.execute("DELETE FROM verses WHERE translation_id = ?", (translation_id,))
            db.execute("DELETE FROM translations WHERE id = ?", (translation_id,))

    def import_catalog_bible(
        self,
        catalog: dict,
        progress=None,
        replace_translation_id: int | None = None,
    ) -> int:
        """Download and install a catalog Bible using strong content identity.

        Automatic installation does not replace an installed Bible merely
        because its visible abbreviation is occupied.  A downloaded package is
        first validated, then parsed into a temporary Bible database so its
        canonical content fingerprint can be compared before permanent changes
        are made.
        """
        if not catalog.get("downloadable") or not catalog.get("download_url"):
            raise DownloadValidationError(
                "This catalog entry is not available for automatic download."
            )

        source_format = str(
            catalog.get("format", "USFM")
        ).upper()

        with tempfile.TemporaryDirectory(
            prefix="chi-rho-studio-"
        ) as temp_dir:
            suffix = (
                ".zip"
                if str(catalog["download_url"]).lower().endswith(".zip")
                else ".dat"
            )
            target = Path(temp_dir) / f"bible{suffix}"

            if progress:
                progress(
                    f"Downloading {catalog.get('abbreviation', 'Bible')}…"
                )

            def report_download(received: int, total: int) -> None:
                if progress:
                    progress(f"Downloading… {received * 100 // total}%")

            with target.open("wb") as output:
                download_to(
                    str(catalog["download_url"]),
                    output,
                    headers={"User-Agent": f"Chi-Rho-Studio/{__version__}"},
                    timeout=90,
                    progress=report_download if progress else None,
                )

            checksum = package_sha256(target)
            expected_checksum = str(
                catalog.get(
                    "sha256",
                    catalog.get("package_checksum", ""),
                )
            ).strip().casefold()

            checksum_changed = bool(
                expected_checksum
                and checksum.casefold() != expected_checksum
            )

            if checksum_changed and progress:
                progress(
                    "Downloaded package checksum differs from the catalog; "
                    "checking Scripture content identity…"
                )

            # eBible.org may rebuild an archive without changing the Scripture
            # content. The catalog SHA-256 therefore describes one published
            # package, not the durable identity of the Bible itself.
            #
            # Do not reject a download solely because those package bytes have
            # changed. The package is parsed below and CRS compares its
            # canonical Bible Fingerprint before deciding whether it represents
            # an existing Bible or genuinely different Scripture content.

            expected_size = catalog.get("file_size")
            size_changed = False

            if expected_size not in (None, ""):
                try:
                    expected_size_number = int(expected_size)
                except (TypeError, ValueError):
                    expected_size_number = 0

                size_changed = bool(
                    expected_size_number
                    and target.stat().st_size != expected_size_number
                )

            if size_changed and progress:
                progress(
                    "Downloaded package size differs from the catalog; "
                    "checking Scripture content identity…"
                )

            # Mutable provider archives can change both checksum and byte size
            # simply because they were rebuilt. Neither value is durable Bible
            # identity. The parsed canonical Bible Fingerprint below determines
            # whether the Scripture itself matches an installed Bible.

            metadata = self.catalog_metadata(catalog)
            metadata["package_checksum"] = checksum

            # An exact package checksum can be reused immediately.  Do not use
            # weaker source/name/abbreviation matches here: fingerprinting the
            # parsed content below is the authoritative second identity layer.
            if replace_translation_id is None:
                package_match = self.find_install_conflict(
                    metadata,
                    checksum,
                )
                if (
                    package_match
                    and package_match.get("kind") == "exact"
                    and package_match.get("matched_by") == "checksum"
                ):
                    return int(
                        package_match["translation"]["id"]
                    )

            if progress:
                progress("Checking downloaded Bible identity…")

            # Parse into a disposable CRS Bible database first.  This deliberately
            # uses the real importers, so the fingerprint describes exactly the
            # normalized Scripture content CRS would permanently store.
            stage_database = BibleDatabase(
                Path(temp_dir) / "identity-stage.sqlite3"
            )
            stage_metadata = dict(metadata)
            stage_metadata.pop("_replace_translation_id", None)

            if source_format == "USFM":
                staged_id = stage_database.import_usfm(
                    target,
                    stage_metadata,
                )
            elif source_format == "USFX":
                staged_id = stage_database.import_usfx(
                    target,
                    stage_metadata,
                )
            elif source_format in {"VPL", "VERSE-PER-LINE"}:
                staged_id = stage_database.import_vpl(
                    target,
                    stage_metadata,
                )
            else:
                raise DownloadValidationError(
                    f"Unsupported automatic format: {source_format}"
                )

            incoming_fingerprint = (
                stage_database.translation_fingerprint(staged_id)
            )
            if not incoming_fingerprint:
                raise DownloadValidationError(
                    "The downloaded Bible did not produce a usable "
                    "content fingerprint."
                )

            if replace_translation_id is None:
                content_match = self.find_translation_by_fingerprint(
                    incoming_fingerprint
                )
                if content_match is not None:
                    # Same Scripture, even if the provider repackaged the file
                    # or the operator renamed the installed Bible. Refresh the
                    # package/provenance metadata so the catalog recognizes the
                    # newly published package, but preserve operator-editable
                    # Translation Name and Abbreviation.
                    existing_id = int(content_match["id"])
                    metadata["name"] = str(content_match.get("name", ""))
                    self.update_translation_metadata(
                        existing_id,
                        metadata,
                        checksum,
                    )
                    return existing_id

                # The downloaded Scripture is genuinely different.  Never
                # destroy an installed Bible just because its abbreviation is
                # occupied; install this one alongside it.
                metadata["abbreviation"] = (
                    self.suggest_install_abbreviation(
                        str(
                            metadata.get(
                                "abbreviation",
                                "BIBLE",
                            )
                        )
                    )
                )
            else:
                # Reinstall / Repair is the one explicit destructive automatic
                # operation. Preserve the installed row's operator-facing alias.
                existing = self.translation_summary(
                    int(replace_translation_id)
                )
                metadata["abbreviation"] = str(
                    existing["abbreviation"]
                )
                metadata["_replace_translation_id"] = int(
                    replace_translation_id
                )

            if progress:
                progress(f"Importing {source_format} text…")

            if source_format == "USFM":
                return self.import_usfm(target, metadata)
            if source_format == "USFX":
                return self.import_usfx(target, metadata)
            if source_format in {"VPL", "VERSE-PER-LINE"}:
                return self.import_vpl(target, metadata)

            raise DownloadValidationError(
                f"Unsupported automatic format: {source_format}"
            )

    @staticmethod
    def catalog_metadata(catalog: dict) -> dict:
        return {
            "abbreviation": str(
                catalog.get("abbreviation", "BIBLE")
            ).strip().upper(),
            "name": str(
                catalog.get("name", "Imported Bible")
            ).strip(),
            "language": str(
                catalog.get("language", "Unknown")
            ),
            "language_code": str(
                catalog.get("language_code", "")
            ),
            "direction": str(
                catalog.get("direction", "ltr")
            ),
            "source": str(
                catalog.get("source", "eBible.org")
            ),
            "source_id": str(
                catalog.get("id", "")
            ),
            "license": str(
                catalog.get("license", "")
            ),
            "rights_status": str(
                catalog.get("rights_status", "unknown")
            ),
            "rights_url": str(
                catalog.get("rights_url", "")
            ),
            "source_format": str(
                catalog.get("format", "")
            ),
            "scope": str(
                catalog.get("scope", "Custom portions")
            ),
            "user_supplied": False,
            # Catalog SHA-256 is exact package identity.  The canonical Bible
            # fingerprint is calculated only after parsing the download.
            "package_checksum": str(
                catalog.get(
                    "sha256",
                    catalog.get("package_checksum", ""),
                )
                or ""
            ).strip(),
            "content_fingerprint": str(
                catalog.get("content_fingerprint", "") or ""
            ).strip(),
        }

    def books(self, translation_id: int) -> list[sqlite3.Row]:
        with closing(self.connect()) as db, db:
            return list(db.execute(
                """SELECT book_code, book_name, MIN(book_order) AS book_order
                   FROM verses WHERE translation_id = ?
                   GROUP BY book_code, book_name ORDER BY book_order""", (translation_id,),
            ))

    def has_book(self, translation_id: int, book_code: str) -> bool:
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT 1 FROM verses WHERE translation_id = ? AND book_code = ? LIMIT 1",
                (translation_id, book_code.upper()),
            ).fetchone() is not None

    def book(self, translation_id: int, book_code: str) -> sqlite3.Row | None:
        with closing(self.connect()) as db, db:
            return db.execute(
                """SELECT book_code, book_name, MIN(book_order) AS book_order
                   FROM verses WHERE translation_id = ? AND book_code = ?
                   GROUP BY book_code, book_name ORDER BY book_order LIMIT 1""",
                (translation_id, str(book_code).upper()),
            ).fetchone()

    def localize_passage_item(self, item: dict) -> bool:
        """Refresh cached Bible display names from the installed translation.

        Service Plans intentionally keep verse text snapshots so they can still
        be useful when a Bible is unavailable. ``book_code`` is the stable
        identity; ``reference`` and ``verses[].book_name`` are display caches.
        When the referenced translation is installed, refresh only those caches
        without changing the saved verse text or passage selection.
        """
        if str(item.get("type", "bible")).casefold() != "bible":
            return False
        abbreviation = str(item.get("translation", "")).strip()
        book_code = str(item.get("book_code", "")).strip().upper()
        if not abbreviation or not book_code:
            return False
        try:
            translation_id = self.translation_id(abbreviation)
        except (KeyError, ValueError, TypeError):
            return False
        row = self.book(translation_id, book_code)
        if row is None:
            return False
        book_name = str(row["book_name"]).strip()
        if not book_name:
            return False

        changed = False
        existing_reference = str(item.get("reference", "")).strip()
        suffix_match = re.search(
            r"(\d+(?:\s*:\s*\d+(?:\s*[-–—]\s*\d*)?)?)\s*$",
            existing_reference,
        )
        selection = saved_verse_selection(item.get("verse_selection"))
        if selection is not None:
            suffix = selection.notation()
        elif int(item.get("chapter_end", item.get("chapter", 0)) or 0) != int(item.get("chapter", 0) or 0):
            suffix = f"{item['chapter']}:{item['verse_start']}-{item['chapter_end']}:{item['verse_end']}"
        elif suffix_match:
            suffix = re.sub(r"\s+", "", suffix_match.group(1))
        else:
            chapter = int(item.get("chapter", 0) or 0)
            start = int(item.get("verse_start", 0) or 0)
            end = int(item.get("verse_end", start) or start)
            if chapter and start:
                suffix = f"{chapter}:{start}" if start == end else f"{chapter}:{start}–{end}"
            elif chapter:
                suffix = str(chapter)
            else:
                suffix = ""
        localized_reference = f"{book_name} {suffix}".strip()
        if localized_reference and localized_reference != existing_reference:
            item["reference"] = localized_reference
            changed = True

        verses = item.get("verses", [])
        if isinstance(verses, list):
            for verse in verses:
                if not isinstance(verse, dict):
                    continue
                if str(verse.get("book_name", "")) != book_name:
                    verse["book_name"] = book_name
                    changed = True
        return changed

    def chapters(self, translation_id: int, book_code: str) -> list[int]:
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT DISTINCT chapter FROM verses WHERE translation_id = ?
                   AND book_code = ? ORDER BY chapter""", (translation_id, book_code),
            )
            return [int(row[0]) for row in rows]

    def verse_numbers(self, translation_id: int, book_code: str, chapter: int) -> list[int]:
        with closing(self.connect()) as db, db:
            rows = db.execute(
                """SELECT verse FROM verses WHERE translation_id = ? AND book_code = ?
                   AND chapter = ? ORDER BY verse""", (translation_id, book_code, chapter),
            )
            return [int(row[0]) for row in rows]

    def resolve_passage_range(self, translation_id: int, book_code: str, text: str) -> PassageRange:
        """Return compatible numeric fields for callers of the earlier API."""
        if not re.match(r"\s*(\d+)", text):
            raise ReferenceParseError("chapter_required", "A chapter is required.")
        requested = parse_verse_selection(text)
        item = self.select_passage(translation_id, book_code, text)
        resolved = saved_verse_selection(item["verse_selection"])
        open_ended = (requested.kind.endswith("_range") and requested.end is None) or (
            requested.kind == "numeric_range" and requested.end != resolved.end
        )
        return PassageRange(item["chapter"], item["verse_start"], item["verse_end"],
                            requested.kind == "whole_chapter", open_ended,
                            item["chapter_end"] if item["chapter_end"] != item["chapter"] else None)

    @staticmethod
    def _source_rows(db, translation_id: int, book_code: str, first=None, last=None) -> list[dict]:
        query = """SELECT book_name, chapter, verse, verse_label, text, paragraph_start, source_position
                   FROM verses WHERE translation_id = ? AND book_code = ?"""
        arguments = (translation_id, book_code)
        if first is not None:
            query += " AND chapter BETWEEN ? AND ?"
            arguments += (first, last)
        return [dict(row) for row in db.execute(query + " ORDER BY source_position", arguments)]

    def _selection_rows(self, db, translation_id, book_code, selection):
        first = selection.chapter
        last = selection.chapter_end if selection.chapter_end is not None else first
        for chapter in (first, last):
            if not 0 <= chapter <= 2**63 - 1:
                raise ReferenceParseError(
                    "chapter_unavailable", "Chapter {chapter} is not available in this translation.",
                    chapter=chapter,
                )
        if selection.kind == "source_range" and first != last:
            return self._source_rows(db, translation_id, book_code)
        # Reversed numeric bounds are diagnosed by the resolver.
        return self._source_rows(db, translation_id, book_code, min(first, last), max(first, last))

    @staticmethod
    def _detached_verse(row: dict) -> dict:
        return {
            "book_name": row["book_name"], "chapter": row["chapter"], "verse": row["verse"],
            "verse_label": row["verse_label"], "text": scripture_display_text(row["text"]),
            "paragraph_start": row["paragraph_start"],
        }

    def end_chapter_choices(self, translation_id: int, book_code: str, chapter: int) -> list[int]:
        with closing(self.connect()) as db:
            return [row[0] for row in db.execute(
                """SELECT DISTINCT chapter FROM verses
                   WHERE translation_id=? AND book_code=? AND
                     (chapter>=? OR source_position>=(
                        SELECT MIN(source_position) FROM verses
                        WHERE translation_id=? AND book_code=? AND chapter=?
                     ))
                   ORDER BY (chapter<>?), chapter""",
                (translation_id, book_code, chapter, translation_id, book_code, chapter, chapter),
            )]

    def requires_exact_selectors(self, translation_id: int, book_code: str, first: int, last: int) -> bool:
        """Identify cross-chapter source sequences where numeric endpoints differ."""
        previous = None
        with closing(self.connect()) as db:
            for row in db.execute(
                """SELECT chapter, verse, verse_label FROM verses
                   WHERE translation_id=? AND book_code=? AND chapter BETWEEN ? AND ?
                   ORDER BY source_position""",
                (translation_id, book_code, min(first, last), max(first, last)),
            ):
                current = (row["chapter"], row["verse"])
                if (previous is not None and current <= previous) or row["verse_label"] != str(row["verse"]):
                    return True
                previous = current
        return False

    def verse_choices(self, translation_id: int, book_code: str, chapter: int) -> list[int | str]:
        with closing(self.connect()) as db:
            rows = db.execute(
                """SELECT verse, verse_label FROM verses WHERE translation_id = ? AND book_code = ?
                   AND chapter = ? ORDER BY source_position""",
                (translation_id, book_code, chapter),
            )
            return [verse_choice(dict(row)) for row in rows]

    def select_passage(self, translation_id: int, book_code: str, text: str) -> dict:
        """Resolve operator notation and return a portable, bounded occurrence."""
        selection = parse_verse_selection(text)
        with closing(self.connect()) as db:
            translation = db.execute(
                "SELECT abbreviation, name, language, language_code, direction FROM translations WHERE id = ?",
                (translation_id,),
            ).fetchone()
            if translation is None:
                raise ReferenceParseError("selection_no_verses", "No verses found for that selection.")
            available = self._selection_rows(db, translation_id, book_code, selection)
            selection, rows = resolve_selection(selection, available)
        chapter = selection.chapter
        chapter_end = selection.chapter_end if selection.chapter_end is not None else chapter
        # These numeric fields are a compatibility summary. Exact endpoints
        # and selection kind live in verse_selection, without local row IDs.
        start = selection.start if type(selection.start) is int else rows[0]["verse"]
        end = selection.end if type(selection.end) is int else rows[-1]["verse"]
        if selection.kind == "whole_chapter":
            start, end = min(row["verse"] for row in rows), max(row["verse"] for row in rows)
        if selection.kind == "numeric_point":
            end = start
        return {
            "type": "bible", "translation": translation["abbreviation"],
            "translation_name": translation["name"], "language": translation["language"],
            "language_code": translation["language_code"], "direction": translation["direction"],
            "book_code": book_code, "chapter": chapter, "chapter_end": chapter_end,
            "verse_start": start, "verse_end": end, "verse_selection": selection.saved(),
            "reference": f"{rows[0]['book_name']} {selection.notation()}",
            "verses": [self._detached_verse(row) for row in rows],
        }

    def passage(self, translation_id: int, book_code: str, chapter: int,
                verse_start: int, verse_end: int, chapter_end: int | None = None) -> dict:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            translation = db.execute(
                "SELECT * FROM translations WHERE id = ?", (translation_id,),
            ).fetchone()
            return self._numeric_passage(db, translation, book_code, chapter, verse_start, verse_end, chapter_end)

    def _numeric_passage(self, db, translation, book_code, chapter, verse_start, verse_end, chapter_end):
        chapter_end = chapter if chapter_end is None else int(chapter_end)
        if (chapter_end, verse_end) < (chapter, verse_start):
            raise ReferenceParseError(
                "end_before_start", "The ending verse cannot be before the starting verse."
            )
        rows = list(db.execute(
            """SELECT book_name, chapter, verse, verse_label, text, paragraph_start
               FROM verses INDEXED BY idx_verse_numeric
               WHERE translation_id = ? AND book_code = ?
               AND (chapter, verse) >= (?, ?)
               AND (chapter, verse) <= (?, ?)
               ORDER BY source_position""",
            (translation["id"], book_code, chapter, verse_start, chapter_end, verse_end),
        )) if translation is not None else []
        if not rows or not translation:
            raise ReferenceParseError(
                "selection_no_verses", "No verses found for that selection."
            )
        _, actual_start = min((row["chapter"], row["verse"]) for row in rows)
        _, actual_end = max((row["chapter"], row["verse"]) for row in rows)
        book_name = str(rows[0]["book_name"])
        suffix = str(actual_start) if actual_start == actual_end else f"{actual_start}–{actual_end}"
        reference = (f"{book_name} {chapter}:{actual_start}-{chapter_end}:{actual_end}"
                     if chapter_end != chapter else f"{book_name} {chapter}:{suffix}")
        return {
            "type": "bible",
            "translation": translation["abbreviation"],
            "translation_name": translation["name"],
            "language": translation["language"],
            "language_code": translation["language_code"],
            "direction": translation["direction"],
            "book_code": book_code,
            "chapter": chapter,
            "chapter_end": chapter_end,
            "verse_start": actual_start,
            "verse_end": actual_end,
            "reference": reference,
            "verses": [dict(row, text=scripture_display_text(row["text"])) for row in rows],
        }

    @staticmethod
    def _longest_preview_verse(
        db: sqlite3.Connection, translation_id: int, verse_id: int | None,
    ) -> sqlite3.Row | None:
        query = """SELECT id, book_code, book_order, chapter, verse, text,
                          length(text) AS raw_length
                   FROM verses WHERE translation_id = ? AND trim(text) <> ''"""
        if verse_id is not None:
            return db.execute(query + " AND id = ?", (translation_id, verse_id)).fetchone()

        best = db.execute(
            query + " ORDER BY raw_length DESC, book_order, chapter, verse, id LIMIT 1",
            (translation_id,),
        ).fetchone()
        if best is None:
            return None
        clean_length = len(scripture_display_text(best["text"]))
        if clean_length == best["raw_length"]:
            return best

        # A marker shortened the raw winner. Only rows whose raw length can
        # match or beat its clean length need to be examined.
        best_rank = (-clean_length, best["book_order"], best["chapter"], best["verse"], best["id"])
        candidates = db.execute(
            query + " AND length(text) >= ? AND id <> ?",
            (translation_id, clean_length, best["id"]),
        )
        for row in candidates:
            rank = (-len(scripture_display_text(row["text"])), row["book_order"],
                    row["chapter"], row["verse"], row["id"])
            if rank < best_rank:
                best, best_rank = row, rank
        return best

    def preview_passage(self, abbreviation: str, verse_limit: int = 7, *, esther: bool = False, longest: bool = False, longest_verse_id: int | None = None) -> dict | None:
        """Return a small real passage for Appearance preview use.

        The selected translation owns the canon and book names.  Prefer the
        first chapter that can supply ``verse_limit`` rows, but gracefully use
        the first available chapter for partial/custom Bibles.  No OT/NT
        assumption is made. When ``esther`` is requested, return only Esther
        8:9 from this translation, or None if that verse is unavailable.
        Longest uses real installed text in any canon. Settings may supply the
        layout-ranked verse id; otherwise use character length as a fallback.
        """
        requested = str(abbreviation or "").strip().upper()
        try:
            limit = max(1, min(15, int(verse_limit)))
        except (TypeError, ValueError):
            limit = 7
        with closing(self.connect()) as db, db:
            if requested:
                translation = db.execute(
                    """SELECT id, abbreviation, name, language, language_code, direction
                       FROM translations WHERE upper(abbreviation) = ? LIMIT 1""",
                    (requested,),
                ).fetchone()
            else:
                translation = db.execute(
                    """SELECT id, abbreviation, name, language, language_code, direction
                       FROM translations ORDER BY is_demo, language, name LIMIT 1"""
                ).fetchone()
            if not translation:
                return None
            translation_id = int(translation["id"])
            if longest:
                chapter = self._longest_preview_verse(db, translation_id, longest_verse_id)
                limit = 1
            elif esther:
                chapter = db.execute(
                    """SELECT book_code, book_name, chapter FROM verses
                       WHERE translation_id = ? AND book_code = 'EST'
                       AND chapter = 8 AND verse = 9 LIMIT 1""",
                    (translation_id,),
                ).fetchone()
            else:
                chapter = db.execute(
                    """SELECT book_code, book_name, book_order, chapter, COUNT(*) AS verse_count
                       FROM verses WHERE translation_id = ?
                       GROUP BY book_code, book_name, book_order, chapter
                       HAVING COUNT(*) >= ?
                       ORDER BY book_order, chapter LIMIT 1""",
                    (translation_id, limit),
                ).fetchone()
                if chapter is None:
                    chapter = db.execute(
                        """SELECT book_code, book_name, book_order, chapter, COUNT(*) AS verse_count
                           FROM verses WHERE translation_id = ?
                           GROUP BY book_code, book_name, book_order, chapter
                           ORDER BY book_order, chapter LIMIT 1""",
                        (translation_id,),
                    ).fetchone()
            if chapter is None:
                return None
            rows = list(
                db.execute(
                    """SELECT book_name, chapter, verse, verse_label, text, paragraph_start
                       FROM verses WHERE translation_id = ? AND book_code = ? AND chapter = ?
                       AND (? = 0 OR verse = 9) AND (? IS NULL OR id = ?) ORDER BY verse LIMIT ?""",
                    (
                        translation_id,
                        str(chapter["book_code"]),
                        int(chapter["chapter"]),
                        int(esther),
                        int(chapter["id"]) if longest else None,
                        int(chapter["id"]) if longest else None,
                        limit,
                    ),
                )
            )
        if not rows:
            return None
        actual_start = int(rows[0]["verse"])
        actual_end = int(rows[-1]["verse"])
        book_name = str(rows[0]["book_name"])
        chapter_number = int(rows[0]["chapter"])
        suffix = str(actual_start) if actual_start == actual_end else f"{actual_start}–{actual_end}"
        return {
            "type": "bible",
            "translation": str(translation["abbreviation"]),
            "translation_name": str(translation["name"]),
            "translation_id": translation_id,
            "language": str(translation["language"]),
            "language_code": str(translation["language_code"]),
            "direction": str(translation["direction"] or "ltr"),
            "book_code": str(chapter["book_code"]),
            "chapter": chapter_number,
            "verse_start": actual_start,
            "verse_end": actual_end,
            "reference": f"{book_name} {chapter_number}:{suffix}",
            "verses": [dict(row, text=scripture_display_text(row["text"])) for row in rows],
        }

    def expand_passage_for_navigation(self, item: dict, *, installation=None, cached_only=False) -> dict:
        """Return a live-only Bible item with all selected chapters available.

        The queued/service-plan occurrence remains the operator's planned range.
        This method expands only the live renderer/navigation copy so Up/Down can
        move before or after that range without rebuilding the scene.  If the
        referenced Bible is no longer installed, return the captured planned
        verses unchanged so saved Service Plans remain usable offline.
        """
        expanded = dict(item)
        if str(item.get("type", "bible")).casefold() != "bible":
            return expanded

        def saved_passage_for_display() -> dict:
            # Saved rows may outlive the installed Bible. Clean only copies;
            # a live take or queue thumbnail must leave the snapshot intact.
            verses = item.get("verses")
            if isinstance(verses, list):
                expanded["verses"] = [
                    dict(verse) if isinstance(verse, dict) else verse for verse in verses
                ]
                sanitize_passage_item({"verses": expanded["verses"]})
            if installation is not None or cached_only or item.get(PACKAGED_BIBLE_UNAVAILABLE):
                expanded[PACKAGED_BIBLE_UNAVAILABLE] = True
                for field in ("navigation_expanded", "navigation_verse_start", "navigation_verse_end"):
                    expanded.pop(field, None)
                expanded["navigation_home_index"] = 0
                expanded["initial_active_verse_index"] = 0
            self._restore_passage_cursor(expanded)
            return expanded

        if cached_only or item.get(PACKAGED_BIBLE_UNAVAILABLE):
            return saved_passage_for_display()

        abbreviation = str(item.get("translation", "")).strip()
        book_code = str(item.get("book_code", "")).strip().upper()
        selection = saved_verse_selection(item.get("verse_selection"))
        try:
            chapter = int(item.get("chapter", 0) or 0)
            chapter_end = int(item.get("chapter_end", chapter) or chapter)
            planned_start = int(item.get("verse_start", 0) or 0)
            if not book_code or any(not 0 <= number <= 2**63 - 1 for number in (chapter, chapter_end)):
                return saved_passage_for_display()
            with closing(self.connect()) as db, db:
                db.execute("BEGIN")
                translation = self._passage_translation(db, abbreviation, installation)
                if translation is None:
                    return saved_passage_for_display()
                translation_id = translation["id"]
                if selection is None:
                    available = self._source_rows(db, translation_id, book_code, chapter, chapter_end)
                    captured = item.get("verses", [])
                    first = captured[0] if isinstance(captured, list) and captured else {}
                    identity = verse_identity(first)
                    selected_rows = available
                else:
                    available = self._selection_rows(db, translation_id, book_code, selection)
                    _resolved, selected_rows = resolve_selection(selection, available)
                    identity = verse_identity(selected_rows[0])
                    if selection.kind == "source_range" and chapter != chapter_end:
                        chapters = {row["chapter"] for row in selected_rows}
                        available = [row for row in available if row["chapter"] in chapters]
            expected = {verse_identity(row) for row in item.get("verses", [])} - {None}
            if not expected.issubset({verse_identity(row) for row in selected_rows}):
                return saved_passage_for_display()
            if not available or not {chapter, chapter_end}.issubset({row["chapter"] for row in available}):
                return saved_passage_for_display()
        except (KeyError, ValueError, TypeError, OverflowError, sqlite3.Error):
            return saved_passage_for_display()

        verses = [self._detached_verse(row) for row in available]
        home_index = verse_index(verses, identity)
        if home_index is None:
            home_index = next((index for index, row in enumerate(verses)
                               if (row["chapter"], row["verse"]) == (chapter, planned_start)), 0)
        first_verse = min(row["verse"] for row in verses if row["chapter"] == chapter)
        last_verse = max(row["verse"] for row in verses if row["chapter"] == chapter_end)
        expanded["verses"] = verses
        expanded["navigation_home_index"] = home_index
        expanded["navigation_verse_start"] = first_verse
        expanded["navigation_verse_end"] = last_verse
        expanded["navigation_expanded"] = (
            first_verse != int(item.get("verse_start", first_verse) or first_verse)
            or last_verse != int(item.get("verse_end", last_verse) or last_verse)
            or len(verses) != len(item.get("verses", []))
        )
        self._restore_passage_cursor(expanded)
        return expanded

    @staticmethod
    def _restore_passage_cursor(item: dict) -> None:
        # New sessions use stable Chapter + Source Label. Keep index-only
        # sessions readable, and return Home if a marked row disappeared.
        identity = item.pop("initial_active_verse", None)
        if identity is not None:
            index = verse_index(item.get("verses", []), identity)
            item["initial_active_verse_index"] = (
                index if index is not None else item.get("navigation_home_index", 0)
            )

    def parallel_passage(
        self, item: dict, parallel_abbreviation: str, *, allow_empty=False, installation=None,
    ) -> dict | None:
        abbreviation = parallel_abbreviation
        book_code = str(item.get("book_code", "")).upper()
        if abbreviation == "ORIGINAL":
            if book_code in OLD_TESTAMENT_BOOK_CODES:
                abbreviation = "WLC"
            elif book_code in NEW_TESTAMENT_BOOK_CODES:
                abbreviation = "TR"
            else:
                # Deuterocanonical/other books do not belong to the built-in
                # WLC/TR pairing. Treat them as primary-only just like any
                # other missing secondary book.
                return None
        try:
            first = int(item["chapter"])
            last = int(item.get("chapter_end", first) or first)
            start, end = int(item["verse_start"]), int(item["verse_end"])
            selection = saved_verse_selection(item.get("verse_selection"))
            scope = {}
            for verse in item.get("verses", []):
                scope.setdefault(verse["chapter"], []).extend(
                    verse_coverage(verse.get("verse_label", ""), verse["verse"])
                )
            cached_primary = item.get(PACKAGED_BIBLE_UNAVAILABLE)
            expanded = "navigation_verse_start" in item or "navigation_verse_end" in item
            whole_chapters = not cached_primary and (
                expanded or (selection is not None and selection.kind == "whole_chapter")
            )
            if scope and not cached_primary and not whole_chapters and (
                selection is None or not selection.kind.endswith("_point")
            ):
                # A range can include secondary-only records between its
                # boundaries. A point with a list label keeps its exact union.
                if selection is not None and selection.kind == "numeric_range":
                    scope[first].append((start, start))
                    scope[last].append((end, end))
                scope = {chapter: [(min(lo for lo, _ in spans), max(hi for _, hi in spans))]
                         for chapter, spans in scope.items()}
            chapters = tuple(scope)
            with closing(self.connect()) as db, db:
                db.execute("BEGIN")
                translation = self._passage_translation(db, abbreviation, installation)
                if translation is None:
                    return None
                translation_id = translation["id"]
                if not scope:
                    if cached_primary:
                        return None
                    return self._numeric_passage(db, translation, book_code, first, start, end, last)
                placeholders = ",".join("?" for _ in chapters)
                offered = list(db.execute(
                    f"""SELECT book_name, chapter, verse, verse_label, text, paragraph_start
                        FROM verses WHERE translation_id=? AND book_code=? AND chapter IN ({placeholders})
                        ORDER BY source_position""",
                    (translation_id, book_code, *chapters),
                ))
                if not offered and (
                    not allow_empty or not db.execute(
                        "SELECT 1 FROM verses WHERE translation_id = ? AND book_code = ? LIMIT 1",
                        (translation_id, book_code),
                    ).fetchone()
                ):
                    return None
            if not whole_chapters:
                offered = [
                    row for row in offered if overlaps(
                        verse_coverage(row["verse_label"], row["verse"]), scope[row["chapter"]],
                    )
                ]
            if not offered and not allow_empty:
                return None
            reference = ""
            if offered:
                book_name = offered[0]["book_name"]
                if selection is not None and selection.kind.startswith("source_"):
                    # Exact notation belongs to the primary edition.
                    first, start = min((row["chapter"], row["verse"]) for row in offered)
                    last, end = max((row["chapter"], row["verse"]) for row in offered)
                if first != last:
                    reference = f"{book_name} {first}:{start}-{last}:{end}"
                elif ":" not in str(item.get("reference", "")):
                    reference = f"{book_name} {first}"
                else:
                    suffix = str(start) if start == end else f"{start}–{end}"
                    reference = f"{book_name} {first}:{suffix}"
            return {
                "type": "bible", "translation": translation["abbreviation"],
                "translation_name": translation["name"], "language": translation["language"],
                "language_code": translation["language_code"], "direction": translation["direction"],
                "book_code": book_code, "chapter": first, "chapter_end": last,
                "verse_start": start, "verse_end": end, "reference": reference,
                "verses": [self._detached_verse(row) for row in offered],
            }
        except (KeyError, ValueError, TypeError, OverflowError, sqlite3.Error):
            return None

    def replace_translation(
        self, metadata: dict, rows: Iterable[tuple], *, preserve_source_order: bool = False,
    ) -> int:
        abbreviation = str(metadata.get("abbreviation", "BIBLE")).strip().upper()
        prepared = self._prepare_verse_rows(abbreviation, rows, preserve_source_order)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._store_translation(db, abbreviation, metadata, prepared)

    @staticmethod
    def _prepare_verse_rows(abbreviation, rows, preserve_source_order):
        if not abbreviation:
            raise DownloadValidationError("An abbreviation is required.")
        prepared = list(rows)
        if not prepared:
            raise DownloadValidationError("No usable verses were found.")
        seen = {}
        for position, row in enumerate(prepared, start=1):
            _record_verse(seen, row[0], row[3], row[5], ("stored_row", abbreviation, position))
        if not preserve_source_order:
            prepared.sort(key=lambda row: row[2])
        return prepared

    def _store_translation(self, db, abbreviation, metadata, prepared):
        requested_replacement = int(metadata.get("_replace_translation_id", 0) or 0)
        package_checksum = str(metadata.get("package_checksum", ""))
        existing = db.execute(
            "SELECT id, is_demo FROM translations WHERE abbreviation = ?",
            (abbreviation,),
        ).fetchone()
        values = (
            str(metadata.get("name", abbreviation)), str(metadata.get("language", "Unknown")),
            str(metadata.get("source", "")), str(metadata.get("license", "")),
            str(metadata.get("source_id", "")), str(metadata.get("language_code", "")),
            "rtl" if str(metadata.get("direction", "ltr")) == "rtl" else "ltr",
            str(metadata.get("rights_status", "unknown")), str(metadata.get("rights_url", "")),
            str(metadata.get("source_format", "")), str(metadata.get("scope", "Custom portions")),
            int(bool(metadata.get("user_supplied", True))), datetime.now(timezone.utc).isoformat(),
            package_checksum,
        )
        if existing:
            translation_id = int(existing["id"])
            if requested_replacement != translation_id:
                raise DownloadValidationError(
                    f"The abbreviation {abbreviation} is already installed. "
                    "Confirm Reinstall / Repair or choose another abbreviation."
                )
            db.execute("DELETE FROM verses WHERE translation_id = ?", (translation_id,))
            db.execute(
                """UPDATE translations SET name=?, language=?, source=?, license=?, is_demo=0,
                   source_id=?, language_code=?, direction=?, rights_status=?, rights_url=?,
                   source_format=?, scope=?, user_supplied=?, installed_at=?, package_checksum=?
                   WHERE id=?""",
                (*values, translation_id),
            )
        else:
            if requested_replacement:
                raise DownloadValidationError("The Bible selected for replacement is no longer installed.")
            cursor = db.execute(
                """INSERT INTO translations
                   (abbreviation, name, language, source, license, is_demo, source_id,
                    language_code, direction, rights_status, rights_url, source_format,
                    scope, user_supplied, installed_at, package_checksum)
                   VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (abbreviation, *values),
            )
            translation_id = int(cursor.lastrowid)
        db.executemany(
            """INSERT INTO verses
               (translation_id, book_code, book_name, book_order, chapter, verse,
                verse_label, text, paragraph_start, source_position)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ((translation_id, *row, position) for position, row in enumerate(prepared, start=1)),
        )
        fingerprint = self._translation_fingerprint_from_db(
            db,
            translation_id,
        )
        db.execute(
            """UPDATE translations
               SET content_fingerprint = ?
               WHERE id = ?""",
            (fingerprint, translation_id),
        )
        return translation_id

    @staticmethod
    def exact_packaged_bible_matches(metadata, rows, expected_metadata, expected_rows) -> bool:
        return (metadata.get("direction", "ltr") == expected_metadata.get("direction", "ltr")
                and all(left == right for left, right in zip_longest(rows, expected_rows)))

    @staticmethod
    def _packaged_match(db, installed, metadata, rows, claimed):
        """Require stored order, literal rows, and reading direction for reuse."""
        digest = metadata["content_fingerprint"]
        abbreviation = metadata["abbreviation"]
        direction = metadata.get("direction", "ltr")
        for candidate in sorted(installed, key=lambda row: row["abbreviation"] != abbreviation):
            if candidate["id"] in claimed or candidate["direction"] != direction:
                continue
            if (candidate["content_fingerprint"] not in ("", digest)
                    and candidate["abbreviation"] != abbreviation):
                continue
            offered = (tuple(row) for row in BibleDatabase._packaged_verse_rows(db, candidate["id"]))
            if BibleDatabase.exact_packaged_bible_matches(
                dict(candidate), offered, metadata, rows,
            ):
                return candidate
        return None

    def match_packaged_bibles(self, assets: list[dict]) -> dict[str, str]:
        """Resolve matching Host editions without installing or changing them."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            installed = db.execute("SELECT * FROM translations ORDER BY id").fetchall()
            resolved, claimed = {}, set()
            for asset in assets:
                match = self._packaged_match(db, installed, asset["metadata"], asset["rows"], claimed)
                if match is not None:
                    resolved[asset["asset_id"]] = match["abbreviation"]
                    claimed.add(match["id"])
        return resolved

    def install_packaged_bibles(self, assets: list[dict], *, reuse_matching: bool) -> dict[str, str]:
        """Install the validated bundle in one transaction without replacement."""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            installed = db.execute("SELECT * FROM translations ORDER BY id").fetchall()
            reserved = {row["abbreviation"].casefold() for row in installed}
            # Preserve available initials belonging to another incoming asset.
            incoming = {asset["metadata"]["abbreviation"].casefold() for asset in assets}
            resolved, claimed = {}, set()
            for asset in assets:
                metadata = dict(asset["metadata"])
                metadata.pop("_replace_translation_id", None)
                # The embedded rows verify Scripture, not the original
                # upstream ZIP bytes. Do not register that claimed checksum
                # for catalog matching on a newly installed copy.
                metadata.pop("package_checksum", None)
                abbreviation = metadata["abbreviation"]
                rows = self._prepare_verse_rows(abbreviation, asset["rows"], True)
                match = self._packaged_match(db, installed, metadata, rows, claimed) if reuse_matching else None
                if match is not None:
                    target = match["abbreviation"]
                    claimed.add(match["id"])
                else:
                    target = abbreviation
                    suffix = 1
                    while target.casefold() in reserved or (suffix > 1 and target.casefold() in incoming):
                        target = f"{abbreviation}({suffix})"
                        suffix += 1
                    self._store_translation(db, target, metadata, rows)
                    reserved.add(target.casefold())
                resolved[asset["asset_id"]] = target
            return resolved

    @staticmethod
    def _import_sources(
        path: Path, extensions: tuple[str, ...], *, allow_directory: bool = False,
    ) -> Iterator[tuple[str, str, str]]:
        """Yield filename, diagnostic location and text for each source member."""
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                for index, member in enumerate(archive.infolist(), start=1):
                    if not member.is_dir() and member.filename.lower().endswith(extensions):
                        location = BibleMessage(
                            "bible_import_location.archive_member", "{archive}/{member} (member {member_index})",
                            archive=path.name, member=member.filename, member_index=index,
                        )
                        yield member.filename, location, archive.read(member).decode(
                            "utf-8-sig", errors="replace",
                        )
        elif allow_directory and path.is_dir():
            sources = sorted(
                (source for source in path.rglob("*") if source.suffix.lower() in extensions),
                key=lambda source: (source.name.casefold(), source.relative_to(path).as_posix()),
            )
            for source in sources:
                yield source.name, str(source.relative_to(path)), source.read_text(
                    encoding="utf-8-sig", errors="replace",
                )
        else:
            yield path.name, path.name, path.read_text(encoding="utf-8-sig", errors="replace")

    def import_usfm(self, path: Path, metadata: dict) -> int:
        path = Path(path)
        rows: list[tuple] = []
        seen = {}
        sources = self._import_sources(path, (".usfm", ".sfm"), allow_directory=True)
        for index, (filename, location, text) in enumerate(sources, start=1):
            order = _source_book_order(filename, index) if path.is_dir() or location != path.name else 1
            rows.extend(self._parse_usfm(
                text, book_order=order, seen=seen,
                origin=BibleMessage(
                    "bible_import_location.source", "{abbreviation} {source}",
                    abbreviation=metadata.get("abbreviation", "USFM"), source=location,
                ),
            ))
        return self.replace_translation(dict(metadata, source_format="USFM"), rows)

    def import_usfx(self, path: Path, metadata: dict) -> int:
        rows: list[tuple] = []
        seen = {}
        for _, location, text in self._import_sources(Path(path), (".xml", ".usfx")):
            rows.extend(self._parse_usfx(
                text, seen=seen, origin=BibleMessage(
                    "bible_import_location.source", "{abbreviation} {source}",
                    abbreviation=metadata.get("abbreviation", "USFX"), source=location,
                ),
            ))
        # book_order is legacy metadata local to a document. The accumulated
        # rows already carry the source sequence across archive members.
        return self.replace_translation(dict(metadata, source_format="USFX"), rows, preserve_source_order=True)

    def import_vpl(self, path: Path, metadata: dict) -> int:
        rows: list[tuple] = []
        seen = {}
        for _, location, text in self._import_sources(Path(path), (".txt", ".vpl", ".csv")):
            rows.extend(self._parse_vpl(
                text, seen=seen, origin=BibleMessage(
                    "bible_import_location.source", "{abbreviation} {source}",
                    abbreviation=metadata.get("abbreviation", "VPL"), source=location,
                ),
            ))
        return self.replace_translation(dict(metadata, source_format="VPL"), rows)

    def import_reference_json(self, json_path: Path, metadata: dict | None = None) -> int:
        def unique_keys(pairs):
            mapping = {}
            for key, value in pairs:
                if key in mapping:
                    raise DownloadValidationError(
                        "Repeated Bible reference {reference} in {file}.",
                        reference=key, file=Path(json_path).name,
                    )
                mapping[key] = value
            return mapping

        data = json.loads(Path(json_path).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object keyed by references such as 'John 3:16'.")
        rows = []
        for reference, value in data.items():
            match = re.match(r"^(.+?)\s+(\d+):(\d+)$", reference.strip())
            if not match or not isinstance(value, str):
                continue
            book_name, chapter, verse = match.groups()
            book = _book_from_name(book_name)
            if not book:
                continue
            code, canonical_name = book
            text = value.strip()
            paragraph = text.startswith("#")
            text = text.lstrip("# ").strip().replace("[", "").replace("]", "")
            rows.append((code, canonical_name, BOOK_ORDER.get(code, 999), int(chapter), int(verse), verse, text, int(paragraph)))
        supplied = metadata or {
            "abbreviation": "CUSTOM", "name": "Custom Bible Collection", "language": "Unknown",
            "source": str(json_path), "license": "User supplied; verify permission to use this text.",
            "rights_status": "user_supplied", "scope": "Custom portions", "user_supplied": True,
        }
        supplied = dict(supplied)
        supplied["source_format"] = "JSON"
        return self.replace_translation(supplied, rows)

    def import_manual(
        self, path: Path, source_format: str, metadata: dict,
        replace_translation_id: int | None = None, checksum: str = "",
    ) -> int:
        source_format = source_format.upper()
        metadata = dict(metadata)
        metadata["package_checksum"] = str(checksum or metadata.get("package_checksum", "") or package_sha256(path))
        if replace_translation_id is not None:
            metadata["_replace_translation_id"] = int(replace_translation_id)
        if source_format == "USFM":
            return self.import_usfm(path, metadata)
        if source_format == "USFX":
            return self.import_usfx(path, metadata)
        if source_format in {"VPL", "VERSE-PER-LINE"}:
            return self.import_vpl(path, metadata)
        if source_format == "JSON":
            return self.import_reference_json(path, metadata)
        if source_format == "SQL":
            raise ValueError("SQL import profiles are reserved for a later update. Export to USFM, USFX, VPL, or JSON for now.")
        raise ValueError(f"Unsupported Bible format: {source_format}")

    def _parse_usfm(
        self, source: str, *, book_order: int | None = None,
        seen: dict | None = None, origin: str = "USFM",
    ) -> list[tuple]:
        identity = _usfm_book_identity(source)
        if identity is None:
            if re.search(r"(?m)^\s*\\v(?:\s|$)", source):
                raise DownloadValidationError("Missing USFM book identifier in {file}.", file=origin)
            return []
        book_code, book_name = identity
        seen = {} if seen is None else seen
        order = int(book_order or BOOK_ORDER.get(book_code, 999))
        rows: list[tuple] = []
        chapter = 0
        current_verse: int | None = None
        current_label = ""
        location = origin
        current_parts: list[str] = []
        paragraph_start = False
        pending_paragraph = False

        def flush() -> None:
            nonlocal current_verse, current_label, current_parts, paragraph_start
            if current_verse is None:
                return
            text = _clean_usfm_text(_without_usfm_numbering(" ".join(current_parts), location))
            rows.append((book_code, book_name, order, chapter, current_verse,
                         current_label, text, int(paragraph_start)))
            current_verse = None
            current_label = ""
            current_parts = []
            paragraph_start = False

        for line_number, raw_line in enumerate(source.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            marker_match = re.match(r"^\\([a-zA-Z0-9-]+)\s*(.*)$", line)
            if marker_match:
                marker, rest = marker_match.groups()
                if marker == "c":
                    flush()
                    fields = rest.split(maxsplit=1)
                    chapter = _chapter_number(fields[0] if fields else "", ("line", origin, line_number))
                    pending_paragraph = True
                elif marker == "v":
                    flush()
                    fields = rest.split(maxsplit=1)
                    current_label = fields[0] if fields else ""
                    location = ("line", origin, line_number)
                    current_verse = _verse_anchor(current_label, location)
                    _record_verse(seen, book_code, chapter, current_label, location)
                    current_parts = fields[1:]
                    paragraph_start = pending_paragraph
                    pending_paragraph = False
                elif marker in _NUMBERING_MARKERS:
                    if marker in {"va", "vp"} and current_verse is not None:
                        current_parts.append(line)
                elif marker in PARAGRAPH_MARKERS:
                    pending_paragraph = True
                    if current_verse is not None and rest:
                        current_parts.append(rest)
                elif current_verse is not None:
                    current_parts.append(line)
            elif current_verse is not None:
                current_parts.append(line)
        flush()
        return rows

    @staticmethod
    def _xml_events(element: ET.Element) -> Iterator[tuple[str, object]]:
        if element.tag.rsplit("}", 1)[-1].lower() in _NUMBERING_MARKERS:
            return
        yield "start", element
        if element.text:
            yield "text", element.text
        for child in element:
            yield from BibleDatabase._xml_events(child)
            if child.tail:
                yield "text", child.tail
        yield "end", element

    def _parse_usfx(
        self, source: str, *, seen: dict | None = None, origin: str = "USFX",
    ) -> list[tuple]:
        try:
            root = ET.fromstring(source)
        except ET.ParseError as error:
            raise DownloadValidationError(f"Invalid USFX XML: {error}") from error
        rows: list[tuple] = []
        book_code = ""
        book_name = ""
        book_order = 0
        seen = {} if seen is None else seen
        verse_element = 0
        chapter = 0
        current_verse: int | None = None
        current_label = ""
        parts: list[str] = []
        paragraph_start = False
        pending_paragraph = True

        def local(tag: str) -> str:
            return tag.rsplit("}", 1)[-1].lower()

        def flush() -> None:
            nonlocal current_verse, current_label, parts, paragraph_start
            if current_verse is None or not book_code:
                return
            text = re.sub(r"\s+", " ", " ".join(parts)).strip()
            rows.append((book_code, book_name or BOOK_CODE_TO_NAME.get(book_code, book_code),
                         book_order or BOOK_ORDER.get(book_code, 999),
                         chapter, current_verse, current_label, text, int(paragraph_start)))
            current_verse = None
            current_label = ""
            parts = []
            paragraph_start = False

        for kind, value in self._xml_events(root):
            if kind == "text":
                if current_verse is not None and str(value).strip():
                    parts.append(str(value))
                continue
            element = value
            assert isinstance(element, ET.Element)
            tag = local(element.tag)
            if kind == "start":
                if tag == "book":
                    flush()
                    candidate = str(element.attrib.get("id") or element.attrib.get("code") or "").upper()
                    if re.fullmatch(r"[0-9A-Z]{3}", candidate):
                        book_code = candidate
                        book_order += 1
                        book_name = str(
                            element.attrib.get("name")
                            or element.attrib.get("toc2")
                            or BOOK_CODE_TO_NAME.get(candidate, candidate)
                        ).strip()
                    else:
                        book_code = ""
                elif tag in {"c", "chapter"}:
                    flush()
                    number = str(element.attrib.get("id") or element.attrib.get("number") or "")
                    chapter = _chapter_number(number, origin)
                    pending_paragraph = True
                elif tag in {"v", "verse"}:
                    flush()
                    verse_element += 1
                    label = str(element.attrib.get("id") or element.attrib.get("number") or "")
                    location = ("verse_element", origin, verse_element)
                    if not book_code:
                        raise DownloadValidationError(
                            "Missing USFX book identifier at {location}.", location=_location_message(location),
                        )
                    current_verse = _verse_anchor(label, location)
                    _record_verse(seen, book_code, chapter, label, location)
                    current_label = label
                    paragraph_start = pending_paragraph
                    pending_paragraph = False
                elif tag in PARAGRAPH_MARKERS or tag in {"p", "para"}:
                    pending_paragraph = True
        flush()
        return rows

    def _parse_vpl(
        self, source: str, *, seen: dict | None = None, origin: str = "VPL",
    ) -> list[tuple]:
        rows: list[tuple] = []
        seen = {} if seen is None else seen
        for line_number, raw in enumerate(source.splitlines(), start=1):
            line = raw.strip().lstrip("\ufeff")
            if not line or line.startswith(("#", ";")):
                continue
            match = re.match(r"^(.+?)\s+(\d+):(\S+)(?:\s+(.*))?$", line)
            if not match:
                match = re.match(r"^([0-9A-Z]{3})[\t ]+(\d+)[\t ,:]+(\S+)(?:[\t ]+(.*))?$", line)
            if not match:
                continue
            book_value, chapter, label, text = match.groups()
            book = _book_from_name(book_value)
            if not book:
                continue
            code, name = book
            chapter = int(chapter)
            location = ("line", origin, line_number)
            anchor = _verse_anchor(label, location, bridges=False)
            _record_verse(seen, code, chapter, label, location)
            rows.append((code, name, BOOK_ORDER.get(code, 999), chapter, anchor,
                         label, re.sub(r"\s+", " ", text or "").strip(), 0))
        return rows
