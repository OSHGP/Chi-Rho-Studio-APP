"""Resolve Bible source labels and numeric coverage with stable verse identities."""

from bisect import bisect_left, bisect_right
from dataclasses import replace
import re

from .reference_parser import ReferenceParseError, VerseSelection, saved_verse_selection


_VERSE_TERM = r"[0-9]+[a-z]?"
_VERSE_SPAN = rf"{_VERSE_TERM}(?:-{_VERSE_TERM})?"
SOURCE_VERSE_LABEL = re.compile(rf"{_VERSE_SPAN}(?:,{_VERSE_SPAN})*")
SIMPLE_SOURCE_VERSE = re.compile(_VERSE_TERM)


def verse_coverage(label: str, anchor: int) -> list[tuple[int, int]]:
    """Return bounded intervals, retaining unsupported legacy numeric anchors."""
    if label == str(anchor) or not SOURCE_VERSE_LABEL.fullmatch(label):
        return [(anchor, anchor)]
    try:
        spans = [tuple(int(part.rstrip("abcdefghijklmnopqrstuvwxyz")) for part in term.split("-"))
                 for term in label.split(",")]
    except ValueError:
        return [(anchor, anchor)]
    if spans[0][0] != anchor or any(span[0] > span[-1] or span[-1] > 2**63 - 1 for span in spans):
        return [(anchor, anchor)]
    return [(span[0], span[-1]) for span in spans]


def verse_identity(row: dict) -> tuple[int, str] | None:
    if not isinstance(row, dict):
        return None
    chapter, label = row.get("chapter"), row.get("verse_label")
    if type(chapter) is not int or not isinstance(label, str) or not label:
        return None
    return chapter, label


def verse_index(rows: list[dict], identity: object) -> int | None:
    if (not isinstance(identity, (list, tuple)) or len(identity) != 2
            or type(identity[0]) is not int or not isinstance(identity[1], str)):
        return None
    key = tuple(identity)
    return next((index for index, row in enumerate(rows) if verse_identity(row) == key), None)


def verse_choice(row: dict) -> int | str:
    anchor, label = row["verse"], row.get("verse_label")
    return label if label and label != str(anchor) else anchor


def selector_notation(chapter: int, start: int | str, end_chapter: int, end: int | str,
                      *, exact: bool = False) -> str:
    point = chapter == end_chapter and start == end
    exact = (exact or isinstance(start, str) or isinstance(end, str)
             or (end_chapter, end) < (chapter, start))
    if exact:
        start, end = str(start), str(end)
    kind = ("source_" if exact else "numeric_") + ("point" if point else "range")
    return VerseSelection(kind, chapter, start, end_chapter, end).notation()


def explicit_chapter_reference(item: dict) -> str:
    """Display legacy whole-chapter selections using their saved snapshot.

    Do not resolve against the installed Bible or change the saved selection:
    a removed/replaced translation must not alter the original verse extent.
    """
    reference = str(item.get("reference") or "")
    selection = saved_verse_selection(item.get("verse_selection"))
    if selection is None or selection.kind != "whole_chapter":
        return reference
    rows = item.get("verses")
    if not isinstance(rows, list) or not rows:
        return reference
    chapter = selection.chapter
    if any(not isinstance(row, dict) or row.get("chapter") != chapter
           or type(row.get("verse")) is not int for row in rows):
        return reference
    book = str(rows[0].get("book_name") or item.get("book_name") or "").strip()
    if not book:
        return reference
    choices = [verse_choice(row) for row in rows]
    if any(type(value) not in (int, str) for value in choices):
        return reference
    exact = any(isinstance(value, str) for value in choices) or choices != sorted(choices)
    notation = selector_notation(chapter, choices[0], chapter, choices[-1], exact=exact)
    return f"{book} {notation}"


def _verse_unavailable(number, chapter):
    return ReferenceParseError(
        "verse_unavailable", "Verse {verse} is not available in chapter {chapter}.",
        verse=number, chapter=chapter,
    )


def _chapter_unavailable(chapter):
    return ReferenceParseError(
        "chapter_unavailable", "Chapter {chapter} is not available in this translation.",
        chapter=chapter,
    )


def _reversed():
    return ReferenceParseError("end_before_start", "The ending verse cannot be before the starting verse.")


def _exact(rows, label, chapter):
    choices = [row for row in rows if row["chapter"] == chapter]
    for row in choices:
        if row["verse_label"] == label:
            return row
    prefix = re.match(r"[0-9]{1,19}", label)
    if prefix:
        anchor = int(prefix[0])
        choices.sort(key=lambda row: abs(row["verse"] - anchor))
    available = ", ".join(f"[{row['verse_label']}]" for row in choices[:6])
    if available:
        raise ReferenceParseError(
            "source_label_unavailable_choices",
            "Source label [{label}] is not available in chapter {chapter}. Available labels include {choices}.",
            label=label, chapter=chapter, choices=available,
        )
    raise ReferenceParseError(
        "source_label_unavailable", "Source label [{label}] is not available in chapter {chapter}.",
        label=label, chapter=chapter,
    )


def _numeric_point(rows, number, chapter):
    anchored = [row for row in rows if row["verse"] == number]
    plain = next((row for row in anchored if row["verse_label"] == str(number)), None)
    if plain is not None:
        return [plain]
    matches = anchored or [
        row for row in rows
        if any(start <= number <= end for start, end in verse_coverage(row["verse_label"], row["verse"]))
    ]
    if not matches:
        raise _verse_unavailable(number, chapter)
    if len(matches) == 1:
        return matches
    raise ReferenceParseError(
        "ambiguous_numeric_verse",
        "Verse {verse} in chapter {chapter} matches several source labels. Choose {labels}.",
        verse=number, chapter=chapter, labels=", ".join(f"[{row['verse_label']}]" for row in matches),
    )


def _coverage(row):
    return verse_coverage(row["verse_label"], row["verse"])


def _covers(rows, number) -> bool:
    return any(low <= number <= high for row in rows for low, high in _coverage(row))


def _range_rows(rows, low, high):
    anchors = sorted({row["verse"] for row in rows if low <= row["verse"] <= high})
    for row in rows:
        if low <= row["verse"] <= high:
            yield row
            continue
        for start, end in _coverage(row):
            start, end = max(low, start), min(high, end)
            if start <= end and bisect_right(anchors, end) - bisect_left(anchors, start) < end - start + 1:
                yield row
                break


def resolve_selection(selection: VerseSelection, rows: list[dict]) -> tuple[VerseSelection, list[dict]]:
    """Select rows from an ordered book/chapter view without expanding huge bridges."""
    chapter = selection.chapter
    last = selection.chapter_end if selection.chapter_end is not None else chapter
    start, end = selection.start, selection.end
    first_rows = [row for row in rows if row["chapter"] == chapter]
    if not first_rows:
        raise _chapter_unavailable(chapter)
    if selection.kind == "whole_chapter":
        return selection, first_rows
    if selection.kind.startswith("source_"):
        first_row = _exact(first_rows, start, chapter)
        if selection.kind == "source_point":
            return selection, [first_row]
        last_row = _exact(rows, end, last) if end is not None else first_rows[-1]
        first_pos, last_pos = first_row["source_position"], last_row["source_position"]
        if last_pos < first_pos:
            raise _reversed()
        selected = [row for row in (first_rows if chapter == last else rows)
                    if first_pos <= row["source_position"] <= last_pos]
        return replace(selection, end=last_row["verse_label"]), selected
    if selection.kind == "numeric_point":
        return selection, _numeric_point(first_rows, start, chapter)

    if last < chapter or (last == chapter and end is not None and end < start):
        raise _reversed()
    by_chapter = {}
    for row in rows:
        by_chapter.setdefault(row["chapter"], []).append(row)
    expected = chapter
    for number in sorted(by_chapter):
        if chapter <= number <= last:
            if number != expected:
                raise _chapter_unavailable(expected)
            expected += 1
    if expected <= last:
        raise _chapter_unavailable(expected)
    if not _covers(first_rows, start):
        raise _verse_unavailable(start, chapter)
    last_rows = by_chapter[last]
    if chapter != last and not _covers(last_rows, end):
        raise _verse_unavailable(end, last)
    maximum = max(high for row in last_rows for _low, high in _coverage(row))
    end = maximum if end is None else min(end, maximum)
    included = set()
    for number, group in by_chapter.items():
        lower = start if number == chapter else min(low for row in group for low, _ in _coverage(row))
        upper = end if number == last else max(high for row in group for _, high in _coverage(row))
        included.update(row["source_position"] for row in _range_rows(group, lower, upper))
    return replace(selection, end=end), [row for row in rows if row["source_position"] in included]
