"""Present a failed Bible database open before the operator window starts."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from .bible_schema import BibleSchemaError


def show_bible_startup_error(translator, error: BibleSchemaError) -> None:
    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Critical)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(translator.tr("bible_migration.startup_title", "Bible Database Could Not Open"))
    heading = translator.tr(
        "bible_migration.startup_database",
        "Chi Rho Studio could not start with this workspace.\nBible database: {path}",
        path=error.path,
    )
    if error.previous_schema_confirmed:
        state = translator.tr(
            "bible_migration.previous_schema_confirmed",
            "The database still reports its pre-migration schema version.",
        )
    else:
        state = translator.tr(
            "bible_migration.previous_schema_unconfirmed",
            "Chi Rho Studio could not confirm the previous schema state.",
        )

    if error.verified_backup is not None and error.verified_backup.is_file():
        backup = translator.tr(
            "bible_migration.verified_backup",
            "Verified pre-migration Bible backup: {path}",
            path=error.verified_backup,
        )
        recovery = translator.tr(
            "bible_migration.recover_with_backup",
            "Close every session using this workspace. Resolve the cause below and reopen the app. "
            "If restoration is needed, preserve the database and its journal files, then follow "
            "the Bible database recovery procedure in {guide} using the verified backup above.",
            guide="docs/BIBLE_VERSE_IDENTITY_ACCEPTANCE.md",
        )
    else:
        backup = translator.tr(
            "bible_migration.no_verified_backup",
            "No verified backup is available from this startup attempt.",
        )
        recovery = translator.tr(
            "bible_migration.recover_without_backup",
            "Keep the database and its journal files. Resolve the cause below before trying again. "
            "If it persists, use a separate workspace or recover from a known-good workspace backup.",
        )

    details = translator.tr(
        "bible_migration.startup_reason", "Details: {details}", details=error.localized(translator),
    )
    box.setText("\n\n".join((heading, state, backup, recovery, details)))
    box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    box.exec()
