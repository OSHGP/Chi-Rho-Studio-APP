# Bible database recovery

The startup dialog reports the database path and the result of the schema check.
If the dialog supplies a verified pre-migration backup, use that backup with
the affected database. If there is no verified backup, keep the database and its
journal files together and use a separate workspace or restore from a known-good
workspace backup. See [Workspaces](WORKSPACES.md).

## Restore a verified backup

Stop all CRS instances and tools that have the affected workspace open. Preserve the current database together with any `-wal`, `-shm` or `-journal` files before substituting a restored copy. Use the exact verified backup path from the failed startup. This procedure stages a new SQLite copy and validates it independently before touching the current database. A pre-existing content or schema error must still be resolved before retry.

```bash
# Set these to the paths printed in the startup recovery dialog.
bible_db=/absolute/workspace/bibles/bibles.sqlite
verified_backup=/absolute/path/from/the/dialog.bak

python -B - "$bible_db" "$verified_backup" <<'PY'
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile

database, backup = [Path(argument).resolve(strict=True) for argument in sys.argv[1:]]
if not database.is_file() or not backup.is_file() or database.samefile(backup):
    raise SystemExit("Choose a distinct existing database and verified backup.")
staging = Path(tempfile.mkdtemp(prefix=".bible-recovery-", dir=database.parent))
restored = staging / "restored.sqlite"
def verify_legacy(connection):
    columns = {row[1] for row in connection.execute("PRAGMA table_info(verses)")}
    if (connection.execute("PRAGMA user_version").fetchone() != (0,)
        or not {"id", "translation_id", "book_code", "chapter", "verse", "verse_label", "text"} <= columns
        or "source_position" in columns
        or connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]
        or connection.execute("PRAGMA foreign_key_check").fetchone() is not None):
        raise SystemExit("The backup or staged copy failed pre-migration verification.")
with (
    closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as source,
    closing(sqlite3.connect(restored)) as target,
):
    verify_legacy(source)
    source.backup(target)
    verify_legacy(target)

preserved = staging / "previous"
preserved.mkdir()
for suffix in ("", "-wal", "-shm", "-journal"):
    previous = database.with_name(database.name + suffix)
    if previous.exists():
        previous.rename(preserved / previous.name)
restored.rename(database)
print(f"Restored {database}. Previous files preserved in {preserved}")
PY
```

Record the retained directory and reopen the disposable workspace to verify migration can be retried. If a move fails, keep CRS closed and use the printed staging directory or the newest `.bible-recovery-*` folder to inspect the previous and staged files before retrying. Keep the original backup available.

