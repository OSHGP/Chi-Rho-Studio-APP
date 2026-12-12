from __future__ import annotations

import csv
import io
import os
import re
from collections.abc import Iterator
from itertools import chain, islice
from pathlib import Path

from .book_data import OLD_TESTAMENT_BOOK_CODES, NEW_TESTAMENT_BOOK_CODES
from .bible_alignment import shared_coverage
from .reference_parser import (
    has_reference_passage_syntax, parse_verse_selection, reference_error_text,
    saved_verse_selection, split_reference,
)


class BibleReferenceImportError(ValueError):
    """Raised when a pastor reference file cannot be read or understood."""

    def __init__(self, message: str, *, key: str = "", **values):
        self.key = key
        self.message = message
        self.values = values
        super().__init__(message.format(**values) if values else message)

    def translated(self, translate=None) -> str:
        if self.key and callable(translate):
            return str(translate(f"bible_reference_import.{self.key}", self.message, **self.values))
        return str(self)


_REFERENCE_HEADERS = {
    "reference",
    "bible reference",
    "scripture",
    "scripture reference",
    "verse reference",
    "passage reference",
}
_BOOK_HEADERS = {"book", "bible book", "book name"}
_CHAPTER_HEADERS = {"chapter", "chap"}
_VERSE_HEADERS = {"verse", "verses", "range", "verse range", "passage"}
_PRIMARY_HEADERS = {
    "translation",
    "translation 1",
    "primary translation",
    "version",
    "version 1",
    "bible version",
}
_SECONDARY_HEADERS = {
    "translation 2",
    "secondary translation",
    "parallel translation",
    "version 2",
    "parallel version",
}
_LAYOUT_HEADERS = {"layout", "parallel layout", "display layout"}
_NOTES_HEADERS = {"note", "notes", "comment", "comments"}
_OPENING_PASSAGE_HEADERS = {"opening passage"}
_TYPE_HEADERS = {"type", "content type"}
_ALL_HEADERS = (
    _REFERENCE_HEADERS
    | _BOOK_HEADERS
    | _CHAPTER_HEADERS
    | _VERSE_HEADERS
    | _PRIMARY_HEADERS
    | _SECONDARY_HEADERS
    | _LAYOUT_HEADERS
    | _NOTES_HEADERS
    | _TYPE_HEADERS
)


def _normalize_header(value: object) -> str:
    text = str(value or "").strip().casefold().replace("_", "-")
    text = re.sub(r"[-\s]+", " ", text)
    return text


def _read_text(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    if not data:
        return "", "UTF-8"

    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "UTF-8"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16"), "UTF-16"
        except UnicodeDecodeError as error:
            raise BibleReferenceImportError(
                "The UTF-16 reference file contains invalid text.", key="file_invalid_utf16"
            ) from error

    # Notepad normally writes a BOM for UTF-16, but also recognize simple
    # BOM-less UTF-16 by the alternating NUL-byte pattern. Check this before
    # UTF-8 because ASCII UTF-16 bytes technically decode as UTF-8 with NULs.
    if len(data) >= 4:
        even_nuls = data[0::2].count(0)
        odd_nuls = data[1::2].count(0)
        pairs = max(1, len(data) // 2)
        if odd_nuls / pairs >= 0.25 and even_nuls / pairs < 0.10:
            try:
                return data.decode("utf-16-le"), "UTF-16 LE"
            except UnicodeDecodeError:
                pass
        if even_nuls / pairs >= 0.25 and odd_nuls / pairs < 0.10:
            try:
                return data.decode("utf-16-be"), "UTF-16 BE"
            except UnicodeDecodeError:
                pass

    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass

    try:
        return data.decode("cp1252"), "Windows-1252"
    except UnicodeDecodeError as error:
        raise BibleReferenceImportError(
            "The reference file is not readable as UTF-8, UTF-16, or Windows text.", key="file_encoding_unreadable"
        ) from error


def _ignored_line(raw: str) -> bool:
    stripped = raw.strip()
    return not stripped or stripped.startswith(("#", "//"))


_BRACKETED_LABEL = re.compile(r"\[[^\[\]\r\n]+\]")
_DELIMITERS = ("\t", "|", ",", ";")


def _split_reference_marker(reference: str) -> tuple[str, bool]:
    reference = reference.strip()
    marked = reference.startswith("*") or reference.endswith("*")
    return reference.removeprefix("*").removesuffix("*").strip(), marked


def _normalize_tabbed_marker(line: str) -> str:
    if "\t" in line:
        reference, marked = _split_reference_marker(line)
        if marked and "\t" not in reference and has_reference_passage_syntax(reference):
            return f"{reference}*"
    return line


def _mask_reference_semicolons(line: str, marker: str) -> str:
    if ";" not in line:
        return line
    # Ignore delimiters inside exact verse labels while finding the first field.
    masked_labels = _BRACKETED_LABEL.sub(lambda match: "[" + "x" * (len(match[0]) - 2) + "]", line)
    first_field = re.split(r'[,|\t"]', masked_labels, maxsplit=1)[0]
    segments = first_field.split(";", 3)
    if len(segments) < 2 or not segments[0].rstrip()[-1:].isdigit():
        return line
    # A reference can have two chapter/verse separators in a cross-chapter range.
    for count in range(min(len(segments), 3), 1, -1):
        candidate = ";".join(segments[:count])
        reference, _marked = _split_reference_marker(candidate)
        if has_reference_passage_syntax(reference):
            return line[:len(candidate)].replace(";", marker) + line[len(candidate):]
    return line


def _is_passage(text: str) -> bool:
    try:
        parse_verse_selection(text)
    except ValueError:
        return False
    return True


def _detect_delimiter(
    lines: list[str], sample: list[str], known_headers: set[str], marker: str,
) -> tuple[str | None, bool]:
    sample_lines = [_BRACKETED_LABEL.sub("[label]", line.rstrip("\r\n")) for line in sample]
    # A recognizable delimited header defines column boundaries. Quoting
    # protects chapter/verse separators in a semicolon-delimited table.
    for delimiter in _DELIMITERS:
        try:
            cells = next(csv.reader(sample_lines[:1], delimiter=delimiter, skipinitialspace=True))
        except csv.Error:
            continue
        if len(cells) > 1 and _looks_like_header(cells, known_headers):
            return delimiter, True

    # Physical lines inside quotes can otherwise vote for a delimiter that
    # occurs only in the notes of a headerless CSV.
    if any('"' in line for line in sample_lines):
        multiline = []
        for delimiter in _DELIMITERS:
            try:
                records = _parse_cells(lines, delimiter, delimited_header=False, marker=marker)
                for line_number, row in islice((record for record in records if record[1]), 20):
                    if len(row) > 1 and any("\n" in cell or "\r" in cell for cell in row):
                        multiline.append((line_number, delimiter))
                        break
            except BibleReferenceImportError:
                continue
        if multiline:
            return min(multiline, key=lambda candidate: candidate[0])[1], False

    sample_lines = [_mask_reference_semicolons(_normalize_tabbed_marker(line), marker) for line in sample_lines]
    try:
        delimiter = csv.Sniffer().sniff("\n".join(sample_lines), delimiters=",\t|;").delimiter
        if any(len(row) > 1 for row in csv.reader(sample_lines, delimiter=delimiter, skipinitialspace=True)):
            return delimiter, False
    except csv.Error:
        pass
    counts = dict.fromkeys(_DELIMITERS, 0)
    for candidate in _DELIMITERS:
        try:
            rows = csv.reader(sample_lines, delimiter=candidate, skipinitialspace=True)
            counts[candidate] = sum(len(row) - 1 for row in rows if row)
        except csv.Error:
            continue
    candidate, count = max(counts.items(), key=lambda item: item[1])
    return (candidate if count else None), False


def _parse_cells(
    lines: list[str], delimiter: str | None, *, delimited_header: bool, marker: str,
) -> Iterator[tuple[int, list[str]]]:
    source = enumerate(lines, start=1)
    for line_number, raw in source:
        if _ignored_line(raw):
            yield line_number, []
            continue
        if delimiter is None and not raw.lstrip().startswith('"'):
            cells = [raw.strip()]
        else:
            row_delimiter = delimiter or ","
            try:
                # A list label is one part of a reference, even in a plain
                # text row with no surrounding CSV quotes.
                first_line = raw.rstrip("\r\n")
                masked = _BRACKETED_LABEL.sub(lambda match: match[0].replace(row_delimiter, marker), first_line)
                if not delimited_header:
                    masked = _normalize_tabbed_marker(masked)
                    if delimiter == ";":
                        masked = _mask_reference_semicolons(masked, marker)
                if delimiter is None:
                    masked = masked.lstrip()
                # Let the CSV reader consume continuations verbatim. The next
                # iteration starts at the first physical line of the next row.
                record = chain((masked + raw[len(first_line):],), (line for _, line in source))
                reader = csv.reader(record, delimiter=row_delimiter, skipinitialspace=True, strict=True)
                cells = [cell.replace(marker, row_delimiter) for cell in next(reader)]
            except csv.Error as error:
                raise BibleReferenceImportError(
                    "Line {line} could not be parsed: {detail}",
                    key="file_row_parse_failed", line=line_number, detail=str(error)
                ) from error
        yield line_number, cells


def _looks_like_header(cells: list[str], known_headers: set[str]) -> bool:
    normalized = [
        _normalize_header(cell) for cell in cells if str(cell).strip()
    ]
    if not normalized:
        return False
    structural = (
        _REFERENCE_HEADERS
        | _BOOK_HEADERS
        | _CHAPTER_HEADERS
        | _VERSE_HEADERS
        | _TYPE_HEADERS
    )
    if normalized[0] in structural:
        return True
    header_matches = [value for value in normalized if value in known_headers]
    return len(header_matches) >= 2 and any(
        value in structural for value in header_matches
    )


def _header_index(headers: list[str], aliases: set[str]) -> int | None:
    for index, value in enumerate(headers):
        if value in aliases:
            return index
    return None


def _cell(cells: list[str], index: int | None, *, strip: bool = True) -> str:
    if index is None or index < 0 or index >= len(cells):
        return ""
    return cells[index].strip() if strip else cells[index]


def _note_text(value: str) -> str:
    # Keep the established trimming of single-line entries, but leave the
    # whitespace and original line endings of multiline notes intact.
    return value if "\n" in value or "\r" in value else value.strip()


def _normalize_layout(value: str) -> str:
    normalized = re.sub(r"[-\s]+", "_", str(value or "").strip().casefold())
    if normalized in {"", "default", "current"}:
        return ""
    if normalized in {"side_by_side", "sidebyside", "side", "columns", "column"}:
        return "side_by_side"
    if normalized in {"stacked", "stack", "vertical", "top_bottom"}:
        return "stacked"
    raise BibleReferenceImportError(
        'Unsupported parallel layout "{layout}". Use stacked or side_by_side.',
        key="file_layout_unsupported", layout=value
    )


def _entry_from_header(
    line_number: int,
    cells: list[str],
    headers: list[str],
) -> dict | None:
    type_value = _cell(cells, _header_index(headers, _TYPE_HEADERS)).casefold()
    if type_value and type_value not in {"bible", "scripture", "verse", "verses"}:
        return None

    reference = _cell(cells, _header_index(headers, _REFERENCE_HEADERS))
    if not reference:
        book = _cell(cells, _header_index(headers, _BOOK_HEADERS))
        chapter = _cell(cells, _header_index(headers, _CHAPTER_HEADERS))
        verse = _cell(cells, _header_index(headers, _VERSE_HEADERS))
        if book and chapter and verse:
            reference = f"{book} {chapter}:{verse}"
        elif book and verse:
            reference = f"{book} {verse}"
        elif book and chapter:
            reference = f"{book} {chapter}"

    if not reference:
        raise BibleReferenceImportError(
            "Line {line} does not contain a Bible reference.",
            key="file_reference_missing", line=line_number
        )

    return {
        "line": line_number,
        "reference": reference,
        "translation": _cell(cells, _header_index(headers, _PRIMARY_HEADERS)).upper(),
        "translation_2": _cell(cells, _header_index(headers, _SECONDARY_HEADERS)).upper(),
        "layout": _normalize_layout(_cell(cells, _header_index(headers, _LAYOUT_HEADERS))),
        "notes": _note_text(_cell(cells, _header_index(headers, _NOTES_HEADERS), strip=False)),
    }


def _entry_without_header(line_number: int, cells: list[str]) -> dict:
    if not cells or not str(cells[0]).strip():
        raise BibleReferenceImportError(
            "Line {line} does not contain a Bible reference.",
            key="file_reference_missing", line=line_number
        )

    reference = str(cells[0]).strip()
    option_index = 1
    # Also accept headerless Book, Passage, Translation rows, or the more
    # spreadsheet-like Book, Chapter, Verse, Translation form.
    if len(cells) > 2 and re.fullmatch(r"\d+", str(cells[1]).strip()):
        verse_value = str(cells[2]).strip()
        if _is_passage(f"{cells[1].strip()}:{verse_value}"):
            reference = f"{reference} {str(cells[1]).strip()}:{verse_value}"
            option_index = 3
    if option_index == 1 and len(cells) > 1:
        passage_value = str(cells[1]).strip()
        if _is_passage(passage_value):
            reference = f"{reference} {passage_value}"
            option_index = 2

    return {
        "line": line_number,
        "reference": reference,
        "translation": (
            str(cells[option_index]).strip().upper()
            if len(cells) > option_index
            else ""
        ),
        "translation_2": (
            str(cells[option_index + 1]).strip().upper()
            if len(cells) > option_index + 1
            else ""
        ),
        "layout": _normalize_layout(
            cells[option_index + 2] if len(cells) > option_index + 2 else ""
        ),
        "notes": _note_text(_cell(cells, option_index + 3, strip=False)),
    }


BIBLE_REFERENCE_EXPORT_FIELDS = (
    "Reference",
    "Translation 1",
    "Translation 2",
    "Layout",
    "Notes",
    "Opening Passage",
)


def export_bible_references_csv(path: Path, queue: list[dict]) -> dict:
    """Export Bible queue occurrences in the same format accepted by the importer.

    Non-Bible queue items are intentionally omitted. The returned summary keeps
    the UI independent from the file writer and makes skipped-item reporting
    straightforward.
    """

    target = Path(path).expanduser().resolve()
    if target.suffix.casefold() != ".csv":
        target = target.with_suffix(".csv")

    rows: list[dict[str, str]] = []
    skipped = 0
    for item in queue:
        if not isinstance(item, dict) or str(item.get("type", "bible")).casefold() != "bible":
            skipped += 1
            continue

        reference = str(item.get("reference", "")).strip()
        if not reference:
            raise BibleReferenceImportError(
                "A Bible queue item has no reference and cannot be exported."
            )
        selection = saved_verse_selection(item.get("verse_selection"))
        if selection is not None:
            verses = item.get("verses", [])
            book = str(verses[0].get("book_name", "")).strip() if verses else ""
            if book:
                reference = f"{book} {selection.notation()}"

        display_mode = str(item.get("display_mode", "single") or "single").casefold()
        secondary = ""
        if display_mode == "original":
            secondary = "ORIGINAL"
        elif display_mode == "parallel":
            secondary = str(item.get("parallel_source", "")).strip()

        layout = ""
        if secondary:
            layout = str(item.get("parallel_layout", "stacked") or "stacked")
            if layout not in {"stacked", "side_by_side"}:
                layout = "stacked"

        rows.append(
            {
                "Reference": reference,
                "Translation 1": str(item.get("translation", "")).strip(),
                "Translation 2": secondary,
                "Layout": layout,
                "Notes": _note_text(str(item.get("notes", ""))),
                "Opening Passage": "*" if item.get("opening_passage") else "",
            }
        )

    if not rows:
        raise BibleReferenceImportError(
            "The queue does not contain any Bible passages to export."
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=BIBLE_REFERENCE_EXPORT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        temporary.replace(target)
    except (OSError, csv.Error, TypeError, ValueError) as error:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise BibleReferenceImportError(
            f"The Bible reference CSV could not be exported: {error}"
        ) from error

    return {
        "path": target,
        "rows": rows,
        "exported": len(rows),
        "skipped": skipped,
    }


def parse_bible_reference_file(path: Path) -> dict:
    """Parse a forgiving pastor-authored .csv or .txt reference list.

    Headerless rows use:
      reference, translation (optional), translation 2 (optional),
      layout (optional), notes (optional)

    A header may instead use Reference, or Book plus Verse/Chapter columns.
    A reference can start or end with *. A CSV header can name an alternative
    Opening Passage column. The first marked Bible row is the Opening Passage.
    Blank and comment lines between rows are ignored.
    """

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise BibleReferenceImportError("The reference file could not be found:\n\n{path}", key="file_not_found", path=str(source))
    suffix = source.suffix.casefold()
    if suffix not in {".csv", ".txt"}:
        raise BibleReferenceImportError("Choose a .csv or .txt Bible reference file.", key="file_type_invalid")

    try:
        text, encoding = _read_text(source)
    except OSError as error:
        raise BibleReferenceImportError("The reference file could not be opened: {detail}", key="file_open_failed", detail=str(error)) from error

    lines = io.StringIO(text, newline="").readlines()
    sample = list(islice((line for line in lines if not _ignored_line(line)), 20))
    if not sample:
        return {
            "path": source,
            "entries": [],
            "ignored_lines": len(lines),
            "skipped_non_bible": 0,
            "encoding": encoding,
            "delimiter": "",
            "had_header": False,
        }

    known_headers = _ALL_HEADERS
    if suffix == ".csv":
        known_headers = known_headers | _OPENING_PASSAGE_HEADERS
    delimiter_marker = "\x00"
    while delimiter_marker in text:
        delimiter_marker += "\x00"
    delimiter, delimited_header = _detect_delimiter(lines, sample, known_headers, delimiter_marker)
    rows = []
    ignored = 0
    records = _parse_cells(lines, delimiter, delimited_header=delimited_header, marker=delimiter_marker)
    for line_number, cells in records:
        if any(cell.strip() for cell in cells):
            rows.append((line_number, cells))
        else:
            ignored += 1
    had_header = bool(rows) and _looks_like_header(rows[0][1], known_headers)
    headers = [_normalize_header(value) for value in rows[0][1]] if had_header else []
    data_rows = rows[1:] if had_header else rows
    opening_column = _header_index(headers, _OPENING_PASSAGE_HEADERS) if suffix == ".csv" else None
    opening_found = False

    entries: list[dict] = []
    skipped_non_bible = 0
    for line_number, cells in data_rows:
        marker = ""
        if had_header:
            entry = _entry_from_header(line_number, cells, headers)
            if entry is None:
                skipped_non_bible += 1
                continue
            marker = _cell(cells, opening_column)
            if marker and marker != "*":
                raise BibleReferenceImportError(
                    'Line {line}: Unsupported Opening Passage marker "{marker}". Use * or leave the cell blank.',
                    key="file_opening_passage_marker", line=line_number, marker=marker,
                )
        else:
            entry = _entry_without_header(line_number, cells)
        entry["reference"], inline_marked = _split_reference_marker(entry["reference"])
        if (inline_marked or marker == "*") and not opening_found:
            entry["opening_passage"] = True
            opening_found = True
        entries.append(entry)

    delimiter_label = {
        None: "one reference per line",
        ",": "comma",
        "\t": "tab",
        "|": "pipe",
        ";": "semicolon",
    }.get(delimiter, delimiter or "")
    return {
        "path": source,
        "entries": entries,
        "ignored_lines": ignored,
        "skipped_non_bible": skipped_non_bible,
        "encoding": encoding,
        "delimiter": delimiter_label,
        "had_header": had_header,
    }


def _translated_message(translate, key: str, fallback: str, **values) -> str:
    if callable(translate):
        return str(translate(key, fallback, **values))
    try:
        return fallback.format(**values)
    except (KeyError, ValueError):
        return fallback


def localized_reference_delimiter(value: str, translate=None) -> str:
    names = {
        "one reference per line": "lines",
        "comma": "comma",
        "tab": "tab",
        "pipe": "pipe",
        "semicolon": "semicolon",
    }
    key = names.get(value)
    if not key:
        return value
    return _translated_message(
        translate, f"bible_reference_import.delimiters.{key}", value
    )


def _installed_translation_map(database) -> dict[str, str]:
    return {
        str(row["abbreviation"]).strip().upper(): str(row["abbreviation"]).strip()
        for row in database.translations()
        if str(row["abbreviation"]).strip()
    }


def _resolve_translation(
    installed: dict[str, str],
    requested: str,
    default_translation: str,
    line: int,
    *,
    secondary: bool,
    translate=None,
) -> str:
    value = str(requested or "").strip().upper()
    if not value and not secondary:
        value = str(default_translation or "").strip().upper()
    if not value:
        if secondary:
            return ""
        raise BibleReferenceImportError(
            _translated_message(
                translate,
                "bible_reference_import.no_default_translation",
                "Line {line}: no translation was supplied and no default Bible translation is configured.",
                line=line,
            )
        )
    actual = installed.get(value)
    if actual is None:
        raise BibleReferenceImportError(
            _translated_message(
                translate,
                "bible_reference_import.translation_missing",
                "Line {line}: Bible translation {translation} is not installed.",
                line=line,
                translation=value,
            )
        )
    return actual


def _resolve_book_and_range(database, reference: str, translation_id: int, line: int, translate=None):
    books = {str(book["book_code"]): str(book["book_name"]) for book in database.books(translation_id)}
    parts = split_reference(reference, books)
    book_code = next(code for code, name in books.items()
                     if " ".join(name.split()).casefold() == parts.book_name.casefold())

    if not parts.passage_text:
        raise BibleReferenceImportError(
            _translated_message(
                translate,
                "bible_reference_import.passage_required",
                "Line {line}: include a chapter or verse range after the Bible book.",
                line=line,
            )
        )

    chapter = parse_verse_selection(parts.passage_text).chapter

    if chapter not in database.chapters(translation_id, book_code):
        raise BibleReferenceImportError(
            _translated_message(
                translate,
                "bible_reference_import.chapter_missing",
                "Line {line}: chapter {chapter} is unavailable in this translation.",
                line=line,
                chapter=chapter,
            )
        )

    return database.select_passage(translation_id, book_code, parts.passage_text)


def resolve_bible_reference_entries(
    database,
    entries: list[dict],
    *,
    default_translation: str,
    default_parallel_layout: str = "stacked",
    original_ot_source: str = "WLC",
    original_nt_source: str = "TR",
    translate=None,
) -> dict:
    """Resolve parsed references into exact Bible queue occurrences.

    The complete list is validated before the caller changes the queue. When any
    row fails, a single error containing all row messages is raised.
    """

    installed = _installed_translation_map(database)
    items: list[dict] = []
    errors: list[str] = []
    default_used = 0

    for entry in entries:
        line = int(entry.get("line", 0) or 0)
        reference = str(entry.get("reference", "")).strip()
        if not str(entry.get("translation", "")).strip():
            default_used += 1
        try:
            if not reference:
                raise BibleReferenceImportError(
                    _translated_message(
                        translate,
                        "bible_reference_import.reference_required",
                        "Line {line}: a Bible reference is required.",
                        line=line,
                    )
                )
            primary = _resolve_translation(
                installed,
                str(entry.get("translation", "")),
                default_translation,
                line,
                secondary=False,
                translate=translate,
            )
            translation_id = database.translation_id(primary)
            item = _resolve_book_and_range(database, reference, translation_id, line, translate)
            book_code = item["book_code"]

            secondary_requested = str(entry.get("translation_2", "")).strip().upper()
            if secondary_requested == "ORIGINAL":
                secondary_translation = "ORIGINAL"
            else:
                secondary_translation = _resolve_translation(
                    installed,
                    secondary_requested,
                    default_translation,
                    line,
                    secondary=True,
                    translate=translate,
                )
            layout = str(
                entry.get("layout", "") or default_parallel_layout or "stacked"
            )
            if layout not in {"stacked", "side_by_side"}:
                layout = "stacked"

            if secondary_translation:
                if secondary_translation.upper() == primary.upper():
                    raise BibleReferenceImportError(
                        _translated_message(
                            translate,
                            "bible_reference_import.same_translation",
                            "Line {line}: Translation 2 must be different from the primary translation.",
                            line=line,
                        )
                    )
                lookup_translation = secondary_translation
                if secondary_translation == "ORIGINAL":
                    code = str(item.get("book_code", "")).upper()
                    if code in OLD_TESTAMENT_BOOK_CODES:
                        lookup_translation = str(original_ot_source or "")
                    elif code in NEW_TESTAMENT_BOOK_CODES:
                        lookup_translation = str(original_nt_source or "")
                    else:
                        lookup_translation = ""
                if secondary_translation == "ORIGINAL":
                    # Keep the existing explicit Biblical Source Texts import check.
                    parallel = database.parallel_passage(item, lookup_translation) if lookup_translation else None
                    if parallel is None or not shared_coverage(item["verses"], parallel["verses"]):
                        raise BibleReferenceImportError(
                            _translated_message(
                                translate,
                                "bible_reference_import.parallel_missing",
                                "Line {line}: {translation} does not contain the requested passage.",
                                line=line, translation=secondary_translation,
                            )
                        )
                else:
                    secondary_id = database.translation_id(lookup_translation)
                    if not database.has_book(secondary_id, book_code):
                        raise BibleReferenceImportError(
                            _translated_message(
                                translate,
                                "bible_reference_import.parallel_book_missing",
                                "Line {line}: {translation} does not contain {book}.",
                                line=line, translation=secondary_translation,
                                book=item["verses"][0]["book_name"],
                            )
                        )
                    parallel = database.parallel_passage(item, lookup_translation, allow_empty=True)
                if parallel is not None:
                    item["parallel"] = parallel
                item["display_mode"] = (
                    "original" if secondary_translation == "ORIGINAL" else "parallel"
                )
                item["parallel_source"] = secondary_translation
                item["parallel_layout"] = layout
            else:
                item["display_mode"] = "single"
                item["parallel_source"] = ""
                item["parallel_layout"] = layout

            notes = _note_text(str(entry.get("notes", "")))
            if notes:
                item["notes"] = notes
            if entry.get("opening_passage"):
                item["opening_passage"] = True
            items.append(item)
        except BibleReferenceImportError as error:
            errors.append(str(error))
        except (KeyError, TypeError, ValueError) as error:
            errors.append(
                _translated_message(
                    translate,
                    "bible_reference_import.reference_error",
                    "Line {line}: {error}",
                    line=line,
                    error=reference_error_text(error, translate),
                )
            )

    if errors:
        raise BibleReferenceImportError("\n".join(errors))
    return {"items": items, "default_used": default_used}
