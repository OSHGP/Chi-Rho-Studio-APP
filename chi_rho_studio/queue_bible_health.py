"""Validate saved Bible occurrences without changing their cached playback text."""
from contextlib import closing

from .bible_selection import resolve_selection, verse_coverage, verse_identity
from .reference_parser import ReferenceParseError, saved_verse_selection, split_reference


def bible_passage_issues(item, database, translation_id, *, parallel=False):
    """Return unresolved editor fields, including holes in a cached passage."""
    if database is None or translation_id is None:
        return {"translation": str(item.get("translation", ""))}
    book = str(item.get("book_code", ""))
    if parallel:
        return {} if database.has_book(translation_id, book) else {"book_code": book}
    reference = str(item.get("reference", ""))
    try:
        first = int(item.get("chapter", 1))
        last = int(item.get("chapter_end") or first)
        start = int(item.get("verse_start", 1))
        end = int(item.get("verse_end", start))
    except (TypeError, ValueError, OverflowError):
        return {"reference": reference}
    selection = saved_verse_selection(item.get("verse_selection"))
    with closing(database.connect()) as connection:
        installed = [dict(row) for row in connection.execute(
            """SELECT chapter, verse, verse_label, source_position FROM verses
               WHERE translation_id = ? AND book_code = ? ORDER BY source_position""",
            (translation_id, book),
        )]
    if not installed:
        return {"book_code": book}

    captured = item.get("verses", [])
    if selection is not None:
        candidates = (installed if selection.kind == "source_range"
                      else [row for row in installed if first <= row["chapter"] <= last])
        try:
            _resolved, selected = resolve_selection(selection, candidates)
        except ReferenceParseError:
            return {"reference": reference}
        expected = {verse_identity(row) for row in captured} - {None}
        actual = {verse_identity(row) for row in selected}
        return {"reference": reference} if not expected.issubset(actual) else {}

    coverage = {}
    for row in installed:
        coverage.setdefault(row["chapter"], []).extend(verse_coverage(row["verse_label"], row["verse"]))

    def has_verse(chapter, verse):
        return any(low <= verse <= high for low, high in coverage.get(chapter, ()))

    issues = {}
    if first not in coverage:
        issues["chapter"] = str(first)
    elif not has_verse(first, start):
        issues["verse_start"] = str(start)
    if last not in coverage:
        issues["chapter_end"] = str(last)
    elif not has_verse(last, end):
        issues["verse_end"] = str(end)
    # Legacy snapshots may carry just an anchor. Explicit identities are
    # validated above. Secondary alignment follows its own coordinates.
    expected = {(int(row.get("chapter", first)), int(row["verse"]))
                for row in captured if isinstance(row, dict) and row.get("verse") is not None}
    expected_labels = {verse_identity(row) for row in captured} - {None}
    available_labels = {verse_identity(row) for row in installed}
    if (any(not has_verse(chapter, verse) for chapter, verse in expected)
            or not expected_labels.issubset(available_labels)):
        issues["reference"] = reference
    if last < first or (last == first and end < start):
        issues["reference"] = reference
    return issues


def resolve_queued_primary(item: dict, database, translation_id: int) -> dict | None:
    """Read the saved selection in another edition without substituting source records."""
    book_code = item["book_code"]
    captured = item.get("verses", [])
    if not isinstance(captured, list) or any(not isinstance(row, dict) for row in captured):
        return None
    try:
        selection = saved_verse_selection(item.get("verse_selection"))
        if selection is None:
            if item.get("verse_selection") is not None or not captured:
                return None
            # Older plans recorded the book display name and printed reference.
            name = str(captured[0].get("book_name") or item.get("book_name") or book_code)
            notation = split_reference(item["reference"], {book_code: name}).passage_text
        else:
            notation = selection.notation()
        passage = database.select_passage(translation_id, book_code, notation)
        if selection is not None and passage["verse_selection"] != item["verse_selection"]:
            # Numeric range resolution can legitimately clip a reference in
            # Quick Add. Rebinding must retain the saved endpoints.
            return None
        if any(int(item[field]) != passage[field] for field in ("chapter", "verse_start", "verse_end")):
            return None
        if int(item.get("chapter_end") or item["chapter"]) != passage["chapter_end"]:
            return None
        expected = [verse_identity(row) or (row.get("chapter", item["chapter"]), str(row["verse"]))
                    for row in captured]
        actual = [verse_identity(row) for row in passage["verses"]]
        if not expected:
            return passage
        same_records = (expected == actual if selection and selection.kind == "source_range"
                        else set(expected) == set(actual))
        return passage if same_records else None
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
