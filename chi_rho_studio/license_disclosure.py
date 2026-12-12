"""Offline license and content-notice discovery for the Help dialog.

The packaged documents remain the source of truth. Imported package files are
read as plain text and never interpreted as HTML or opened as web resources.
"""

from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass
from html import escape
from pathlib import Path


PACKAGE_DOCUMENTS = ("LICENSE.md", "NOTICE.md")
MAX_NOTICE_BYTES = 2 * 1024 * 1024
MAX_CATALOG_BYTES = 64 * 1024 * 1024
MATERIALS_PERMISSIONS = "examples/MATERIALS-PERMISSIONS.md"
SOURCE_DOCUMENTS = {
    "CEF/LICENSE-CEF.txt": "cef_custom_html_runtime/LICENSE-CEF.txt",
    MATERIALS_PERMISSIONS: MATERIALS_PERMISSIONS,
}


@dataclass(frozen=True)
class Notice:
    title: str
    path: Path | None = None
    summary: str = ""


def _regular_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_NOTICE_BYTES


def _license_documents(directory: Path, source_root: Path | None = None) -> list[Notice]:
    """Only the reviewed shared document list, never arbitrary neighboring files."""
    index = directory / "SHARED_DOCUMENTS.json"
    if not directory.is_dir() or directory.is_symlink() or not _regular_file(index):
        return []
    try:
        payload = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return []
    if (not isinstance(payload, dict) or payload.get("schema") != 1
            or not isinstance(payload.get("documents"), list)):
        return []
    found: list[Notice] = []
    seen: set[str] = set()
    for entry in payload["documents"]:
        if not isinstance(entry, dict):
            continue
        name, expected = entry.get("path"), entry.get("sha256")
        if not isinstance(name, str) or not isinstance(expected, str) or name in seen:
            continue
        seen.add(name)
        relative = Path(name)
        if (relative.is_absolute() or ".." in relative.parts or len(relative.parts) < 1
                or (relative.suffix.casefold() not in {'.md', '.txt', '.rst', '.regex'}
                    and relative.name.casefold() not in {'license', 'copying', 'notice', 'copyright', 'copying.lgplv2.1'})):
            continue
        original = directory / relative
        original_root = directory
        source_name = entry.get("source")
        if source_root is not None and source_name is not None:
            if SOURCE_DOCUMENTS.get(name) != source_name:
                continue
            original_root = source_root
            original = source_root / source_name
            relative_source = Path(source_name)
        else:
            relative_source = relative
        if any((original_root / Path(*relative_source.parts[:part])).is_symlink()
               for part in range(1, len(relative_source.parts) + 1)):
            continue
        if (_regular_file(original) and len(expected) == 64
                and all(char in '0123456789abcdef' for char in expected)
                and hashlib.sha256(original.read_bytes()).hexdigest() == expected):
            found.append(Notice(name, original))
    return found


def _distribution_documents(directory: Path, shared_hashes: set[bytes]) -> list[Notice]:
    """Show available portable text notices, preserving the collector output."""
    if not directory.is_dir() or directory.is_symlink():
        return []
    found: list[Notice] = []
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory)
        if any((directory / Path(*relative.parts[:part])).is_symlink()
               for part in range(1, len(relative.parts) + 1)):
            continue
        suffix = path.suffix.casefold()
        if (suffix not in {".md", ".txt", ".rst", ".regex"}
                and path.name.casefold() not in {"license", "copying", "notice", "copyright"}
                and path.name.casefold() != "copying.lgplv2.1"):
            continue
        if not _regular_file(path):
            continue
        if hashlib.sha256(path.read_bytes()).digest() in shared_hashes:
            continue
        found.append(Notice(relative.as_posix(), path))
    return found


def software_notices(application_root: Path, tr=None) -> tuple[list[Notice], Path | None]:
    """Discover source inputs or the actual portable distribution independently."""
    root = Path(application_root)
    portable = root.name == "_internal"
    outer = root.parent if portable else root
    source_licenses = outer / "packaging" / "release_licenses"
    directory = outer / "third_party_licenses" if portable else source_licenses
    shared = root / "project_licenses" if portable else source_licenses
    candidates = (
        ("Chi Rho Studio -- MPL-2.0", root / "LICENSE"),
        ((tr("licenses.scope", "APP license scope") if tr else "APP license scope"),
         root / "LICENSE-SCOPE.md"),
        ((tr("licenses.third_party", "Third-party notices") if tr else "Third-party notices"),
         outer / "THIRD_PARTY_NOTICES.md" if portable else None),
        ((tr("licenses.source_replacement", "Source and library replacement")
          if portable else tr("licenses.source_replacement_template",
                              "Source and library replacement (Windows packaging template)"))
         if tr else ("Source and library replacement" if portable else
                     "Source and library replacement (Windows packaging template)"),
         outer / "SOURCE_AND_REPLACEMENT.md" if portable else
         source_licenses / "SOURCE_AND_REPLACEMENT.md"),
        ("CEF runtime", outer / "cef_custom_html_runtime" / "stage-windows" / "LICENSE.txt"
         if portable else None),
    )
    documents = [Notice(title, path) for title, path in candidates
                 if path is not None and _regular_file(path)]
    shared_documents = _license_documents(shared, None if portable else root)
    documents.extend(shared_documents)
    if portable:
        shared_hashes = {hashlib.sha256(notice.path.read_bytes()).digest()
                         for notice in shared_documents if notice.path is not None}
        documents = [notice for notice in documents if notice.title != "CEF runtime"
                     or hashlib.sha256(notice.path.read_bytes()).digest() not in shared_hashes]
        existing_titles = {notice.title for notice in documents}
        for notice in _distribution_documents(directory, shared_hashes):
            if notice.title in existing_titles:
                prefix = (tr("licenses.third_party", "Third-party notices")
                          if tr else "Third-party notices")
                notice = Notice(f"{prefix} / {notice.title}", notice.path)
            documents.append(notice)
            existing_titles.add(notice.title)
    return documents, directory if directory.is_dir() and not directory.is_symlink() else None


def _package_notice(path: Path, title: str) -> Notice | None:
    """One row per original package, using only its root-level documents."""
    if not path.is_dir() or path.is_symlink():
        return None
    documents = {file.name.casefold(): file for file in path.iterdir()
                 if file.is_file() and not file.is_symlink()}
    parts: list[str] = []
    primary: Path | None = None
    for name in PACKAGE_DOCUMENTS:
        file = documents.get(name.casefold())
        if file is None or not _regular_file(file):
            continue
        try:
            content = file.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        parts.append(f"{file.name}\n\n{content}")
        primary = file  # Prefer NOTICE for Open file when both are shown.
    if not parts:
        return None
    return Notice(title, primary, ("\n\n" + "-" * 40 + "\n\n").join(parts))


def content_notices(workspace_root: Path, tr=None) -> list[Notice]:
    """List original installed packages with documents, never generated views."""
    root = Path(workspace_root)
    found: list[Notice] = []
    component_root = root / "component_packages" / "installed"
    component_label = tr("licenses.component", "Card/Background") if tr else "Card/Background"
    media_label = tr("licenses.media_item", "CRS HTML package") if tr else "CRS HTML package"
    if component_root.is_dir() and not component_root.is_symlink():
        for kind in ("backgrounds", "cards"):
            directory = component_root / kind
            if not directory.is_dir() or directory.is_symlink():
                continue
            for package in sorted(directory.iterdir()):
                notice = _package_notice(package, f"{component_label}: {package.name}")
                if notice:
                    found.append(notice)

    media_root = root / "media"
    index = media_root / "media_library.json"
    if (not index.is_file() or index.is_symlink()
            or index.stat().st_size > MAX_CATALOG_BYTES):
        return found
    try:
        items = json.loads(index.read_text(encoding="utf-8")).get("items", [])
    except (OSError, UnicodeError, ValueError, AttributeError):
        return found
    if not isinstance(items, list):
        return found
    seen: set[Path] = set()
    managed_root = (media_root / "items").resolve()
    for item in items:
        if not isinstance(item, dict) or item.get("kind") != "html":
            continue
        if item.get("crs_scene_bake") or item.get("crs_named_source_id"):
            continue
        source = item.get("source")
        if not isinstance(source, dict) or source.get("type") != "local_html":
            continue
        relative = source.get("root")
        if not isinstance(relative, str) or not relative:
            continue
        package = (media_root / relative).resolve()
        if not package.is_relative_to(managed_root) or package in seen:
            continue
        seen.add(package)
        title = str(item.get("title") or item.get("id") or package.name)
        notice = _package_notice(package, f"{media_label}: {title}")
        if notice:
            found.append(notice)
    return found


def notice_text(notice: Notice, tr=None) -> str:
    if notice.summary:
        return notice.summary
    if notice.path is None or not _regular_file(notice.path):
        return tr("licenses.unavailable", "Notice file is unavailable.") if tr else "Notice file is unavailable."
    try:
        return notice.path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return (tr("licenses.unreadable", "Notice file could not be read as UTF-8 text. Open the file to inspect it.")
                if tr else "Notice file could not be read as UTF-8 text. Open the file to inspect it.")


def _offline_markdown_document(parent=None):
    """Deny resource requests even when Qt has a default resource provider."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QTextDocument

    class OfflineMarkdownDocument(QTextDocument):
        def loadResource(self, resource_type, name):
            # QTextDocument's default implementation can load local files and
            # data: URLs even after QTextBrowser.loadResource returns None.
            # A valid empty result also prevents fallback to Qt's default
            # resource provider, which an invalid/None result would allow.
            return QByteArray(b"")

    return OfflineMarkdownDocument(parent)


def _markdown_browser(parent):
    """Use Qt Markdown without allowing referenced resources or navigation."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtWidgets import QTextBrowser

    class OfflineMarkdownBrowser(QTextBrowser):
        def loadResource(self, resource_type, name):
            return QByteArray(b"")

    browser = OfflineMarkdownBrowser(parent)
    browser.setDocument(_offline_markdown_document(browser))
    browser.setReadOnly(True)
    browser.setOpenLinks(False)
    browser.setOpenExternalLinks(False)
    return browser


def _markdown_image_fragments(document):
    """Inspect all blocks, including blocks nested in Markdown tables."""
    def walk(frame):
        for item in frame:
            child = item.currentFrame()
            if child is not None:
                yield from walk(child)
                continue
            block = item.currentBlock()
            if not block.isValid():
                continue
            for fragment_item in block:
                fragment = fragment_item.fragment()
                if fragment.isValid() and fragment.charFormat().isImageFormat():
                    yield fragment

    return list(walk(document.rootFrame()))


def _remove_markdown_images(document) -> None:
    from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextFormat

    images = [
        (fragment.position(), fragment.length(),
         fragment.charFormat().stringProperty(QTextFormat.Property.ImageAltText))
        for fragment in _markdown_image_fragments(document)
    ]
    for position, length, alternate in sorted(images, reverse=True):
        if length != 1:
            raise ValueError("Unexpected Markdown image fragment")
        cursor = QTextCursor(document)
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(alternate or "[image]", QTextCharFormat())
    if _markdown_image_fragments(document):
        raise ValueError("Markdown image remained after sanitization")


def _show_software_markdown(browser, preview, stack, contents: str) -> bool:
    """Attach only a fully sanitized document; otherwise show original plain text."""
    from PySide6.QtGui import QTextDocument

    document = None
    try:
        document = _offline_markdown_document()
        document.setLayoutEnabled(False)
        document.setMarkdown(
            contents,
            QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
            QTextDocument.MarkdownFeature.MarkdownNoHTML,
        )
        _remove_markdown_images(document)
        if _markdown_image_fragments(document):
            raise ValueError("Markdown image remained after sanitization")
        document.setParent(browser)
        browser.setDocument(document)
        document.setLayoutEnabled(True)
        stack.setCurrentWidget(browser)
        return True
    except Exception:
        # The original bytes remain on disk and Open file still targets them.
        # No unsanitized document may remain attached to the viewer.
        if document is not None:
            if browser.document() is document:
                browser.setDocument(_offline_markdown_document(browser))
            else:
                document.deleteLater()
        preview.setPlainText(contents)
        stack.setCurrentWidget(preview)
        return False


def _software_reference_index(notices: list[Notice], current: Notice | None,
                              url, application_root: Path) -> int | None:
    """Recognize explicitly registered links between Software documents."""
    root = Path(application_root)
    if current is None or not url.isRelative() or url.hasQuery() or url.hasFragment():
        return None
    scope = root / "LICENSE-SCOPE.md"
    shared_root = root / "project_licenses" if root.name == "_internal" else root
    materials = shared_root / MATERIALS_PERMISSIONS
    cef_reference = "cef_custom_html_runtime/LICENSE-CEF.txt"
    if current.path == scope:
        targets = {
            "LICENSE": root / "LICENSE",
            cef_reference: (shared_root / "CEF/LICENSE-CEF.txt"
                            if root.name == "_internal" else root / cef_reference),
            MATERIALS_PERMISSIONS: materials,
        }
    elif current.path == materials:
        targets = {"../LICENSE-SCOPE.md": scope}
    else:
        return None
    target = targets.get(url.toString())
    if target is None:
        return None
    return next((index for index, notice in enumerate(notices)
                 if notice.path == target and notice.path.is_file()), None)


def _folder_path_label(parent):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QSizePolicy

    class FolderPathLabel(QLabel):
        def __init__(self, parent):
            super().__init__(parent)
            self._full_path = ""
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.setTextFormat(Qt.TextFormat.PlainText)

        def setFolder(self, folder: Path | None) -> None:
            self._full_path = str(folder) if folder is not None else ""
            tooltip = ""
            if self._full_path:
                tooltip = f'<p style="white-space: pre-wrap">{escape(self._full_path)}</p>'
            self.setToolTip(tooltip)
            self._refresh_text()

        def _refresh_text(self) -> None:
            self.setText(self.fontMetrics().elidedText(
                self._full_path, Qt.TextElideMode.ElideMiddle, max(0, self.width() - 2)
            ))

        def resizeEvent(self, event) -> None:
            super().resizeEvent(event)
            self._refresh_text()

    return FolderPathLabel(parent)


def show_licenses_and_notices(parent, application_root: Path, workspace_root: Path, tr) -> None:
    """Display local notices without embedding third-party terms in the UI."""
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (
        QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
        QPlainTextEdit, QPushButton, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
    )

    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("dialogs.licenses_notices", "Licenses & Notices"))
    dialog.resize(850, 580)
    layout = QVBoxLayout(dialog)
    tabs = QTabWidget(dialog)
    layout.addWidget(tabs, 1)
    software, license_folder = software_notices(application_root, tr)
    portable = Path(application_root).name == "_internal"
    content = content_notices(workspace_root, tr)

    def make_tab(title: str, description: str, notices: list[Notice],
                 folder: Path | None = None, *, markdown: bool = False) -> None:
        page = QWidget(tabs)
        vertical = QVBoxLayout(page)
        note = QLabel(description, page)
        note.setWordWrap(True)
        vertical.addWidget(note)
        splitter = QSplitter(Qt.Orientation.Horizontal, page)
        entries = QListWidget(splitter)
        preview = QPlainTextEdit(splitter)
        preview.setReadOnly(True)
        preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        view = QStackedWidget(splitter) if markdown else preview
        formatted = _markdown_browser(view) if markdown else None
        if markdown:
            view.addWidget(preview)
            view.addWidget(formatted)
        splitter.addWidget(entries)
        splitter.addWidget(view)
        splitter.setStretchFactor(1, 2)
        vertical.addWidget(splitter, 1)
        row = QHBoxLayout()
        open_file = QPushButton(tr("licenses.open_file", "Open file"), page)
        open_folder = QPushButton(tr("licenses.open_folder", "Open folder"), page)
        open_file.setObjectName("licenseOpenFile")
        open_folder.setObjectName("licenseOpenFolder")
        folder_path = _folder_path_label(page)
        folder_path.setObjectName("licenseFolderPath")
        row.addWidget(open_file)
        row.addWidget(open_folder)
        row.addWidget(folder_path, 1)
        vertical.addLayout(row)
        for item in notices:
            entries.addItem(item.title)

        def selected() -> Notice | None:
            index = entries.currentRow()
            return notices[index] if 0 <= index < len(notices) else None

        selected_folder: Path | None = None

        def folder_for_selection() -> Path | None:
            item = selected()
            candidate = (item.path.parent if item and item.path and item.path.is_file()
                         else folder)
            if candidate is None:
                return None
            try:
                resolved = candidate.resolve(strict=True)
                return resolved if resolved.is_dir() else None
            except (OSError, RuntimeError):
                return None

        def changed() -> None:
            nonlocal selected_folder
            item = selected()
            contents = (notice_text(item, tr) if item else
                        tr("licenses.none", "No notice selected."))
            if formatted is not None and item and item.path and item.path.suffix.casefold() == ".md":
                _show_software_markdown(formatted, preview, view, contents)
            else:
                preview.setPlainText(contents)
                if formatted is not None:
                    view.setCurrentWidget(preview)
            open_file.setEnabled(bool(item and item.path and item.path.is_file()))
            selected_folder = folder_for_selection()
            folder_path.setFolder(selected_folder)
            open_folder.setEnabled(selected_folder is not None)

        def open_selected_file() -> None:
            item = selected()
            if item and item.path and item.path.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path)))

        def open_selected_folder() -> None:
            if selected_folder is not None and selected_folder.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(selected_folder)))

        def open_software_link(url: QUrl) -> None:
            target = _software_reference_index(notices, selected(), url, application_root)
            if target is not None:
                entries.setCurrentRow(target)
            elif url.isValid() and url.scheme() in {"http", "https"} and url.host():
                QDesktopServices.openUrl(url)

        entries.currentRowChanged.connect(changed)
        if formatted is not None:
            formatted.anchorClicked.connect(open_software_link)
        open_file.clicked.connect(open_selected_file)
        open_folder.clicked.connect(open_selected_folder)
        if notices:
            entries.setCurrentRow(0)
        else:
            changed()
        tabs.addTab(page, title)

    make_tab(
        tr("licenses.software", "Software"),
        tr("licenses.software_note",
           "Software licenses and acknowledgments for the Chi Rho Studio project. Some components are platform-specific. Original license documents remain available through Open file and Open folder."),
        software, license_folder, markdown=True,
    )
    make_tab(
        tr("licenses.content", "Package documents"),
        tr("licenses.content_note",
           "This tab shows LICENSE.md and NOTICE.md from original installed packages. "
           "For usage instructions, open Package Help in the item's Details. "
           "Check Bible, Hymn, and image rights in each item's Details and original source."),
        content,
    )
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dialog)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()
