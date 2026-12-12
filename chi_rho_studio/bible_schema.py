"""Local Bible verse schema and the lossless upgrade from integer uniqueness."""

from contextlib import closing
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .bible_messages import BibleMessage, bible_message_text
from .workspace import WorkspaceManager


VERSE_SCHEMA_VERSION = 1
_LEGACY_ORDER = "book_order, book_code, chapter, verse, id"
_LEGACY_COLUMNS = (
    "id, translation_id, book_code, book_name, book_order, chapter, verse, "
    "verse_label, text, paragraph_start"
)


class BibleSchemaError(RuntimeError):
    """The database could not safely be opened with the new verse schema."""

    def __init__(
        self, reason, *, path: Path | None = None, verified_backup: Path | None = None,
        previous_schema_confirmed: bool = False,
    ):
        self.reason = reason
        self.path = path
        self.verified_backup = verified_backup
        self.previous_schema_confirmed = previous_schema_confirmed
        super().__init__(str(reason))

    def localized(self, translator) -> str:
        return str(bible_message_text(translator, self.reason))



def create_verse_table(db: sqlite3.Connection, *, rebuilding: bool = False) -> None:
    table = "verses_new" if rebuilding else "verses"
    db.execute(f"""
        CREATE TABLE {table} (
            id INTEGER PRIMARY KEY,
            translation_id INTEGER NOT NULL,
            book_code TEXT NOT NULL,
            book_name TEXT NOT NULL,
            book_order INTEGER NOT NULL,
            chapter INTEGER NOT NULL,
            verse INTEGER NOT NULL,
            verse_label TEXT NOT NULL COLLATE BINARY,
            text TEXT NOT NULL,
            paragraph_start INTEGER NOT NULL DEFAULT 0,
            source_position INTEGER NOT NULL CHECK (source_position > 0),
            UNIQUE(translation_id, book_code, chapter, verse_label),
            UNIQUE(translation_id, source_position),
            FOREIGN KEY(translation_id) REFERENCES translations(id)
        )
    """)


def create_verse_indexes(db: sqlite3.Connection) -> None:
    db.execute("""CREATE INDEX idx_verse_lookup
                  ON verses(translation_id, book_order, chapter, verse)""")
    db.execute("""CREATE INDEX idx_verse_numeric
                  ON verses(translation_id, book_code, chapter, verse)""")


def _verify_integrity(db: sqlite3.Connection) -> None:
    result = [row[0] for row in db.execute("PRAGMA quick_check")]
    if result != ["ok"] or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise BibleSchemaError(BibleMessage(
            "bible_migration.invalid_integrity",
            "Bible database failed integrity or foreign-key validation.",
        ))


def _verify_legacy_schema(db: sqlite3.Connection) -> None:
    columns = [row[1] for row in db.execute("PRAGMA table_info(verses)")]
    if columns != _LEGACY_COLUMNS.split(", "):
        raise BibleSchemaError(BibleMessage(
            "bible_migration.unexpected_verse_columns", "Unexpected legacy Bible verse columns.",
        ))

    indexes = {row[1]: (row[2], row[3]) for row in db.execute("PRAGMA index_list(verses)")}
    unique_keys = [
        tuple(column[2] for column in db.execute(
            "SELECT * FROM pragma_index_info(?)", (name,),
        ))
        for name, (unique, origin) in indexes.items()
        if unique and origin == "u"
    ]
    if (unique_keys != [("translation_id", "book_code", "chapter", "verse")]
            or any(name != "idx_verse_lookup" and origin != "u"
                   for name, (_, origin) in indexes.items())):
        raise BibleSchemaError(BibleMessage(
            "bible_migration.unexpected_verse_index", "Unexpected index on the legacy Bible verse table.",
        ))
    for kind, name, table, sql in db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema WHERE type IN ('table','view','trigger')"
    ):
        if kind in {"trigger", "view"} and (
            table == "verses" or re.search(r"\bverses\b", sql or "", re.IGNORECASE)
        ):
            raise BibleSchemaError(BibleMessage(
                "bible_migration.unexpected_schema_dependency",
                "Unexpected {kind} depending on Bible verses: {name}.", kind=kind, name=name,
            ))
        if kind == "table" and name != "verses" and db.execute(
            """SELECT 1 FROM pragma_foreign_key_list(?) WHERE lower("table") = 'verses'""",
            (name,),
        ).fetchone() is not None:
            raise BibleSchemaError(BibleMessage(
                "bible_migration.unexpected_table_dependency",
                "Unexpected table depending on Bible verses: {name}.", name=name,
            ))
    foreign_keys = [(row[2], row[3], row[4], row[5], row[6])
                    for row in db.execute("PRAGMA foreign_key_list(verses)")]
    if foreign_keys != [("translations", "translation_id", "id", "NO ACTION", "NO ACTION")]:
        raise BibleSchemaError(BibleMessage(
            "bible_migration.unexpected_foreign_key", "Unexpected foreign key on the legacy Bible verse table.",
        ))


def _verify_same_rows(db: sqlite3.Connection) -> None:
    # Compare both directions. The original id is among the compared columns.
    for table, fields in (("translations", "*"), ("verses", _LEGACY_COLUMNS)):
        for first, second in (("main", "verse_backup"), ("verse_backup", "main")):
            query = f"""SELECT {fields} FROM {first}.{table}
                        EXCEPT SELECT {fields} FROM {second}.{table}"""
            if db.execute(query).fetchone() is not None:
                raise BibleSchemaError(BibleMessage(
                    "bible_migration.backup_mismatch",
                    "Records in the Bible table {table} differ from the backup.", table=table,
                ))


def _has_previous_version(db: sqlite3.Connection) -> bool:
    try:
        return (
            not db.in_transaction
            and db.execute("PRAGMA main.user_version").fetchone()[0] == 0
            and db.execute(
                "SELECT 1 FROM main.sqlite_schema WHERE type = 'table' AND name = 'verses'"
            ).fetchone() is not None
        )
    except sqlite3.Error:
        return False


def migrate_verses(db: sqlite3.Connection, path: Path, ensure_translation_columns) -> None:
    """Publish the verse schema and retain the verified pre-migration snapshot."""
    backup = path.with_name(f"{path.name}.before-verse-identity-{uuid4().hex}.bak")
    backup_uri = backup.resolve().as_uri() + "?mode=ro"
    verified_backup = None
    try:
        _verify_legacy_schema(db)
        WorkspaceManager._sqlite_backup(path, backup)
        with closing(sqlite3.connect(backup_uri, uri=True)) as snapshot:
            if not _has_previous_version(snapshot):
                raise BibleSchemaError(BibleMessage(
                    "bible_migration.backup_unexpected_schema",
                    "The backup does not have the expected pre-migration Bible schema.",
                ))
            _verify_legacy_schema(snapshot)
            _verify_integrity(snapshot)

        # The opening connection owns this read-only attachment and closes it
        # on either return or error. A detach failure after commit cannot
        # misreport a successful migration as rolled back.
        db.execute("ATTACH DATABASE ? AS verse_backup", (backup_uri,))
        db.execute("BEGIN IMMEDIATE")
        try:
            if db.execute("PRAGMA main.user_version").fetchone()[0] != 0:
                raise BibleSchemaError(BibleMessage(
                    "bible_migration.schema_changed_during_backup",
                    "Bible database schema changed during backup.",
                ))
            _verify_legacy_schema(db)
            _verify_same_rows(db)
            verified_backup = backup
            conflict = db.execute(
                """SELECT translation_id, book_code, chapter, verse_label
                   FROM verses
                   GROUP BY translation_id, book_code, chapter, verse_label COLLATE BINARY
                   HAVING count(*) > 1 LIMIT 1"""
            ).fetchone()
            if conflict is not None:
                translation_id, book, chapter, label = conflict
                raise BibleSchemaError(BibleMessage(
                    "bible_migration.repeated_stored_label",
                    "Repeated stored Bible label for translation {translation_id}, {book} {chapter}:{label}.",
                    translation_id=translation_id, book=book, chapter=chapter, label=repr(label),
                ))
            create_verse_table(db, rebuilding=True)
            db.execute(f"""
                INSERT INTO verses_new ({_LEGACY_COLUMNS}, source_position)
                SELECT {_LEGACY_COLUMNS},
                       row_number() OVER (PARTITION BY translation_id ORDER BY {_LEGACY_ORDER})
                FROM verses
            """)
            db.execute("DROP TABLE verses")
            db.execute("ALTER TABLE verses_new RENAME TO verses")
            create_verse_indexes(db)
            _verify_same_rows(db)
            ensure_translation_columns(db)
            _verify_integrity(db)
            db.execute(f"PRAGMA main.user_version = {VERSE_SCHEMA_VERSION}")
            db.commit()
        except BaseException:
            db.rollback()
            raise
    except (OSError, sqlite3.Error, BibleSchemaError) as error:
        reason = error.reason if isinstance(error, BibleSchemaError) else str(error)
        raise BibleSchemaError(
            reason, path=path, verified_backup=verified_backup,
            previous_schema_confirmed=_has_previous_version(db),
        ) from error
