"""Keep repeatable Text fields separate after Type and window changes."""

import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QGroupBox,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from chi_rho_studio.main_window import _HtmlSceneRepeatableEditor


app = QApplication.instance() or QApplication([])
dialog = QDialog()
dialog_layout = QVBoxLayout(dialog)
dialog_layout.addWidget(QLabel("Preview"))
scroll = QScrollArea()
scroll.setWidgetResizable(True)
dialog_layout.addWidget(scroll)
content = QWidget()
content_layout = QVBoxLayout(content)
scroll.setWidget(content)
group = QGroupBox("Scene controls")
content_layout.addWidget(group)
form = QFormLayout(group)

controls = [
    {"id": "type", "type": "choice", "options": ["Text", "Image"]},
] + [
    {
        "id": control_id,
        "type": control_type,
        "visible_when": {"control": "type", "equals": "Text"},
    }
    for control_id, control_type in (
        ("title", "text"),
        ("text", "markdown"),
        ("align", "text"),
        ("background", "text"),
    )
] + [
    {
        "id": "image",
        "type": "text",
        "visible_when": {"control": "type", "equals": "Image"},
    },
    {"id": "override", "type": "checkbox"},
]
editor = _HtmlSceneRepeatableEditor(
    {
        "id": "slides",
        "controls": controls,
        "max_items": 5,
        "preview_focus": True,
    },
    [{"type": "Text"}, {"type": "Image"}, {"type": "Image"}],
    translator=SimpleNamespace(
        tr=lambda _key, fallback, **kwargs: fallback.format(**kwargs)
    ),
    changed_callback=lambda: None,
)
form.addRow("Slides", editor)
content_layout.addStretch()


def settle() -> None:
    for _ in range(8):
        app.processEvents()


def check_visible_fields() -> None:
    for record in editor.rows:
        card = record["widget"]
        assert card.height() >= card.minimumSizeHint().height()
        children = record["child_editors"]
        text = children["text"][1]
        following = children["align"][1]
        if not text.isVisible():
            continue
        parent = record["widget"]
        text_row = record["form"]._field_rows[text]
        assert text_row.height() >= text.height()
        text_bottom = text.mapTo(parent, QPoint(0, text.height())).y()
        following_top = following.mapTo(parent, QPoint()).y()
        assert text_bottom <= following_top, (text_bottom, following_top)

    rows = editor.drop_list.rows
    for previous, following in zip(rows, rows[1:]):
        gap = following.y() - (previous.y() + previous.height())
        assert 0 <= gap <= 12, gap


dialog.resize(500, 500)
dialog.show()
settle()
editor.rows[0]["child_editors"]["text"][1].setPlainText(
    "Keep this text"
)

for _ in range(4):
    for record in editor.rows[:2]:
        children = record["child_editors"]
        choice = children["type"][1]
        choice.setCurrentText("Image")
        settle()
        assert not children["text"][1].isVisible()
        dialog.resize(1200, 900)
        settle()
        dialog.resize(500, 500)
        settle()
        choice.setCurrentText("Text")
        settle()
        check_visible_fields()

assert editor.values()[0]["text"] == "Keep this text"
dialog.close()
print("HTML repeatable field layout contract tests passed.")
