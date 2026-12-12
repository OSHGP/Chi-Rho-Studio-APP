from __future__ import annotations

import tempfile
from pathlib import Path

from chi_rho_studio.hymn_database import HymnDatabase, export_hymn_text, parse_hymn_text


def main() -> None:
    parsed = parse_hymn_text("""Title: Love Lifted Me
Author: James Rowe
Page Number: 222

#Verse1

Line one.

# Chorus

Love lifted me!

#> Chorus
""")
    assert parsed["title"] == "Love Lifted Me"
    assert parsed["author"] == "James Rowe"
    assert parsed["number"] == "222"
    assert [s["label"] for s in parsed["sections"]] == ["Verse1", "Chorus", "Chorus"]

    escaped = parse_hymn_text(r"""Title: Hash

# Verse 1

\#literal hash
""")
    assert escaped["sections"][0]["text"] == "#literal hash"

    hymn = {
        "title": "Round Trip",
        "language": "English",
        "rights_status": "public-domain",
        "hymnal": "Test Hymnal",
        "number": "10",
        "sections": [{"label": "Verse 1", "section_type": "verse", "text": "First line.\n#Literal hash."}],
    }
    exported = export_hymn_text(hymn)
    assert not exported.startswith("---")
    assert "\\#Literal hash." in exported
    reparsed = parse_hymn_text(exported)
    assert reparsed["title"] == "Round Trip"
    assert reparsed["sections"][0]["text"] == hymn["sections"][0]["text"]

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = HymnDatabase(root / "hymns.sqlite")
        md = root / "one.md"
        txt = root / "two.txt"
        md.write_text("Title: One\n\n# Verse 1\n\nText.\n", encoding="utf-8")
        txt.write_text("Title: Two\n\n# Verse 1\n\nText.\n", encoding="utf-8")
        assert db.get(db.import_text(md))["title"] == "One"
        assert db.get(db.import_text(txt))["title"] == "Two"

    print("Hymn text format contract tests passed.")


if __name__ == "__main__":
    main()
