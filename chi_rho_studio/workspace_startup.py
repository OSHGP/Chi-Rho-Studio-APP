"""Choose a workspace at first launch or recover a saved workspace."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
    QLayout, QLineEdit, QMessageBox, QPushButton, QRadioButton, QVBoxLayout,
)

from . import application_settings, desktop_shortcut
from .i18n import ApplicationLanguage, DEFAULT_LOCALE, TranslationManager, read_workspace_locale
from .interface_direction import apply_interface_direction, set_technical_text_direction
from .qt_translations import install_qt_translations
from .workspace import WorkspaceError, WorkspaceManager, WorkspaceUnavailableError

LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"


def needs_first_launch_choice(manager: WorkspaceManager) -> bool:
    """An existing default workspace still opens without a welcome screen."""
    if manager.location_path.exists():
        return False
    default = manager.default_root
    try:
        return not default.exists() or (
            default.is_dir() and manager.is_empty_directory(default)
        )
    except OSError:
        return False


class WorkspaceStartupDialog(QDialog):
    def __init__(
        self, *, missing_path: Path | None = None, issue: str = "",
        quick_setup: bool = False, current_path: Path | None = None,
        shortcut_state: str = "absent", shortcut_requested: bool = False,
        translator: TranslationManager | None = None,
    ) -> None:
        super().__init__()
        self.translator = translator or TranslationManager(LOCALES_DIR)
        tr = self.translator.tr
        self.action = "exit"
        missing = missing_path is not None
        self.setWindowTitle(
            tr("workspace_startup.quick_setup_title", "Chi Rho Studio Quick Setup")
            if quick_setup
            else tr("workspace_startup.workspace_title", "Chi Rho Studio Workspace")
        )
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        if missing:
            heading = (
                tr("workspace_startup.not_found", "Workspace not found")
                if not missing_path.exists()
                else tr("workspace_startup.unavailable", "Workspace unavailable")
            )
            layout.addWidget(QLabel(heading))
            layout.addWidget(QLabel(tr("workspace_startup.saved_location", "Saved location")))
            self.path_field = QLineEdit(str(missing_path))
            set_technical_text_direction(self.path_field)
            self.path_field.setReadOnly(True)
            self.path_field.setFixedWidth(420)
            self.path_field.setCursorPosition(0)
            self.path_field.setToolTip(str(missing_path))
            layout.addWidget(self.path_field)
            recovery_note = QLabel(tr(
                "workspace_startup.recovery_note",
                "Connect the drive and retry, or choose a workspace.",
            ))
            recovery_note.setWordWrap(True)
            recovery_note.setMaximumWidth(420)
            layout.addWidget(recovery_note)
            if issue and missing_path.exists():
                detail = QLabel(tr(
                    "workspace_startup.recovery_details",
                    "Technical details:\n{details}",
                    details=issue,
                ))
                detail.setTextFormat(Qt.TextFormat.PlainText)
                detail.setWordWrap(True)
                detail.setMaximumWidth(420)
                layout.addWidget(detail)
        else:
            layout.addWidget(QLabel(tr(
                "workspace_startup.welcome", "Welcome to Chi Rho Studio",
            )))
            layout.addWidget(QLabel(tr(
                "workspace_startup.choose_how_to_start", "Choose how you would like to get started.",
            )))

        self.current_radio = None
        if current_path is not None:
            layout.addWidget(QLabel(tr("settings.navigation.workspace", "Workspace")))
            current_label = QLineEdit(str(current_path))
            set_technical_text_direction(current_label)
            current_label.setReadOnly(True)
            current_label.setFixedWidth(420)
            current_label.setCursorPosition(0)
            layout.addWidget(current_label)
            self.current_radio = QRadioButton(tr(
                "workspace_startup.use_current", "Use this workspace",
            ))
            layout.addWidget(self.current_radio)
        self.create_radio = QRadioButton(tr(
            "workspace_startup.create_workspace", "Create a new workspace",
        ))
        self.existing_radio = QRadioButton(tr(
            "workspace_startup.open_workspace", "Open an existing workspace",
        ))
        layout.addWidget(self.create_radio)
        layout.addWidget(self.existing_radio)
        default_radio = self.current_radio or (
            self.existing_radio if missing else self.create_radio
        )
        default_radio.setChecked(True)

        self.shortcut_check = None
        if quick_setup:
            self.shortcut_check = QCheckBox(
                tr("workspace_startup.update_shortcut", "Update the desktop shortcut to this folder")
                if shortcut_state == "stale"
                else tr("workspace_startup.create_shortcut", "Create a desktop shortcut")
            )
            self.shortcut_check.setChecked(shortcut_requested)
            if shortcut_state in {"current", "conflict"}:
                self.shortcut_check.setChecked(False)
                self.shortcut_check.setEnabled(False)
                self.shortcut_check.setText(
                    tr("workspace_startup.shortcut_current", "Desktop shortcut already points to this folder")
                    if shortcut_state == "current"
                    else tr("workspace_startup.shortcut_conflict", "A different desktop shortcut already has this name")
                )
            layout.addWidget(self.shortcut_check)
            if self.shortcut_check.isEnabled():
                shortcut_note = QLabel(tr(
                    "workspace_startup.shortcut_note",
                    "The shortcut will stop working if you move or delete this application folder.",
                ))
                shortcut_note.setWordWrap(True)
                shortcut_note.setMaximumWidth(420)
                layout.addWidget(shortcut_note)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.primary_button = QPushButton()
        self.primary_button.setDefault(True)
        self.primary_button.clicked.connect(self._choose)
        self.create_radio.toggled.connect(self._update_primary)
        if self.current_radio is not None:
            self.current_radio.toggled.connect(self._update_primary)
        self._update_primary()
        buttons.addWidget(self.primary_button)
        if missing:
            retry = QPushButton(tr("workspace_startup.retry", "Retry"))
            retry.clicked.connect(lambda: self._finish("retry"))
            buttons.addWidget(retry)
        exit_button = QPushButton(tr("menu.exit", "Exit"))
        exit_button.clicked.connect(self.reject)
        buttons.addWidget(exit_button)
        layout.addLayout(buttons)

    def _update_primary(self) -> None:
        tr = self.translator.tr
        if self.current_radio is not None and self.current_radio.isChecked():
            label = tr("common.continue", "Continue")
        else:
            label = (
                tr("workspace_startup.create_new", "Create New…")
                if self.create_radio.isChecked()
                else tr("workspace_startup.open_existing", "Open Existing…")
            )
        self.primary_button.setText(label)

    def _choose(self) -> None:
        self._finish(
            "current" if self.current_radio is not None and self.current_radio.isChecked()
            else "create" if self.create_radio.isChecked() else "existing"
        )

    def _finish(self, action: str) -> None:
        self.action = action
        self.accept()


def open_startup_workspace(
    application_root: Path, *, locales_dir: Path = LOCALES_DIR,
    language: ApplicationLanguage | None = None,
) -> WorkspaceManager | None:
    language = language or ApplicationLanguage(application_root)
    manager = WorkspaceManager(application_root)
    welcome = needs_first_launch_choice(manager)
    migration_source = language.migration_workspace
    if migration_source is None and not welcome:
        migration_source = manager.root
    quick_setup = desktop_shortcut.available() and application_settings.needs_quick_setup(
        application_root, Path(sys.executable)
    )
    shortcut_requested = False

    def finish_quick_setup(translator: TranslationManager) -> None:
        if not quick_setup:
            return
        tr = translator.tr
        if shortcut_requested:
            try:
                desktop_shortcut.create()
            except (desktop_shortcut.DesktopShortcutError, OSError) as error:
                QMessageBox.warning(
                    None,
                    tr("workspace_startup.shortcut_title", "Desktop Shortcut"),
                    tr(
                        "workspace_startup.shortcut_failed",
                        "Could not create or update the desktop shortcut.\n\n{details}",
                        details=str(error),
                    ),
                )
        try:
            application_settings.record_quick_setup(
                application_root, Path(sys.executable),
                shortcut_requested=shortcut_requested,
            )
        except OSError as error:
            QMessageBox.warning(
                None,
                tr("workspace_startup.quick_setup_title", "Chi Rho Studio Quick Setup"),
                tr(
                    "workspace_startup.quick_setup_save_failed",
                    "Could not save Quick Setup settings.\n\n{details}",
                    details=str(error),
                ),
            )

    while True:
        # Only the original Host workspace can supply a legacy selection.
        legacy_locale = (
            read_workspace_locale(manager.paths.session)
            if language.requested_locale is None and manager.root == migration_source
            and manager.is_workspace(manager.root)
            else None
        )
        issue = ""
        current_path = None
        if not welcome:
            try:
                manager.open()
                if not quick_setup:
                    if legacy_locale is not None:
                        language.migrate(legacy_locale)
                    return manager
                current_path = manager.root
            except WorkspaceUnavailableError as error:
                issue = str(error)
                legacy_locale = None

        translator = TranslationManager(locales_dir, legacy_locale or language.startup_locale)
        tr = translator.tr
        app = QApplication.instance()
        install_qt_translations(app, translator.locale)
        apply_interface_direction(app, translator)
        shortcut_state = "absent"
        if quick_setup:
            try:
                shortcut_state = desktop_shortcut.status()
            except desktop_shortcut.DesktopShortcutError:
                pass
        dialog = WorkspaceStartupDialog(
            missing_path=None if welcome or current_path is not None else manager.root,
            issue=issue,
            quick_setup=quick_setup,
            current_path=current_path,
            shortcut_state=shortcut_state,
            shortcut_requested=shortcut_requested,
            translator=translator,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        if quick_setup and dialog.shortcut_check is not None:
            shortcut_requested = dialog.shortcut_check.isChecked()
        if dialog.action == "retry":
            manager = WorkspaceManager(application_root)
            continue
        if dialog.action == "current":
            if legacy_locale is not None:
                language.migrate(legacy_locale)
            finish_quick_setup(translator)
            return manager

        title = (
            tr("workspace_startup.create_folder_title", "Create New Chi Rho Studio Workspace")
            if dialog.action == "create"
            else tr("workspace_startup.open_folder_title", "Open Existing Chi Rho Studio Workspace")
        )
        selected = QFileDialog.getExistingDirectory(None, title, str(application_root))
        if not selected:
            continue
        target = Path(selected)
        try:
            if language.requested_locale is None:
                if legacy_locale is not None:
                    language.migrate(legacy_locale)
                if migration_source is None:
                    # First launch owns the English default even when the
                    # operator opens a workspace created by another copy.
                    language.select(DEFAULT_LOCALE)
                elif target.resolve() != migration_source:
                    # Record the original source before changing the location
                    # pointer so a restart cannot migrate from a substitute.
                    language.defer_migration(migration_source)
            if dialog.action == "create":
                manager.create_empty(target)
            else:
                manager.validate_existing(target)
            candidate = WorkspaceManager(application_root, target)
            candidate.open()
        except (OSError, WorkspaceError) as error:
            QMessageBox.warning(
                None,
                tr("workspace_startup.workspace_title", "Chi Rho Studio Workspace"),
                tr(
                    "workspace_startup.workspace_choice_failed",
                    "Could not use the selected workspace.\n\n{details}",
                    details=str(error),
                ),
            )
            continue
        if language.requested_locale is None and candidate.root == migration_source:
            legacy_locale = read_workspace_locale(candidate.paths.session)
            if legacy_locale is not None:
                language.migrate(legacy_locale)
        finish_quick_setup(translator)
        return candidate
