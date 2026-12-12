"""Display untrusted text literally in Qt surfaces that auto-detect rich text."""
from html import escape


def plain_text_tooltip(value: object) -> str:
    """Qt tooltips have no PlainText switch; supply escaped text inside fixed markup."""
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text:
        return ""
    return "<qt>" + escape(text).replace("\n", "<br/>") + "</qt>"
