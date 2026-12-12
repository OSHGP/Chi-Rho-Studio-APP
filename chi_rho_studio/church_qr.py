from __future__ import annotations

import io

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from qrcode.image.svg import SvgPathImage


def qr_svg_bytes(value: str) -> bytes:
    """Return a deterministic SVG QR code for non-empty text."""
    text = str(value or "").strip()
    if not text:
        raise ValueError("QR content cannot be empty")

    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(text)
    qr.make(fit=True)

    image = qr.make_image(
        image_factory=SvgPathImage,
    )

    output = io.BytesIO()
    image.save(output)
    return output.getvalue()
