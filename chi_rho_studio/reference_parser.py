from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping

from .book_data import BOOK_ALIASES, BOOK_CODE_TO_NAME


class ReferenceParseError(ValueError):
    """A reference validation error with translatable wording and values."""

    def __init__(self, key: str, message: str, **values):
        self.key = key
        self.message = message
        self.values = values
        super().__init__(message.format(**values))

    def translated(self, translate=None) -> str:
        if callable(translate):
            return str(translate(f"reference_parser.{self.key}", self.message, **self.values))
        return str(self)


def reference_error_text(error: Exception, translate=None) -> str:
    if isinstance(error, ReferenceParseError):
        return error.translated(translate)
    return str(error)


DASHES = "-–—"


@dataclass(frozen=True)
class ReferenceParts:
    book_name: str
    passage_text: str
    typed_book: str


@dataclass(frozen=True)
class PassageRange:
    chapter: int
    verse_start: int
    verse_end: int
    whole_chapter: bool = False
    open_ended: bool = False
    chapter_end: int | None = None


_CHAPTER_VERSE_SEPARATOR = r"[:.;]"
_ENDPOINT = r"(?:\[[^\[\]\r\n]+\]|\d+[a-z]?)"
_PASSAGE = re.compile(
    rf"(?P<chapter>\d+)(?:\s*{_CHAPTER_VERSE_SEPARATOR}\s*(?P<start>{_ENDPOINT})"
    rf"(?:\s*(?P<dash>[{DASHES}])\s*(?:(?P<chapter_end>\d+)\s*{_CHAPTER_VERSE_SEPARATOR}\s*)?"
    rf"(?P<end>{_ENDPOINT})?)?)?"
)
# Keep spelling inside brackets, including the original punctuation and spaces.
_REFERENCE = re.compile(rf"(.+?)\s*(\d+(?:\s*{_CHAPTER_VERSE_SEPARATOR}.*)?)")


def has_reference_passage_syntax(text: str) -> bool:
    """Recognize the shape of a book and passage without resolving the book."""
    match = _REFERENCE.fullmatch(text)
    return match is not None and _PASSAGE.fullmatch(match[2]) is not None


@dataclass(frozen=True)
class VerseSelection:
    kind: str
    chapter: int
    start: int | str | None = None
    chapter_end: int | None = None
    end: int | str | None = None

    def notation(self) -> str:
        if self.start is None:
            return str(self.chapter)
        exact = self.kind.startswith("source_")
        start = f"[{self.start}]" if exact else str(self.start)
        if self.kind.endswith("_point"):
            return f"{self.chapter}:{start}"
        end = "" if self.end is None else f"[{self.end}]" if exact else str(self.end)
        if self.chapter_end is not None and self.chapter_end != self.chapter:
            end = f"{self.chapter_end}:{end}"
        return f"{self.chapter}:{start}-{end}"

    def saved(self) -> dict:
        start = {"chapter": self.chapter}
        result = {"kind": self.kind, "start": start}
        if self.start is not None:
            key = "label" if self.kind.startswith("source_") else "number"
            start[key] = self.start
            if self.end is not None:
                result["end"] = {"chapter": self.chapter_end if self.chapter_end is not None else self.chapter, key: self.end}
        return result


def _mixed_endpoints():
    return ReferenceParseError(
        "exact_range_requires_brackets",
        "Use brackets on both endpoints of an exact range, such as Greek Esther 1:[12]-[12a].",
    )


def parse_verse_selection(passage_text: str) -> VerseSelection:
    text = passage_text.strip()
    match = _PASSAGE.fullmatch(text)
    if not match or (match["chapter_end"] is not None and match["end"] is None):
        raise ReferenceParseError(
            "reference_format",
            "Use a reference such as Genesis 1, Genesis 1:20, "
            "Genesis 1:20-22, or Genesis 1:20-."
        )
    chapter = int(match["chapter"])
    start = match["start"]
    if start is None:
        return VerseSelection("whole_chapter", chapter)
    end = match["end"]
    if not match["dash"]:
        if start.startswith("["):
            return VerseSelection("source_point", chapter, start[1:-1])
        if start[-1].isascii() and start[-1].isalpha():
            return VerseSelection("source_point", chapter, start)
        return VerseSelection("numeric_point", chapter, int(start))
    chapter_end = int(match["chapter_end"]) if match["chapter_end"] else chapter
    source_range = start.startswith("[")
    if not source_range and not start.isdecimal():
        raise _mixed_endpoints()
    if end is not None and (not end.startswith("[") if source_range else not end.isdecimal()):
        raise _mixed_endpoints()
    if source_range:
        return VerseSelection("source_range", chapter, start[1:-1], chapter_end,
                              end[1:-1] if end is not None else None)
    return VerseSelection("numeric_range", chapter, int(start), chapter_end,
                          int(end) if end is not None else None)


def saved_verse_selection(value: object) -> VerseSelection | None:
    """Read the optional logical selection stored in a Service Plan."""
    if not isinstance(value, dict):
        return None
    kind, start, end = value.get("kind"), value.get("start"), value.get("end")
    if not isinstance(kind, str) or not isinstance(start, dict) or type(start.get("chapter")) is not int:
        return None
    chapter = start["chapter"]
    if kind == "whole_chapter":
        return VerseSelection(kind, chapter)
    if kind not in {"source_point", "source_range", "numeric_point", "numeric_range"}:
        return None
    key = "label" if kind.startswith("source_") else "number"
    value_type = str if key == "label" else int
    if type(start.get(key)) is not value_type or start[key] == "":
        return None
    if kind.endswith("_point"):
        return VerseSelection(kind, chapter, start[key])
    if (not isinstance(end, dict) or type(end.get("chapter")) is not int
            or type(end.get(key)) is not value_type or end[key] == ""):
        return None
    return VerseSelection(kind, chapter, start[key], end["chapter"], end[key])


@dataclass(frozen=True)
class ReferenceProgress:
    book_name: str
    chapter: int | None = None
    verse_start: int | None = None
    verse_end: int | None = None
    open_ended: bool = False
    chapter_end: int | None = None
    selection: VerseSelection | None = field(default=None, compare=False)


def parse_reference_progress(text: str, available_books: Iterable[str] | Mapping[str, str]) -> ReferenceProgress:
    """Resolve as much of a reference as is safely available while typing.

    Unlike :func:`split_reference`, this accepts incomplete-but-useful forms
    such as ``Titus 2:`` and ``Titus 2:4-`` so the operator's detailed
    Book/Chapter/Verse selectors can follow Quick Add without committing an
    add/update action.
    """
    cleaned = _clean(text)
    if not cleaned:
        raise ReferenceParseError("start_typing", "Start typing a Bible book name.")

    # A complete reference follows the same grammar as Quick Add. Keep the
    # partial numeric path below for an unfinished chapter or range.
    try:
        parts = split_reference(text, available_books)
        selection = parse_verse_selection(parts.passage_text)
    except ValueError:
        selection = None
    if selection and selection.kind != "whole_chapter":
        if selection.kind.startswith("source_"):
            return ReferenceProgress(parts.book_name, selection.chapter, selection=selection)
        return ReferenceProgress(
            parts.book_name, selection.chapter, selection.start,
            selection.start if selection.kind == "numeric_point" else selection.end,
            open_ended=selection.kind == "numeric_range" and selection.end is None,
            chapter_end=selection.chapter_end if selection.chapter_end != selection.chapter else None,
            selection=selection,
        )

    # Prefer a trailing numeric passage when one exists. A leading number in
    # books such as 1 John remains part of the book fragment. Empty verse/end
    # groups deliberately represent an in-progress ``2:`` or ``2:4-``.
    match = re.fullmatch(
        rf"(.+?)\s*(\d+)(?:\s*{_CHAPTER_VERSE_SEPARATOR}\s*(\d*)"
        rf"(?:\s*[-–—]\s*(\d*)(?:\s*{_CHAPTER_VERSE_SEPARATOR}\s*(\d*))?)?)?",
        cleaned,
    )
    if match:
        typed_book, chapter_text, start_text, end_text, final_text = match.groups()
        book_name = resolve_book_name(_clean(typed_book), available_books)
        chapter = int(chapter_text)
        if not start_text:
            return ReferenceProgress(book_name, chapter=chapter)
        start = int(start_text)
        if final_text is not None:
            return ReferenceProgress(
                book_name, chapter, start,
                int(final_text) if final_text else None,
                chapter_end=int(end_text) if end_text else None,
            )
        if end_text is None:
            return ReferenceProgress(book_name, chapter, start, start)
        return ReferenceProgress(
            book_name, chapter, start,
            int(end_text) if end_text else None,
            open_ended=not bool(end_text),
        )
    return ReferenceProgress(book_name=resolve_book_name(cleaned, available_books))


def _clean(value: str) -> str:
    return " ".join(str(value).strip().split())


def _book_candidates(available_books: Iterable[str] | Mapping[str, str]) -> list[tuple[str, str]]:
    codes = available_books if isinstance(available_books, Mapping) else {}
    values = codes.values() if codes else available_books
    books = [_clean(book) for book in values if _clean(book)]
    names = {book.casefold(): book for book in books}
    candidates = dict(names)
    canonical_to_display = dict(names)
    for code, canonical in BOOK_CODE_TO_NAME.items():
        match = codes.get(code) or names.get(canonical.casefold())
        if match:
            canonical_to_display[canonical.casefold()] = _clean(match)
            candidates[canonical.casefold()] = _clean(match)
            candidates[code.casefold()] = _clean(match)
    for code, display in codes.items():
        candidates[code.casefold()] = _clean(display)
    for alias, canonical in BOOK_ALIASES.items():
        match = canonical_to_display.get(canonical.casefold())
        if match:
            candidates[_clean(alias).casefold()] = match
    return [(typed, canonical) for typed, canonical in candidates.items()]


def resolve_book_name(fragment: str, available_books: Iterable[str] | Mapping[str, str]) -> str:
    requested = _clean(fragment)
    if not requested:
        raise ReferenceParseError("start_typing", "Start typing a Bible book name.")

    folded = requested.casefold().replace(" ", "")
    candidates = [
        (typed.replace(" ", ""), canonical)
        for typed, canonical in _book_candidates(available_books)
    ]

    exact = {canonical for typed, canonical in candidates if typed == folded}
    if len(exact) == 1:
        return exact.pop()

    starts = {canonical for typed, canonical in candidates if typed.startswith(folded)}
    if len(starts) == 1:
        return starts.pop()

    contains = {canonical for typed, canonical in candidates if folded in typed}
    if len(contains) == 1:
        return contains.pop()

    if not starts and not contains:
        raise ReferenceParseError("no_book", 'No Bible book matches "{book}".', book=requested)
    raise ReferenceParseError("ambiguous_book", '"{book}" matches more than one Bible book. Keep typing.', book=requested)


def split_reference(text: str, available_books: Iterable[str] | Mapping[str, str]) -> ReferenceParts:
    """Resolve the book portion of a one-line reference.

    Examples:
      gen             -> Genesis + no passage
      gen 1           -> Genesis + 1
      1 j 3:16        -> 1 John + 3:16
      Song of Songs 2 -> Song of Solomon + 2
    """
    cleaned = str(text).strip()
    if not cleaned:
        raise ReferenceParseError("enter_reference", "Enter a Bible book and passage, such as Genesis 1 or John 3:16.")

    match = _REFERENCE.fullmatch(cleaned)
    if match:
        typed_book = _clean(match[1])
        passage_text = match[2]
        syntax = _PASSAGE.fullmatch(passage_text)
        if syntax:
            chapter, start, dash, chapter_end, end = syntax.groups()
            passage_text = chapter
            if start is not None:
                passage_text += f":{start}"
            if dash:
                passage_text += "-" + (f"{chapter_end}:" if chapter_end else "") + (end or "")
    else:
        typed_book, passage_text = _clean(cleaned), ""

    canonical = resolve_book_name(typed_book, available_books)
    return ReferenceParts(canonical, passage_text, typed_book)


def normalize_reference_text(text: str, available_books: Iterable[str] | Mapping[str, str]) -> str:
    parts = split_reference(text, available_books)
    if parts.passage_text:
        return f"{parts.book_name} {parts.passage_text}"
    return f"{parts.book_name} "


def parse_passage_range(passage_text: str, verse_numbers: Iterable[int] | Mapping[int, Iterable[int]]) -> PassageRange:
    cross = re.fullmatch(
        rf"\s*(\d+)\s*{_CHAPTER_VERSE_SEPARATOR}\s*(\d+)\s*[-–—]"
        rf"\s*(\d+)\s*{_CHAPTER_VERSE_SEPARATOR}\s*(\d+)\s*", passage_text,
    )
    if cross:
        chapter, start, chapter_end, end = map(int, cross.groups())
        if (chapter_end, end) < (chapter, start):
            raise ReferenceParseError("end_before_start", "The ending verse cannot be before the starting verse.")
        if not isinstance(verse_numbers, Mapping):
            raise ReferenceParseError("cross_chapter_required", "Cross-chapter ranges require verses from each chapter.")
        verse_numbers = {number: {int(v) for v in verses}
                         for number, verses in verse_numbers.items()}
        for number in range(chapter, chapter_end + 1):
            if not verse_numbers.get(number):
                raise ReferenceParseError("chapter_unavailable", "Chapter {chapter} is not available in this translation.", chapter=number)
        if start not in verse_numbers[chapter]:
            raise ReferenceParseError("verse_unavailable", "Verse {verse} is not available in chapter {chapter}.", verse=start, chapter=chapter)
        if end not in verse_numbers[chapter_end]:
            raise ReferenceParseError("verse_unavailable", "Verse {verse} is not available in chapter {chapter}.", verse=end, chapter=chapter_end)
        return PassageRange(chapter, start, end, chapter_end=chapter_end)

    if isinstance(verse_numbers, Mapping):
        match = re.match(r"\s*(\d+)", passage_text)
        verse_numbers = verse_numbers.get(int(match[1]), []) if match else []
    verses = sorted({int(number) for number in verse_numbers})
    if not verses:
        raise ReferenceParseError("no_verses", "That chapter does not contain any available verses.")

    match = re.fullmatch(
        rf"\s*(\d+)\s*(?:{_CHAPTER_VERSE_SEPARATOR}\s*(\d+)\s*(?:([-–—])\s*(\d*)\s*)?)?\s*",
        passage_text,
    )
    if not match:
        raise ReferenceParseError(
            "reference_format",
            "Use a reference such as Genesis 1, Genesis 1:20, "
            "Genesis 1:20-22, or Genesis 1:20-."
        )

    chapter_text, start_text, dash, end_text = match.groups()
    chapter = int(chapter_text)
    first_available = verses[0]
    last_available = verses[-1]

    if start_text is None:
        return PassageRange(
            chapter=chapter,
            verse_start=first_available,
            verse_end=last_available,
            whole_chapter=True,
        )

    start = int(start_text)
    if start not in verses:
        raise ReferenceParseError("verse_unavailable", "Verse {verse} is not available in chapter {chapter}.", verse=start, chapter=chapter)

    if dash is None:
        return PassageRange(chapter, start, start)

    if end_text == "":
        return PassageRange(chapter, start, last_available, open_ended=True)

    requested_end = int(end_text)
    if requested_end < start:
        raise ReferenceParseError("end_before_start", "The ending verse cannot be before the starting verse.")

    # Deliberately clamp an oversized range such as 1:20-99 to the actual end
    # of the chapter, matching the operator workflow requested for quick entry.
    end = min(requested_end, last_available)
    if end < start:
        end = start
    return PassageRange(chapter, start, end, open_ended=requested_end > last_available)
