"""Bounded, cached still-image analysis. No browser or workspace access API."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
from pathlib import Path

GRID_SIZE = 32
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 64 * 1024 * 1024
# Only trusted callers submit already-authorized bytes. One decoder is active.
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="crs-image-contrast")


@lru_cache(maxsize=256)
def _linear(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4


# Cache small results, never full source bytes. Accessed only by _POOL's worker.
_CACHE: dict[str, dict | None] = {}


def _analyze(data: bytes) -> dict | None:
    checksum = hashlib.sha256(data).hexdigest()
    if checksum in _CACHE:
        result = _CACHE.pop(checksum)
        _CACHE[checksum] = result
        return dict(result) if result is not None else None
    result = _decode(data, checksum)
    _CACHE[checksum] = result
    while len(_CACHE) > 128:
        del _CACHE[next(iter(_CACHE))]
    return dict(result) if result is not None else None


def _decode(data: bytes, checksum: str) -> dict | None:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
    from PySide6.QtGui import QColorSpace, QImageReader

    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    # Do not render SVG/external references or sample arbitrary animation frames.
    if bytes(reader.format()).lower() not in {b"png", b"jpeg", b"webp"}:
        return None
    size = reader.size()
    width, height = size.width(), size.height()
    if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
        return None
    if reader.supportsAnimation() and reader.imageCount() != 1:
        return None
    rotated = bool(reader.transformation().value & 4)
    reader.setScaledSize(QSize(GRID_SIZE, GRID_SIZE))
    image = reader.read()
    if image.isNull():
        return None
    if image.colorSpace().isValid():
        image = image.convertedToColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))
    if image.width() != GRID_SIZE or image.height() != GRID_SIZE:
        image = image.scaled(GRID_SIZE, GRID_SIZE)
    luma, alpha, rgb = bytearray(), bytearray(), bytearray()
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            color = image.pixelColor(x, y)
            value = (.2126 * _linear(color.red()) + .7152 * _linear(color.green())
                     + .0722 * _linear(color.blue()))
            luma.append(round(255 * value))
            alpha.append(color.alpha())
            rgb.extend((color.red(), color.green(), color.blue()))
    return {"version": 1, "checksum_sha256": checksum,
            "width": height if rotated else width, "height": width if rotated else height,
            "columns": GRID_SIZE, "rows": GRID_SIZE,
            "luma": luma.hex(), "alpha": alpha.hex(), "rgb": rgb.hex()}


def analyze_image_bytes(data: bytes) -> dict | None:
    """Decode on the analysis worker; explicit Bake may wait on a cache miss.

    Preview callers run in their own cancellable background batch, never the
    GUI thread. Decoder failures are optional-analysis failures, not Bake errors.
    """
    if not data or len(data) > MAX_IMAGE_BYTES:
        return None
    try:
        return _POOL.submit(_analyze, bytes(data)).result()
    except Exception:
        return None


def analyze_image_path(path: Path) -> dict | None:
    try:
        with Path(path).open("rb") as handle:
            data = handle.read(MAX_IMAGE_BYTES + 1)
        return analyze_image_bytes(data)
    except OSError:
        return None
