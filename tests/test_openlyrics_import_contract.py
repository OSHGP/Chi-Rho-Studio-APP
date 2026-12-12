from __future__ import annotations

from contextlib import closing
import tempfile
from pathlib import Path

from chi_rho_studio.hymn_database import (
    HymnDatabase,
    parse_openlyrics_xml,
)


OPENLYRICS = """<?xml version="1.0" encoding="UTF-8"?>
<song xmlns="http://openlyrics.info/namespace/2009/song"
      version="0.8"
      xml:lang="en">
  <properties>
    <titles>
      <title>Amazing Grace</title>
      <title>Amazing</title>
    </titles>
    <authors>
      <author type="words">John Newton</author>
      <author type="music">Traditional</author>
      <author type="translator">Example Translator</author>
    </authors>
    <copyright>Public Domain</copyright>
    <ccliNo>12345</ccliNo>
    <publisher>Example Publisher</publisher>
    <keywords>grace, salvation</keywords>
    <verseOrder>v1 c v2 c</verseOrder>
    <songbooks>
      <songbook name="First Hymnal" entry="10"/>
      <songbook name="Second Hymnal" entry="200"/>
    </songbooks>
    <themes>
      <theme>Assurance</theme>
      <theme>Grace</theme>
    </themes>
  </properties>
  <lyrics>
    <verse name="v1">
      <lines><chord root="D"/>Amazing grace<br/>How sweet the sound</lines>
    </verse>
    <verse name="c">
      <lines>Refrain text</lines>
    </verse>
    <verse name="v2">
      <lines>Second verse</lines>
    </verse>
  </lyrics>
</song>
"""


def test_metadata_order_and_visible_lyrics() -> None:
    hymn = parse_openlyrics_xml(OPENLYRICS)

    assert hymn["title"] == "Amazing Grace"
    assert hymn["alternate_title"] == "Amazing"
    assert hymn["author"] == "John Newton"
    assert hymn["composer"] == "Traditional"
    assert hymn["language"] == "English"
    assert hymn["rights_status"] == "public-domain"
    assert "Public Domain" in hymn["attribution"]
    assert "CCLI Song No. 12345" in hymn["attribution"]
    assert "Publisher: Example Publisher" in hymn["attribution"]
    assert "Translator: Example Translator" in hymn["attribution"]
    assert hymn["hymnal"] == "First Hymnal"
    assert hymn["number"] == "10"
    assert hymn["number_references"] == [
        {"hymnal": "First Hymnal", "number": "10"},
        {"hymnal": "Second Hymnal", "number": "200"},
    ]
    assert "salvation" in hymn["tags"]
    assert "Assurance" in hymn["tags"]
    assert [section["label"] for section in hymn["sections"]] == [
        "Verse 1",
        "Chorus",
        "Verse 2",
        "Chorus",
    ]
    assert (
        hymn["sections"][0]["text"]
        == "Amazing grace\nHow sweet the sound"
    )
    assert "D" not in hymn["sections"][0]["text"]


def test_import_preserves_songbooks_and_deduplicates() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = HymnDatabase(root / "hymns.sqlite")
        first = root / "first.xml"
        second = root / "second.xml"

        first.write_text(OPENLYRICS, encoding="utf-8")
        second.write_text(
            OPENLYRICS.replace(
                '<songbook name="Second Hymnal" entry="200"/>',
                '<songbook name="Second Hymnal" entry="200"/>\n'
                '      <songbook name="Third Hymnal" entry="300"/>',
            ),
            encoding="utf-8",
        )

        hymn_id, created = db.import_file_deduplicated(first)
        reused_id, reused_created = db.import_file_deduplicated(
            second
        )

        assert created is True
        assert reused_created is False
        assert reused_id == hymn_id

        with closing(db.connect()) as connection:
            rows = connection.execute(
                """SELECT hymnal, number
                   FROM hymn_numbers
                   WHERE hymn_id = ?
                   ORDER BY id""",
                (hymn_id,),
            ).fetchall()

        assert [
            (row["hymnal"], row["number"])
            for row in rows
        ] == [
            ("First Hymnal", "10"),
            ("Second Hymnal", "200"),
            ("Third Hymnal", "300"),
        ]


def test_language_variants_are_not_mixed() -> None:
    source = """<song
        xmlns="http://openlyrics.info/namespace/2009/song"
        version="0.8"
        xml:lang="he">
      <properties>
        <titles>
          <title lang="he">הבה נגילה</title>
          <title lang="en">Hava Nagila</title>
        </titles>
      </properties>
      <lyrics>
        <verse name="v1" lang="he">
          <lines>הבה נגילה</lines>
        </verse>
        <verse name="v1" lang="he" translit="en">
          <lines>Hava nagila</lines>
        </verse>
        <verse name="v1" lang="en">
          <lines>Let's rejoice</lines>
        </verse>
      </lyrics>
    </song>"""

    hymn = parse_openlyrics_xml(source)
    assert hymn["title"] == "הבה נגילה"
    assert hymn["language"] == "Hebrew"
    assert len(hymn["sections"]) == 1
    assert hymn["sections"][0]["text"] == "הבה נגילה"


def test_rejects_unrelated_or_unsupported_xml() -> None:
    cases = (
        ("<not-a-song />", "<song> root"),
        (
            '<song xmlns="http://openlyrics.info/namespace/2009/song" '
            'version="1.0">'
            "<properties><titles><title>Future</title></titles>"
            "</properties>"
            '<lyrics><verse name="v1"><lines>Words</lines>'
            "</verse></lyrics></song>",
            "Unsupported OpenLyrics version",
        ),
        (
            '<song xmlns="https://example.invalid/song" '
            'version="0.8">'
            "<properties><titles><title>Wrong Namespace</title>"
            "</titles></properties>"
            '<lyrics><verse name="v1"><lines>Words</lines>'
            "</verse></lyrics></song>",
            "Unsupported OpenLyrics namespace",
        ),
    )
    for source, expected in cases:
        try:
            parse_openlyrics_xml(source)
        except ValueError as error:
            assert expected in str(error)
        else:
            raise AssertionError(
                f"Expected OpenLyrics failure containing: {expected}"
            )


def test_doctype_is_rejected() -> None:
    source = """<!DOCTYPE song [<!ENTITY x "unsafe">]>
<song xmlns="http://openlyrics.info/namespace/2009/song"
      version="0.8">
  <properties>
    <titles><title>&x;</title></titles>
  </properties>
  <lyrics>
    <verse name="v1"><lines>Words</lines></verse>
  </lyrics>
</song>"""
    try:
        parse_openlyrics_xml(source)
    except ValueError as error:
        assert "DOCTYPE" in str(error)
    else:
        raise AssertionError("Expected DOCTYPE rejection.")


def test_ui_contract() -> None:
    source = Path("chi_rho_studio/main_window.py").read_text(
        encoding="utf-8"
    )
    assert '"hymns.import_file_types"' in source
    assert "*.md *.txt *.xml" in source
    # All standalone formats now use the generic importer; format dispatch is
    # exercised by the XML parsing cases above.
    assert "self.hymn_database.import_file_deduplicated(" in source


def main() -> None:
    test_metadata_order_and_visible_lyrics()
    test_import_preserves_songbooks_and_deduplicates()
    test_language_variants_are_not_mixed()
    test_rejects_unrelated_or_unsupported_xml()
    test_doctype_is_rejected()
    test_ui_contract()
    print("OpenLyrics import contract tests passed.")


if __name__ == "__main__":
    main()
