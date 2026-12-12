"""Optional, package-owned operator instructions for the currently shown HTML."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QToolTip

from .html_package_policy import html_package_root_for_url
from .text_safety import plain_text_tooltip

TOOLTIP_FILENAME = 'tooltip.json'
MAX_TOOLTIP_BYTES = 16 * 1024
MAX_TOOLTIP_CHARACTERS = 4000
MAX_TOOLTIP_LINES = 60


def read_operator_tooltip(root: Path) -> str:
    """Read plain text only; malformed optional help never blocks playback."""
    try:
        root = Path(root)
        path = root / TOOLTIP_FILENAME
        if root.is_symlink() or path.is_symlink() or not path.is_file():
            return ''
        if path.resolve() != root.resolve() / TOOLTIP_FILENAME:
            return ''
        with path.open('rb') as stream:
            raw = stream.read(MAX_TOOLTIP_BYTES + 1)
        if len(raw) > MAX_TOOLTIP_BYTES:
            return ''
        payload = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(payload, dict):
            return ''
        if set(payload) == {'lines'}:
            lines = payload['lines']
            if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
                return ''
            text = '\n'.join(lines)
        elif set(payload) == {'text'} and isinstance(payload['text'], str):
            text = payload['text']
        else:
            return ''
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        if (not text.strip() or '\x00' in text or len(text) > MAX_TOOLTIP_CHARACTERS
                or len(text.split('\n')) > MAX_TOOLTIP_LINES):
            return ''
        return text
    except (OSError, ValueError, UnicodeError, RecursionError, RuntimeError):
        return ''


class PackageOperatorHelpReader:
    """Resolve the visible package by URL; cache reads until its file changes."""
    def __init__(self, user_assets_dir):
        self.user_assets_dir = Path(user_assets_dir)
        self._signature = None
        self._text = ''

    def text_for(self, snapshot: dict) -> str:
        active = (
            str(snapshot.get('content_type', '')).casefold() in {'announcement', 'media'}
            and str(snapshot.get('media_kind', '')).casefold() == 'html'
            and not any(snapshot.get(key, False) for key in ('idle', 'blank', 'transparent_blank'))
        )
        if not active:
            self._signature, self._text = None, ''
            return ''
        url = str(snapshot.get('html_url') or snapshot.get('media_url') or '')
        try:
            root = html_package_root_for_url(self.user_assets_dir, url)
            if root is None:
                self._signature, self._text = None, ''
                return ''
            path = root / TOOLTIP_FILENAME
            if path.is_symlink():
                raise ValueError('Redirected tooltip')
            stat = path.stat()
            signature = (url, stat.st_dev, stat.st_ino, stat.st_size,
                         stat.st_mtime_ns, stat.st_ctime_ns)
        except (OSError, ValueError, RuntimeError):
            self._signature, self._text = None, ''
            return ''
        if signature != self._signature:
            self._text = read_operator_tooltip(root)
            self._signature = signature
        return self._text


class PackageOperatorHelpController:
    """Update the existing CRS info button without translating package text."""
    def __init__(self, button, user_assets_dir):
        self.button = button
        self.reader = PackageOperatorHelpReader(user_assets_dir)
        self._text = ''
        self.button.hide()

    def refresh(self, snapshot: dict) -> None:
        text = self.reader.text_for(snapshot)
        if text != self._text:
            if self.button.hasFocus() or self.button.underMouse():
                QToolTip.hideText()
            self.button.setToolTip(plain_text_tooltip(text) if text else '')
            self.button.setAccessibleDescription(text)
            self._text = text
        self.button.setVisible(bool(text))
