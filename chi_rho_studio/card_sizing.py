"""Stable library text used for card calculations independently of playback."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
from time import perf_counter
import weakref
import json
from PySide6.QtCore import QObject, QTimer, QCoreApplication
from PySide6.QtGui import QFontMetricsF, QFont, QTextBlockFormat, QTextCursor, QTextDocument

from .database import scripture_display_text

_SAMPLE_CACHE: dict[tuple, dict] = {}


def _library_stamp(databases) -> tuple:
    result = []
    for database in databases:
        if database is None:
            continue
        path = Path(database.path).resolve()
        files = []
        for candidate in (path, Path(str(path) + '-wal')):
            try:
                stat = candidate.stat()
                files.append((stat.st_mtime_ns, stat.st_size))
            except FileNotFoundError:
                files.append(None)
        result.append((str(path), tuple(files)))
    return tuple(result)


def _sample_library_identity(databases, content_type):
    return (tuple(str(Path(database.path).resolve()) for database in databases),
            library_content_version(databases, content_type))


def library_card_sizing_sample(databases, content_type: str, style: dict, theme: dict, *, owner=None, ready_method="", request_slot="", translation_id=None) -> dict:
    """Select the limiting wrapped text for the requested calculation axis.

    Qt ranks the candidates; Chromium measures the chosen reference using the
    output font/line spacing and actual card viewport. Cached results depend on
    stable library content identities and typography, never on the displayed preview text.
    """
    global _BIBLE_SIZER
    if style.get('card_size') not in {'auto_height', 'auto_width'} or content_type not in {'bible', 'hymn'}:
        if _BIBLE_SIZER is not None and owner is not None:
            _BIBLE_SIZER.cancel(owner, ready_method, request_slot)
        return {}
    databases = tuple(database for database in databases if database is not None)
    width = 100 if style.get('card_size') == 'auto_width' else int(style.get('card_width', 82))
    if style.get('card_fill_edge') and style.get('card_position') in {'top', 'bottom'}:
        width = 100
    columns = content_type == 'bible' and bool(style.get('parallel_enabled')) and style.get('parallel_layout') == 'side_by_side'
    family = str(theme.get('font_family', 'Sans Serif'))
    typography = (content_type, width, int(style.get('font_size', 50)),
                  int(style.get('line_spacing', 132)), family, columns)
    if style.get('card_size') == 'auto_width':
        height = int(style.get('card_height', 78))
        if style.get('card_fill_edge') and style.get('card_position') in {'left', 'right'}:
            height = 100
        typography += ('width', height)
    key = (_sample_library_identity(databases, content_type), typography, translation_id)
    if key in _SAMPLE_CACHE:
        return dict(_SAMPLE_CACHE[key])
    if isinstance(owner, QObject):
        if _BIBLE_SIZER is None:
            _BIBLE_SIZER = _BatchedBibleSizer(QCoreApplication.instance())
        return _BIBLE_SIZER.request(key, databases, typography, owner, ready_method, request_slot, content_type, translation_id)
    scan = _scan_sample(databases, content_type, typography, translation_id)
    while True:
        try:
            next(scan)
        except StopIteration as completed:
            sample = completed.value
            break
    _cache_sample(key, sample)
    return dict(sample)


def _cache_sample(key, sample):
    if len(_SAMPLE_CACHE) >= 32:
        _SAMPLE_CACHE.pop(next(iter(_SAMPLE_CACHE)))
    _SAMPLE_CACHE[key] = dict(sample)


def _scan_sample(databases, content_type, typography, translation_id=None):
    document = QTextDocument()
    font = QFont()
    font.setFamilies([name.strip().strip("\"'") for name in typography[4].split(',') if name.strip()])
    font.setPixelSize(typography[2])
    document.setDefaultFont(font)
    document.setDocumentMargin(0)
    line_format = QTextBlockFormat()
    line_format.setLineHeight(typography[2] * typography[3] / 100, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
    text_width = 1920 * typography[1] / 100 * 0.88
    document.setTextWidth(max(1, (text_width - 34) / 2 - 29 if typography[5] else text_width))
    sample = {'text': '', 'label': ''}
    greatest_height = -1.0
    preserve_hymn_lines = content_type == 'hymn' and len(typography) > 6 and typography[6] == 'width'
    metrics = QFontMetricsF(font)
    longest_line = ''
    widest_section = None
    greatest_line_width = -1.0
    layout_cache = {}
    for database_index, database in enumerate(databases):
        with closing(database.connect()) as connection:
            query = ("SELECT id, translation_id, book_code, book_name, chapter, verse, verse_label, paragraph_start, text, verse_label AS label FROM verses"
                     if content_type == 'bible' else
                     "SELECT hymn_id, position, text, '' AS label FROM hymn_sections ORDER BY hymn_id, position")
            parameters = ()
            if content_type == 'bible' and translation_id is not None:
                query += " WHERE translation_id = ?"
                parameters = (int(translation_id),)
            for row in connection.execute(query, parameters):
                text = str(row['text'] or '').strip()
                if content_type == 'bible':
                    text = scripture_display_text(text)
                if not text:
                    yield
                    continue
                if preserve_hymn_lines:
                    for line in text.splitlines():
                        # Chromium pre-line preserves breaks but collapses spaces.
                        line = ' '.join(line.split())
                        line_width = metrics.horizontalAdvance(line)
                        if line_width > greatest_line_width:
                            longest_line, greatest_line_width = line, line_width
                            widest_section = (database_index, dict(row))
                label = str(row['label'] or '')
                layout_key = (text, label)
                height = layout_cache.get(layout_key)
                if height is None:
                    document.setPlainText(f'{label} {text}' if label else text)
                    cursor = QTextCursor(document)
                    cursor.select(QTextCursor.SelectionType.Document)
                    cursor.mergeBlockFormat(line_format)
                    height = document.size().height()
                    if len(typography) > 6 and typography[6] == 'width':
                        # Rank by width required at the fixed height. Preserve
                        # explicit hymn lines; impossible heights rank by their
                        # full-width wrapped height to choose an overflow sample.
                        available = 1080 * typography[7] / 100 * 0.84 - 72 - typography[2] * typography[3] / 100
                        low, high = 20, 100
                        document.setTextWidth(1920 * 0.88)
                        full_height = document.size().height()
                        if full_height > available:
                            height = 101 + full_height
                        else:
                            while low < high:
                                middle = (low + high) // 2
                                document.setTextWidth(1920 * middle / 100 * 0.88)
                                if document.size().height() <= available:
                                    high = middle
                                else:
                                    low = middle + 1
                            height = low
                        document.setTextWidth(text_width)
                    if len(layout_cache) >= 32768:
                        layout_cache.pop(next(iter(layout_cache)))
                    layout_cache[layout_key] = height
                if height > greatest_height:
                    greatest_height = height
                    sample = {'text': text, 'label': label}
                    if content_type == 'bible':
                        sample['verse'] = dict(row, text=text)
                    else:
                        sample['preview_section'] = dict(row)
                        sample['source_database'] = database_index
                yield
    if preserve_hymn_lines:
        sample['longest_line'] = longest_line
        if widest_section is not None:
            sample['source_database'], sample['preview_section'] = widest_section
    sample['requirements'] = {
        'layout': max(0.0, greatest_height),
        'line_width': max(0.0, greatest_line_width),
    }
    return sample


_BIBLE_SIZER = None


class _BatchedBibleSizer(QObject):
    """Rank Bible/Hymn layout in short event-loop slices, never a blocking scan."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs = {}
        self.timer = QTimer(self)
        self.timer.setInterval(0)
        self.timer.timeout.connect(self.advance)
        self.last_samples = {}

    def cancel(self, owner, ready_method, request_slot=""):
        for key, job in list(self.jobs.items()):
            for slot in list(job['listeners']):
                if slot[:3] == (id(owner), ready_method, request_slot):
                    del job['listeners'][slot]
            if not job['listeners']:
                job['scan'].close()
                del self.jobs[key]
        if not self.jobs:
            self.timer.stop()

    def request(self, key, databases, typography, owner, ready_method, request_slot="", content_type="bible", translation_id=None):
        # Superseded slider settings do not leave a queue of obsolete scans.
        # Preserve distinct parallel/non-parallel geometry requests.
        slot = (id(owner), ready_method, request_slot, content_type, typography[5])
        for old_key, job in list(self.jobs.items()):
            if old_key != key:
                job['listeners'].pop(slot, None)
                if not job['listeners']:
                    job['scan'].close()
                    del self.jobs[old_key]
        if key not in self.jobs:
            self.jobs[key] = {'scan': _scan_sample(databases, content_type, typography, translation_id), 'listeners': {}, 'databases': databases, 'content_type': content_type}
        self.jobs[key]['listeners'][slot] = (weakref.ref(owner), ready_method)
        self.timer.start()
        # Keep the last library reference while rescanning. On the first scan
        # the renderer holds a stable full-height card, not the selected verse.
        return {**self.last_samples.get(key[1:], {}), 'pending': True}

    def advance(self):
        deadline = perf_counter() + 0.006
        while self.jobs and perf_counter() < deadline:
            key = next(iter(self.jobs))
            job = self.jobs[key]
            if not any(ref() is not None for ref, _ in job['listeners'].values()):
                job['scan'].close()
                del self.jobs[key]
                continue
            try:
                next(job['scan'])
            except StopIteration as completed:
                sample = completed.value
                # A library changed during scanning must be requested afresh.
                # The original pre-scan content identity remains part of the cache key.
                if _sample_library_identity(job['databases'], job['content_type']) != key[0]:
                    del self.jobs[key]
                    for ref, method in tuple(job['listeners'].values()):
                        owner = ref()
                        if owner is not None and method:
                            try:
                                getattr(owner, method)()
                            except RuntimeError:
                                pass
                    continue
                _cache_sample(key, sample)
                if len(self.last_samples) >= 32 and key[1:] not in self.last_samples:
                    self.last_samples.pop(next(iter(self.last_samples)))
                self.last_samples[key[1:]] = dict(sample)
                del self.jobs[key]
                for ref, method in tuple(job['listeners'].values()):
                    owner = ref()
                    if owner is not None and method:
                        try:
                            getattr(owner, method)()
                        except RuntimeError:
                            pass  # Qt owner was destroyed while work was queued.
            except Exception:
                job['scan'].close()
                del self.jobs[key]
                self.timer.stop()
                raise
        if not self.jobs:
            self.timer.stop()


def library_content_version(databases, content_type):
    """Stable content identity; settings writes and WAL checkpoints do not count."""
    versions = []
    for database in databases:
        if database is None:
            continue
        with closing(database.connect()) as connection:
            if content_type == 'bible':
                rows = [tuple(row) for row in connection.execute(
                    'SELECT id, content_fingerprint FROM translations ORDER BY id')]
            else:
                rows = [tuple(row) for row in connection.execute(
                    'SELECT id, updated_at FROM hymns ORDER BY id')]
        if content_type == 'bible':
            # Normal imports already store their canonical content identity.
            # Fill a missing identity once, using the existing database API.
            rows = [(identifier, fingerprint or database.translation_fingerprint(identifier))
                    for identifier, fingerprint in rows]
        versions.append(tuple(rows))
    return tuple(versions)


def card_sizing_basis(databases, content_type, style, theme, *, owner=None, ready_method=""):
    """Persist the inputs used for a manual sizing result, not preview content."""
    fields = ('card_width', 'card_position', 'card_fill_edge', 'font_size',
              'line_spacing', 'parallel_enabled', 'parallel_layout')
    version = "content-layout-v3"
    if style.get('card_size') == 'auto_width':
        fields = tuple('card_height' if field == 'card_width' else field for field in fields)
        version = "content-hymn-width-v2" if content_type == 'hymn' else "content-width-v1"
    databases = tuple(database for database in databases if database is not None)
    sample = library_card_sizing_sample(databases, content_type, style, theme,
        owner=owner, ready_method=ready_method, request_slot="library-review") if owner is not None else {}
    coverage = ({'pending': True} if sample.get('pending') else
                {'requirements': sample['requirements']} if 'requirements' in sample else None)
    return json.dumps([version, library_content_version(databases, content_type), content_type,
                       {key: style.get(key) for key in fields},
                       theme.get('font_family'), coverage],
                      sort_keys=True, ensure_ascii=False)


def card_sizing_basis_matches(saved: str, current: str) -> bool:
    """Compare saved calculation inputs using position's effective fill axis.

    Keep the persisted format so existing calculations remain valid. Ordinary
    position changes only move the card; edge filling changes its dimensions.
    Card appearance is decorative, so legacy identity/stylesheet fields do not
    invalidate an otherwise current measurement.
    """
    if not saved or not current:
        return False
    if saved == current:
        return True
    def geometry_basis(value):
        basis = json.loads(value)
        if not isinstance(basis, list) or len(basis) != 6 or not isinstance(basis[3], dict):
            raise ValueError("Invalid card sizing basis")
        fields = basis[3]
        for key in ('card_source', 'card_id', 'card_image_style', 'card_image_id'):
            fields.pop(key, None)
        basis[5] = None  # Legacy Card stylesheet identity is not a sizing input.
        position = fields.pop('card_position', 'center')
        fill = bool(fields.pop('card_fill_edge', False))
        fields['fill_axis'] = (
            'width' if fill and position in {'top', 'bottom'} else
            'height' if fill and position in {'left', 'right'} else '')
        return basis
    try:
        previous = geometry_basis(saved)
        latest = geometry_basis(current)
        # Match typography/geometry first. A smaller library never excuses
        # changed font, spacing, width, height, or effective edge filling.
        if previous[:1] + previous[2:] != latest[:1] + latest[2:]:
            return False
        if previous[1] == latest[1]:
            return True
        previous_coverage = json.loads(saved)[5]
        latest_coverage = json.loads(current)[5]
        if not isinstance(previous_coverage, dict) or 'requirements' not in previous_coverage:
            return False
        # Wait for the background comparison without changing dimensions or
        # issuing a content warning before its result is known.
        if isinstance(latest_coverage, dict) and latest_coverage.get('pending'):
            return True
        if not isinstance(latest_coverage, dict) or 'requirements' not in latest_coverage:
            return False
        old = previous_coverage['requirements']
        new = latest_coverage['requirements']
        return all(float(new[name]) <= float(old[name]) + 0.01
                   for name in ('layout', 'line_width'))
    except (ValueError, TypeError, KeyError, IndexError):
        return False


def adopt_card_sizing_coverage(saved: str, current: str) -> str:
    """Attach/update proven library coverage without resizing a saved card."""
    if not card_sizing_basis_matches(saved, current):
        return saved
    try:
        previous, latest = json.loads(saved), json.loads(current)
        coverage = latest[5]
        if not isinstance(coverage, dict) or 'requirements' not in coverage:
            return saved
        old = previous[5]
        if isinstance(old, dict) and 'requirements' in old:
            coverage = {'requirements': {
                name: max(float(old['requirements'][name]), float(coverage['requirements'][name]))
                for name in ('layout', 'line_width')
            }}
        latest[5] = coverage
        return json.dumps(latest, sort_keys=True, ensure_ascii=False)
    except (ValueError, TypeError, KeyError, IndexError):
        return saved
