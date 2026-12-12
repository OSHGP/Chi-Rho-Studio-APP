from pathlib import Path

from chi_rho_studio.reference_parser import ReferenceProgress, parse_reference_progress


def test_progressive_reference_parser_tracks_book_chapter_and_verses():
    books = ["Genesis", "Titus", "1 John", "2 Timothy", "Song of Solomon"]

    assert parse_reference_progress("Titus", books) == ReferenceProgress("Titus")
    assert parse_reference_progress("Titus 2", books) == ReferenceProgress("Titus", chapter=2)
    assert parse_reference_progress("Titus 2:", books) == ReferenceProgress("Titus", chapter=2)
    assert parse_reference_progress("Titus 2.4", books) == ReferenceProgress(
        "Titus", chapter=2, verse_start=4, verse_end=4
    )
    assert parse_reference_progress("Titus 2:4-", books) == ReferenceProgress(
        "Titus", chapter=2, verse_start=4, open_ended=True
    )
    assert parse_reference_progress("Titus 2:4-7", books) == ReferenceProgress(
        "Titus", chapter=2, verse_start=4, verse_end=7
    )


def test_progressive_reference_parser_preserves_numbered_book_names():
    books = ["1 John", "2 John", "3 John", "John"]
    assert parse_reference_progress("1 John", books) == ReferenceProgress("1 John")
    assert parse_reference_progress("1 John 3", books) == ReferenceProgress("1 John", chapter=3)
    assert parse_reference_progress("1 John 3:16", books) == ReferenceProgress(
        "1 John", chapter=3, verse_start=16, verse_end=16
    )


def test_quick_add_text_changed_is_connected_to_progressive_selector_sync():
    source = (Path(__file__).parents[1] / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
    assert "self.reference_search.textChanged.connect(self._quick_reference_text_changed)" in source
    assert "def _quick_reference_text_changed" in source
    assert "parse_reference_progress(text, self._available_books())" in source


def test_compact_references_match_spaced_references():
    from chi_rho_studio.reference_parser import split_reference, normalize_reference_text

    books = ["Genesis", "John", "1 John", "2 John", "3 John", "2 Timothy", "Song of Solomon"]
    for compact, spaced in (
        ("gen1.1", "gen 1.1"),
        ("gen1:1", "gen 1:1"),
        ("Genesis12:3-7", "Genesis 12:3-7"),
        ("1John1.1", "1 John 1.1"),
        ("1 John3:16", "1 John 3:16"),
        ("2Timothy2:4-", "2 Timothy 2:4-"),
    ):
        assert parse_reference_progress(compact, books) == parse_reference_progress(spaced, books)
        result = split_reference(compact, books)
        expected = split_reference(spaced, books)
        assert (result.book_name, result.passage_text) == (expected.book_name, expected.passage_text)
        assert normalize_reference_text(compact, books) == normalize_reference_text(spaced, books)
    assert parse_reference_progress("1John", books) == ReferenceProgress("1 John")
    assert parse_reference_progress("gen1:", books) == ReferenceProgress("Genesis", chapter=1)
    assert parse_reference_progress("gen1:1-", books) == ReferenceProgress(
        "Genesis", chapter=1, verse_start=1, open_ended=True,
    )
    for invalid in ("gen1:1oops", "Unknown1:1", "John1:1:2"):
        try:
            parse_reference_progress(invalid, books)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid reference accepted: {invalid}")
