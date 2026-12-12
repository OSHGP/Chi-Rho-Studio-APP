"""GUI adapter for cancellable, read-only image contrast batches."""
from pathlib import Path
from dataclasses import dataclass
from PySide6.QtCore import QObject, QTimer, Signal

from .html_scene_contrast import contrast_image_values
from .image_contrast import analyze_image_path
from .media_library import MediaLibraryError
from .settings_bake_status import SettingsBakeStatusWorker


@dataclass(frozen=True)
class ContrastRequest:
    visible_id: str
    path: str


def _evaluate(request):
    return analyze_image_path(Path(request.path)) if request.path else None


class HtmlSceneContrastPreview(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = SettingsBakeStatusWorker(_evaluate)
        self._key = None
        self._maps = {}
        self._urls = ()
        self._closed = False
        self._generation = None
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._poll)

    def snapshot(self, library, media, manifest, controls):
        if self._closed:
            return {}
        urls = contrast_image_values(manifest, controls)
        requests, fingerprints = [], []
        for url in urls:
            try:
                # Existing resolver enforces the Media item's ownership and root.
                path = library.resolve_html_scene_image_asset(str(media['id']), url)
                stat = path.stat()
                requests.append(ContrastRequest(url, str(path)))
                fingerprints.append((url, str(path), stat.st_size, stat.st_mtime_ns))
            except (ValueError, OSError, KeyError, MediaLibraryError):
                requests.append(ContrastRequest(url, ''))
                fingerprints.append((url, '', 0, 0))
        key = (str(media.get('id', '')), tuple(fingerprints))
        if key != self._key:
            self._key, self._urls = key, urls
            self._maps = {url: None for url in urls}
            self._worker.invalidate()
            self._timer.stop()
            if requests:
                self._generation = self._worker.submit(tuple(requests))
                self._timer.start()
        return dict(self._maps)

    def _poll(self):
        result = self._worker.take_result()
        if result is None or self._closed:
            return
        generation, results = result
        if generation != self._generation:
            return
        self._timer.stop()
        # Worker exceptions are an unavailable map, never a guessed color.
        self._maps = {url: value if isinstance(value, dict) else None
                      for url, value in results if url in self._urls}
        self.changed.emit()

    def close(self, *_args):
        self._closed = True
        self._timer.stop()
        self._worker.close()
        self._maps = {}
