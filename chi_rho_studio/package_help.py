"""Bounded, text-only README help owned by a Details dialog."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPushButton, QVBoxLayout

from .package_help_markdown import PackageHelpText

MAX_HELP_BYTES = 256 * 1024
README_NAMES = ("readme.md", "readme.txt")


def package_readme(root: Path | str | None) -> Path | None:
    if not root:
        return None
    try:
        directory = Path(root)
        if directory.is_symlink() or not directory.is_dir():
            return None
        directory = directory.resolve()
        files = sorted(directory.iterdir(), key=lambda p: (p.name.casefold(), p.name))
        for name in README_NAMES:
            for path in files:
                if path.name.casefold() == name and not path.is_symlink() and path.is_file():
                    if path.resolve().is_relative_to(directory):
                        return path
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def read_package_help(root: Path | str | None, *, unavailable: str, too_large: str) -> str:
    path = package_readme(root)
    if path is None:
        return unavailable
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_HELP_BYTES + 1)
        if len(data) > MAX_HELP_BYTES:
            return too_large
        return data.decode("utf-8-sig", errors="replace")
    except OSError:
        return unavailable


class PackageHelpController(QObject):
    """One reusable, non-modal help window per owning Details dialog."""

    def __init__(self, owner: QDialog, translator):
        super().__init__(owner)
        self.owner = owner
        self.translator = translator
        self.root = None
        self.title = ""
        self.window = None
        self.text = None
        self.button = QPushButton(translator.tr("package_help.button", "Package Help"), owner)
        self.button.setVisible(False)
        self.button.clicked.connect(self.show_help)
        owner.finished.connect(self.close)

    def set_package(self, root: Path | str | None, title: str) -> None:
        self.root = root
        self.title = str(title)
        available = package_readme(root) is not None
        self.button.setVisible(available)
        if not available:
            self.close()
        elif self.window is not None and self.window.isVisible():
            self._populate()

    def _populate(self) -> None:
        heading = self.translator.tr("package_help.button", "Package Help")
        self.window.setWindowTitle(f"{heading}: {self.title}")
        readme = package_readme(self.root)
        self.text.set_package_text(read_package_help(
            self.root,
            unavailable=self.translator.tr("package_help.unavailable", "The package README is no longer available."),
            too_large=self.translator.tr("package_help.too_large", "The package README is too large to display (maximum 256 KiB)."),
        ), markdown=readme is not None and readme.suffix.casefold() == ".md")

    def show_help(self, _checked: bool = False) -> None:
        if package_readme(self.root) is None:
            self.button.setVisible(False)
            self.close()
            return
        if self.window is None:
            self.window = QDialog(self.owner)
            self.window.setModal(False)
            self.window.setWindowModality(Qt.WindowModality.NonModal)
            layout = QVBoxLayout(self.window)
            self.text = PackageHelpText(self.window)
            self.text.setReadOnly(True)
            layout.addWidget(self.text)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self.window)
            buttons.button(QDialogButtonBox.StandardButton.Close).setText(self.translator.tr("common.close", "Close"))
            buttons.rejected.connect(self.window.close)
            layout.addWidget(buttons)
            screen = self.owner.screen()
            area = screen.availableGeometry() if screen is not None else None
            width = min(680, max(1, area.width() - 40)) if area is not None else 680
            height = min(560, max(1, area.height() - 60)) if area is not None else 560
            self.window.resize(width, height)
        if not self.window.isVisible():
            self._populate()
        if self.window.isMinimized():
            self.window.showNormal()
        else:
            self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def close(self, *_args) -> None:
        if self.window is not None:
            self.window.close()
