from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from chi_rho_studio import bible_schema
from chi_rho_studio.database import BibleDatabase, DownloadValidationError, package_sha256
from chi_rho_studio.service_plans import _packaged_bible_payload
from chi_rho_studio.workspace import WorkspaceManager


LEGACY_SCHEMA = """
CREATE TABLE translations (
    id INTEGER PRIMARY KEY, abbreviation TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'English', source TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL DEFAULT '', is_demo INTEGER NOT NULL DEFAULT 0,
    content_fingerprint TEXT NOT NULL DEFAULT ''
);
CREATE TABLE verses (
    id INTEGER PRIMARY KEY, translation_id INTEGER NOT NULL, book_code TEXT NOT NULL,
    book_name TEXT NOT NULL, book_order INTEGER NOT NULL, chapter INTEGER NOT NULL,
    verse INTEGER NOT NULL, verse_label TEXT NOT NULL, text TEXT NOT NULL,
    paragraph_start INTEGER NOT NULL DEFAULT 0,
    UNIQUE(translation_id, book_code, chapter, verse),
    FOREIGN KEY(translation_id) REFERENCES translations(id)
);
CREATE INDEX idx_verse_lookup ON verses(translation_id, book_order, chapter, verse);
"""
LEGACY_ROWS = [
    (11, 4, "ESG", "Greek Esther", 1, 1, 13, "13", "Last", 0),
    (12, 4, "ESG", "Greek Esther", 1, 1, 12, "12OLD!", r"\+w Words|strong=X\+w*", 1),
]


class VerseIdentityTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "bibles.sqlite"

    def create_legacy(self, rows=LEGACY_ROWS):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(LEGACY_SCHEMA)
            db.execute("INSERT INTO translations (id, abbreviation, name, content_fingerprint) VALUES (4, 'OLD', 'Legacy', 'stored-hash')")
            db.executemany("INSERT INTO verses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    def snapshots(self):
        return list(self.root.glob("*.before-verse-identity-*.bak"))

    def assert_original_schema(self, path, rows=LEGACY_ROWS):
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT * FROM verses ORDER BY id").fetchall(), rows)
            self.assertEqual(db.execute("SELECT content_fingerprint FROM translations").fetchone()[0], "stored-hash")
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def source(self, text, name="source.usfm"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_migration_preserves_existing_rows_and_supports_numeric_lookup_and_restore(self):
        self.create_legacy()
        db = BibleDatabase(self.path)
        selected = db.passage(4, "ESG", 1, 12, 13)["verses"]
        self.assertEqual([(r["verse_label"], r["text"]) for r in selected],
                         [("12OLD!", "Words"), ("13", "Last")])
        with closing(db.connect()) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual([tuple(row) for row in conn.execute(
                "SELECT id, source_position FROM verses ORDER BY source_position"
            )], [(12, 1), (11, 2)])
            self.assertEqual(conn.execute("SELECT text FROM verses WHERE id=12").fetchone()[0],
                             LEGACY_ROWS[1][8])
        self.assertEqual(db.translation_fingerprint(4), "stored-hash")
        backup, = self.snapshots()
        reopened = BibleDatabase(self.path)
        self.assertEqual(reopened.passage(4, "ESG", 1, 12, 13)["verses"], selected)
        self.assertEqual(self.snapshots(), [backup])
        restored = self.root / "restored.sqlite"
        WorkspaceManager._sqlite_backup(backup, restored)
        self.assert_original_schema(restored)

    def test_interruption_after_table_swap_rolls_back_and_allows_retry(self):
        self.create_legacy()
        with patch.object(bible_schema, "create_verse_indexes", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                BibleDatabase(self.path)
        self.assert_original_schema(self.path)
        self.assert_original_schema(self.snapshots()[0])
        db = BibleDatabase(self.path)
        self.assertEqual(db.passage(4, "ESG", 1, 12, 12)["verses"][0]["verse_label"], "12OLD!")
        self.assertEqual(len(self.snapshots()), 2)

    def test_backup_failure_and_duplicate_legacy_identity_stop_migration(self):
        duplicate = [LEGACY_ROWS[0], (*LEGACY_ROWS[1][:7], "13", *LEGACY_ROWS[1][8:])]
        self.create_legacy(duplicate)
        with patch.object(WorkspaceManager, "_sqlite_backup", side_effect=OSError("no space")):
            with self.assertRaisesRegex(bible_schema.BibleSchemaError, "no space"):
                BibleDatabase(self.path)
        self.assert_original_schema(self.path, duplicate)
        with self.assertRaisesRegex(bible_schema.BibleSchemaError, "Repeated stored Bible label"):
            BibleDatabase(self.path)
        self.assert_original_schema(self.path, duplicate)

    def test_complete_labels_source_order_and_published_numbering(self):
        db = BibleDatabase(self.path)
        path = self.source(
            r"\id ESG" "\n" r"\c 1" "\n" r"\v 12 Full" "\n"
            r"\cp 99" "\n" r"\v 12a \vp 1\vp* Part" "\n"
            r"\v 14a-15b Bridge" "\n" r"\v 16,18,20 List" "\n"
            r"\v 1 Last in source order"
        )
        translation_id = db.import_usfm(path, {"abbreviation": "ESG"})
        selected = db.passage(translation_id, "ESG", 1, 1, 20)
        self.assertEqual(selected["verse_start"], 1)
        self.assertEqual(selected["verse_end"], 16)
        self.assertEqual(
            [(row["verse"], row["verse_label"], row["text"]) for row in selected["verses"]],
            [(12, "12", "Full"), (12, "12a", "Part"), (14, "14a-15b", "Bridge"),
             (16, "16,18,20", "List"), (1, "1", "Last in source order")],
        )

    def test_repeated_archive_labels_and_invalid_tokens_preserve_an_installed_copy(self):
        db = BibleDatabase(self.path)
        source = self.source("\\id ESG\n\\c 1\n\\v 12 Original")
        translation_id = db.import_usfm(source, {"abbreviation": "ESG"})
        snapshot = db.passage(translation_id, "ESG", 1, 12, 12)
        metadata = {"abbreviation": "ESG", "_replace_translation_id": translation_id}
        archive = self.root / "duplicates.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            for name in ("a.usfm", "b.usfm"):
                bundle.writestr(name, "\\id ESG\n\\c 1\n\\v 12 Repeated")
        with self.assertRaisesRegex(DownloadValidationError, r"ESG 1:12.*a.usfm.*:3.*b.usfm.*:3"):
            db.import_usfm(archive, metadata)
        for label in ("12--13", "13-12", "12bad", "13-9223372036854775808"):
            with self.subTest(label=label):
                invalid = self.source(f"\\id ESG\n\\c 1\n\\v {label} Malformed")
                with self.assertRaisesRegex(DownloadValidationError, "Invalid Bible verse label.*source.usfm:3"):
                    db.import_usfm(invalid, metadata)
                self.assertEqual(db.passage(translation_id, "ESG", 1, 12, 12), snapshot)

    def test_other_import_paths_keep_suffixes_and_validate_repeats(self):
        db = BibleDatabase(self.path)
        xml = self.source(
            '<usfx><book id="ESG"/><c id="1"/><v id="12"/>First'
            '<v id="12a"/><vp>99</vp>Second</usfx>', "book.usfx",
        )
        vpl = self.source("ESG 1:12 First\nESG 1:12a Second\n", "book.txt")
        for abbreviation, load, path in (("XML", db.import_usfx, xml), ("VPL", db.import_vpl, vpl)):
            translation_id = load(path, {"abbreviation": abbreviation})
            self.assertEqual(
                [(r["verse_label"], r["text"]) for r in db.passage(translation_id, "ESG", 1, 12, 12)["verses"]],
                [("12", "First"), ("12a", "Second")],
            )
        ref_json = self.source('{"Genesis 1:1":"First","Genesis 1:1":"Second"}', "book.json")
        with self.assertRaisesRegex(DownloadValidationError, "Repeated Bible reference Genesis 1:1"):
            db.import_reference_json(ref_json)

    def write_usfx_archive(self, path, documents, *, compression=zipfile.ZIP_STORED):
        with zipfile.ZipFile(path, "w", compression=compression) as bundle:
            # ZIP insertion order intentionally differs from filename order.
            for index, document in enumerate(documents):
                body = "".join(
                    f'<book id="{book}"/><c id="{chapter}"/><v id="1"/>{book} {chapter} first.'
                    for book, chapter in document
                )
                bundle.writestr(f"{len(documents) - index}.usfx", f"<usfx>{body}</usfx>")

    def install_usfx_catalog(self, db, archive, *, replace_id=None):
        catalog = {
            "id": "test-usfx", "format": "USFX", "abbreviation": "MULTI",
            "name": "Multi-document test Bible", "downloadable": True,
            "download_url": "https://example.invalid/test-usfx.zip",
            "sha256": package_sha256(archive),
        }

        def download(url, stream, **kwargs):
            self.assertEqual(url, catalog["download_url"])
            stream.write(archive.read_bytes())

        with patch("chi_rho_studio.database.download_to", side_effect=download):
            return db.import_catalog_bible(catalog, replace_translation_id=replace_id)

    def test_multi_document_usfx_migration_and_catalog_install_identity(self):
        # These v1 fingerprints were captured from baseline imports of the same
        # USFX records. Archive compression and member filenames are absent
        # from the content fingerprint.
        shared_v1 = "a667e5ce275ab91142252de7bdd0cfe1b3bb9339375fcdbaba2e40845e1eb933"
        fixtures = (
            ("ordered", ((("GEN", 1),), (("MAT", 1),)), shared_v1, True),
            ("reversed", ((("MAT", 1),), (("GEN", 1),)), shared_v1, False),
            ("split", ((("GEN", 1),), (("GEN", 2),)),
             "9c8b3484645c29a5e8e2946bd58c73ea45a87c6aabf60bc1c47d9cfdd6d7d742", True),
            ("interleaved", ((("GEN", 1), ("MAT", 1)), (("GEN", 2), ("REV", 1))),
             "8805a88b697e9b62fa769bcb38fe1d438d36e75a45e62ec01aa3156179a6186d", False),
        )

        def records(database, translation_id):
            with closing(database.connect()) as conn:
                return [tuple(row) for row in conn.execute(
                    """SELECT book_code, book_order, chapter, verse, verse_label, text
                       FROM verses WHERE translation_id=? ORDER BY source_position""", (translation_id,)
                )]

        for name, documents, v1, same_order in fixtures:
            with self.subTest(fixture=name):
                fixture_root = self.root / name
                fixture_root.mkdir()
                original = fixture_root / "original.zip"
                repacked = fixture_root / "repack.zip"
                self.write_usfx_archive(original, documents)
                self.write_usfx_archive(repacked, documents, compression=zipfile.ZIP_DEFLATED)
                checksum = package_sha256(original)
                self.assertNotEqual(checksum, package_sha256(repacked))

                source = [
                    (book, book_order, chapter, 1, "1", f"{book} {chapter} first.")
                    for document in documents
                    for book_order, (book, chapter) in enumerate(document, start=1)
                ]
                legacy = sorted(source, key=lambda row: (row[1], row[0], row[2], row[3]))

                fresh = BibleDatabase(fixture_root / "fresh.sqlite")
                fresh_id = self.install_usfx_catalog(fresh, original)
                self.assertEqual(records(fresh, fresh_id), source)
                fresh_hash = fresh.translation_fingerprint(fresh_id)
                self.assertEqual(fresh_hash == v1, same_order)
                self.assertEqual(self.install_usfx_catalog(fresh, repacked), fresh_id)
                self.assertEqual(len(fresh.translations()), 1)

                for replay, known_checksum, same_content in (
                    (original, checksum, True),
                    (repacked, checksum, same_order),
                    (original, "", same_order),
                ):
                    with self.subTest(replay=replay.name, stored_checksum=bool(known_checksum)):
                        self.path = fixture_root / f"{replay.stem}-{bool(known_checksum)}.sqlite"
                        self.create_legacy([
                            (i, 4, book, book, book_order, chapter, verse, label, text, 1)
                            for i, (book, book_order, chapter, verse, label, text) in enumerate(source, start=10)
                        ])
                        with closing(sqlite3.connect(self.path)) as conn, conn:
                            conn.execute("ALTER TABLE translations ADD package_checksum TEXT")
                            conn.execute(
                                "UPDATE translations SET abbreviation='MULTI', content_fingerprint=?, package_checksum=?",
                                (v1, known_checksum),
                            )
                        migrated = BibleDatabase(self.path)
                        self.assertEqual(records(migrated, 4), legacy)
                        self.assertEqual(migrated.translation_fingerprint(4), v1)
                        self.assertEqual(migrated.translation_fingerprint(4, refresh=True), v1)
                        installed = self.install_usfx_catalog(migrated, replay)
                        self.assertEqual(installed == 4, same_content)
                        self.assertEqual(len(migrated.translations()), 1 if same_content else 2)
                        self.assertEqual(records(migrated, 4), legacy)
                        self.assertEqual(migrated.translation_fingerprint(4), v1)
                        if not same_content:
                            self.assertEqual(records(migrated, installed), source)
                            self.assertEqual(migrated.translation_fingerprint(installed), fresh_hash)

    def test_usfx_duplicate_label_across_members_preserves_installed_copy(self):
        original = self.root / "original.zip"
        duplicate = self.root / "repeated.zip"
        self.write_usfx_archive(original, ((("GEN", 1),), (("MAT", 1),)))
        self.write_usfx_archive(duplicate, ((("GEN", 1),), (("GEN", 1),)))
        database = BibleDatabase(self.path)
        translation_id = self.install_usfx_catalog(database, original)
        fingerprint = database.translation_fingerprint(translation_id)
        snapshot = database.passage(translation_id, "GEN", 1, 1, 1)
        with self.assertRaisesRegex(DownloadValidationError, r"GEN 1:1.*2.usfx.*1.usfx"):
            self.install_usfx_catalog(database, duplicate, replace_id=translation_id)
        self.assertEqual(len(database.translations()), 1)
        self.assertEqual(database.passage(translation_id, "GEN", 1, 1, 1), snapshot)
        self.assertEqual(database.translation_fingerprint(translation_id), fingerprint)

    def test_order_aware_fingerprint_does_not_match_reordered_or_stale_content(self):
        db = BibleDatabase(self.path)
        ordered = self.source("\\id ESG\n\\c 1\n\\v 1 First\n\\v 2 Second", "a.usfm")
        reordered = self.source("\\id ESG\n\\c 1\n\\v 2 Second\n\\v 1 First", "b.usfm")
        ordinary = db.import_usfm(ordered, {"abbreviation": "ORD"})
        special = db.import_usfm(reordered, {"abbreviation": "REV"})
        # Digest recorded from the pinned pre-migration app, including its
        # literal backslash-n record separators.
        v1 = "ededb94d09f4a776142d8f32e6ecfa5e1229f38bf5121eba25a24b44e978260c"
        self.assertEqual(db.translation_fingerprint(ordinary), v1)
        v2 = db.translation_fingerprint(special)
        self.assertNotEqual(v1, v2)
        self.assertEqual(db.find_translation_by_fingerprint(v2)["id"], special)
        packaged = _packaged_bible_payload(db, ordinary)
        self.assertTrue(db.matches_packaged_verses(ordinary, packaged["verses"]))
        self.assertFalse(db.matches_packaged_verses(special, packaged["verses"]))
        packaged = _packaged_bible_payload(db, special)
        self.assertEqual(packaged["schema_version"], 2)
        self.assertEqual(packaged["metadata"]["content_fingerprint"], v2)
        self.assertEqual([row[5] for row in packaged["verses"]], ["2", "1"])
        with closing(db.connect()) as conn, conn:
            conn.execute("UPDATE translations SET content_fingerprint=? WHERE id=?", (v1, special))
            conn.execute("UPDATE verses SET text='changed' WHERE translation_id=?", (ordinary,))
        self.assertIsNone(db.find_translation_by_fingerprint(v1))


if __name__ == "__main__":
    unittest.main()
