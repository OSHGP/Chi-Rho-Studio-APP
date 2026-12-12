"""Resolve the workspace's Biblical Source Text defaults from installed editions."""

from .book_data import NEW_TESTAMENT_BOOK_CODES, OLD_TESTAMENT_BOOK_CODES


SOURCE_TEXT_DEFAULTS = (
    ("WLC", ("HEB-WLC", "HBO-WLC")),
    ("TR", ("GRC-TR",)),
)


def original_text_candidates(database) -> tuple[dict[str, str], dict[str, str]]:
    """List eligible workspace sources in the library's existing display order."""
    old_testament = {}
    new_testament = {}
    for row in database.translations():
        language = str(row["language_code"] or "").strip().casefold()
        if language in {"heb", "hbo"}:
            candidates, testament = old_testament, OLD_TESTAMENT_BOOK_CODES
        elif language == "grc":
            candidates, testament = new_testament, NEW_TESTAMENT_BOOK_CODES
        else:
            continue
        if any(str(book["book_code"]).upper() in testament for book in database.books(row["id"])):
            abbreviation = str(row["abbreviation"]).strip().upper()
            candidates[abbreviation] = row["name"] or abbreviation
    return old_testament, new_testament


def resolve_original_text_sources(
    requested: tuple[str, str], candidates: tuple[dict[str, str], dict[str, str]]
) -> tuple[str, str]:
    """Resolve defaults without overwriting a saved edition preference."""
    def resolve(selected, available, legacy, published):
        if selected in available:
            return selected
        if selected and selected != legacy:
            return ""
        for abbreviation in (*published, legacy):
            if abbreviation in available:
                return abbreviation
        # An unset source may use the first eligible manually installed edition.
        return next(iter(available), "") if not selected else ""

    ot, nt = (
        resolve(selected, available, legacy, published)
        for selected, available, (legacy, published) in zip(requested, candidates, SOURCE_TEXT_DEFAULTS)
    )
    return ot, nt
