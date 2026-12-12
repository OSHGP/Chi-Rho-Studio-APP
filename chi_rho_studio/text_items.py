"""Queue-owned text and a small, literal, direction-aware Markdown subset."""
from __future__ import annotations

import re
import hashlib
import json
import math
import unicodedata

MAX_TEXT_LENGTH = 20_000
# Editor-only visual placeholder, recognized to repair the first editor release.
HORIZONTAL_RULE_PLACEHOLDER = "\u2500" * 18
REVEAL_MODES = {"all", "cue", "automatic"}


def text_direction(text: str) -> str:
    for char in text:
        direction = unicodedata.bidirectional(char)
        if direction in {"R", "AL"}:
            return "rtl"
        if direction == "L":
            return "ltr"
    return "ltr"


def inline_tokens(text: str) -> list[dict]:
    """Restricted paired emphasis with backslash escapes, never HTML parsing."""
    tokens = []
    def append(value, style="plain"):
        if not value:
            return
        if tokens and tokens[-1]["style"] == style:
            tokens[-1]["text"] += value
        else:
            tokens.append({"text": value, "style": style})
    # Hide escaped punctuation before looking for paired emphasis.
    escaped = {}
    def protect(match):
        key = chr(0xF0000 + len(escaped))
        while key in text or key in escaped:
            key = chr(ord(key) + 1)
        escaped[key] = match[1]
        return key
    safe = re.sub(r"\\([\\*#.+()!\[\]_-]|\d(?=\d*[.)](?:\s|$)))", protect, text)
    def restore(value):
        return "".join(escaped.get(char, char) for char in value)
    for part in re.split(r"(\*\*\*[^*\n]+\*\*\*|\*\*[^*\n]+\*\*|\*[^*\n]+\*)", safe):
        if re.fullmatch(r"\*\*\*[^*\n]+\*\*\*", part):
            append(restore(part[3:-3]), "strong_em")
        elif re.fullmatch(r"\*\*[^*\n]+\*\*", part):
            append(restore(part[2:-2]), "strong")
        elif re.fullmatch(r"\*[^*\n]+\*", part):
            append(restore(part[1:-1]), "em")
        else:
            append(restore(part))
    return tokens


def parse_text(text: str) -> tuple[list[dict], int]:
    """Introductory text is visible; list points and following prose groups reveal."""
    rows = []
    step = 0
    body_started = False
    in_prose_group = True
    list_parent_step = None
    # split, rather than splitlines, preserves every authored empty line.
    for line in text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n").split("\n"):
        if not line.strip():
            rows.append({"kind": "blank", "step": 0, "tokens": []})
            continue
        if line.strip() == "---":
            rows.append({"kind": "rule", "step": 0, "tokens": []})
            list_parent_step = None
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        bullet = re.match(r"^(\s*)([-+*]|\d+[.)])\s+(.+)$", line)
        kind, level, marker, value = "line", 0, "", line
        if heading:
            kind, level, value = "heading", len(heading[1]), heading[2]
        elif bullet:
            kind = "list"
            level = min(8, len(bullet[1].expandtabs(4)) // 2)
            marker = "•" if bullet[2] in "-+*" else bullet[2]
            value = bullet[3]
        if value == HORIZONTAL_RULE_PLACEHOLDER:
            rows.append({"kind": "rule", "step": 0, "tokens": []})
            list_parent_step = None
            continue
        # All introductory prose/headings form the initial visible block.
        # Each main list item advances one cue; nested items share its cue.
        # Prose/headings after a list form one block until the next list.
        if bullet:
            if level > 0 and list_parent_step is not None:
                row_step = list_parent_step
            else:
                step += 1
                row_step = step
            list_parent_step = row_step
            body_started = True
            in_prose_group = False
        else:
            if body_started and not in_prose_group:
                step += 1
            row_step = step
            in_prose_group = True
            list_parent_step = None
        rows.append({"kind": kind, "level": level, "marker": marker,
                     "tokens": inline_tokens(value), "step": row_step})
    # Rules belong to the next visible content cue. A trailing rule uses the
    # preceding cue; neither rules nor blank lines consume operator presses.
    for index, row in enumerate(rows):
        if row["kind"] == "rule":
            row["step"] = next((r["step"] for r in rows[index + 1:]
                                if r["kind"] not in {"rule", "blank"}), step)
    return rows, step


def normalize_text_item(item: dict) -> dict:
    result = dict(item)
    title = str(item.get("text_title", item.get("reference", "")))[:300].strip()
    body = str(item.get("text_body", ""))[:MAX_TEXT_LENGTH]
    mode = str(item.get("text_reveal", "all"))
    direction = str(item.get("text_direction", "auto"))
    alignment = str(item.get("text_alignment", "center"))
    title_alignment = str(item.get("text_title_alignment", "center"))
    try:
        interval = float(item.get("text_interval", 5))
    except (TypeError, ValueError, OverflowError):
        interval = 5.0
    if not math.isfinite(interval):
        interval = 5.0
    interval = max(0.5, min(300.0, interval))
    result.update(type="text", reference=title or next(
        (line.lstrip("# ")[:100] for line in body.splitlines() if line.strip()), ""),
        text_title=title, text_body=body,
        text_content_anchor=item.get("text_content_anchor") if item.get("text_content_anchor") in {"top", "center", "bottom"} else "default",
        text_remember_position=item.get("text_remember_position", False) is True,
        text_show_title=item.get("text_show_title", False) is True,
        text_title_alignment=title_alignment if title_alignment in {"start", "left", "center", "right"} else "center",
        text_reveal=mode if mode in REVEAL_MODES else "all",
        text_interval=interval,
        text_direction=direction if direction in {"auto", "ltr", "rtl"} else "auto",
        text_alignment=alignment if alignment in {"start", "left", "center", "right"} else "start")
    return result


def text_content_key(item: dict) -> str:
    item = normalize_text_item(item)
    content = {key: item[key] for key in (
        "text_body", "text_reveal", "text_interval", "text_direction", "text_alignment",
        "text_title", "text_show_title", "text_title_alignment", "text_content_anchor", "text_remember_position")}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def text_display_fields(item: dict) -> dict:
    item = normalize_text_item(item)
    rows, steps = parse_text(item["text_body"])
    direction = item["text_direction"]
    if direction == "auto":
        direction = text_direction(item["text_body"])
    return {"text_content_key": text_content_key(item), "text_rows": rows, "text_step_count": steps,
            "text_reveal": item["text_reveal"], "text_interval": item["text_interval"],
            "text_content_anchor": item["text_content_anchor"],
            "text_alignment": item["text_alignment"], "direction": direction,
            "text_title": item["text_title"], "text_show_title": item["text_show_title"],
            "text_title_alignment": item["text_title_alignment"],
            "text_visible_steps": steps if item["text_reveal"] == "all" else 0}
