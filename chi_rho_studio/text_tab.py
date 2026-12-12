"""Text editor and queue integration; no separate text library."""
from PySide6.QtCore import Qt, QSize, QEvent
from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap, QPalette, QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout, QLineEdit, QHBoxLayout, QPushButton,
    QComboBox, QDoubleSpinBox, QMessageBox, QCheckBox, QGroupBox,
    QButtonGroup, QToolButton,
)

from .text_format_editor import TextFormatEditor
from .control_reminders import set_control_reminder

from .queue_thumbnails import assign_new_occurrence_id
from .text_items import MAX_TEXT_LENGTH, normalize_text_item, text_content_key


def _text_choice_pixmap(kind, key, color):
    """Draw alignment marks with the active Qt palette on every platform."""
    image = QPixmap(24, 24)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(color, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    if kind == "horizontal":
        if key == "start":
            painter.drawLine(4, 5, 20, 5)
            painter.drawLine(4, 11, 16, 11)
            painter.drawLine(8, 17, 20, 17)
        else:
            for y, width in ((5, 16), (11, 11), (17, 16)):
                x = {"left": 4, "center": (24 - width) // 2,
                     "right": 20 - width}[key]
                painter.drawLine(x, y, x + width, y)
    else:
        painter.drawRect(3, 3, 18, 18)
        if key == "default":
            painter.drawLine(7, 9, 17, 9)
            painter.drawLine(7, 15, 17, 15)
        else:
            y = {"top": 7, "center": 11, "bottom": 15}[key]
            painter.drawLine(7, y, 17, y)
            painter.drawLine(9, y + 3, 15, y + 3)
    painter.end()
    return image


class _TextIconSelector(QWidget):
    """One compact row of labeled-for-accessibility alignment choices."""

    def __init__(self, kind, options, selected, parent=None):
        super().__init__(parent)
        self._values = [value for value, _label in options]
        self._kind = kind
        self._buttons = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for index, (value, label) in enumerate(options):
            button = QToolButton(self)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIconSize(QSize(16, 16))
            button.setFixedSize(40, 24)
            button.setStyleSheet(
                "QToolButton:checked { background-color: palette(highlight); "
                "border: 1px solid palette(highlight); }")
            self._group.addButton(button, index)
            self._buttons.append(button)
            row.addWidget(button)
        row.addStretch(1)
        self._refresh_icons()
        self.setCurrentIndex(self.findData(selected))

    def _refresh_icons(self):
        # Icons are pixmaps, so recolor them after a live theme switch. A light
        # stylesheet can be applied after this widget's constructor has run.
        palette = self.palette()
        light = palette.color(QPalette.ColorRole.Window).lightness() >= 128
        normal = QColor("#263238" if light else "#e8edf2")
        disabled = QColor("#868b91" if light else "#a0a5aa")
        highlight = palette.color(QPalette.ColorRole.Highlight)
        selected = QColor("#ffffff" if highlight.lightness() < 160 else "#20242a")
        for value, button in zip(self._values, self._buttons):
            icon = QIcon()
            for mode, off, on in (
                (QIcon.Mode.Normal, normal, selected),
                (QIcon.Mode.Disabled, disabled, disabled),
            ):
                icon.addPixmap(_text_choice_pixmap(self._kind, value, off),
                               mode, QIcon.State.Off)
                icon.addPixmap(_text_choice_pixmap(self._kind, value, on),
                               mode, QIcon.State.On)
            button.setIcon(icon)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange,
                            QEvent.Type.ApplicationPaletteChange) and hasattr(self, "_buttons"):
            self._refresh_icons()

    def showEvent(self, event):
        self._refresh_icons()
        super().showEvent(event)

    def currentData(self):
        index = self._group.checkedId()
        return self._values[index] if 0 <= index < len(self._values) else None

    def findData(self, value):
        try:
            return self._values.index(value)
        except ValueError:
            return -1

    def setCurrentIndex(self, index):
        button = self._group.button(index)
        if button is not None:
            button.setChecked(True)


class TextTabMixin:
    def _text_tab(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        form = QFormLayout()
        tr = self.i18n.tr
        self.text_title_entry = QLineEdit()
        self.text_title_entry.setMaxLength(300)
        form.addRow(tr("text.title", "Title"), self.text_title_entry)
        self.text_show_title_check = QCheckBox(tr("text.show_title", "Show Title"))
        form.addRow(self.text_show_title_check)
        self.text_title_alignment_combo = _TextIconSelector(
            "horizontal",
            [(key, tr("text.align_" + key, label)) for key, label in
             (("start", "Start"), ("left", "Left"),
              ("center", "Center"), ("right", "Right"))],
            "center", panel,
        )
        self.text_title_alignment_combo.setEnabled(False)
        self.text_show_title_check.toggled.connect(self.text_title_alignment_combo.setEnabled)
        form.addRow(tr("text.title_alignment", "Title alignment"), self.text_title_alignment_combo)
        layout.addLayout(form)
        help_text = tr("text.help", "Select text and right-click for formatting. The menu\nshows keyboard shortcuts and typing hints.\nType heading/list markers at the start of a line, then\npress Space.\n\n--- then press Enter for a horizontal line.\n*Italic* **Bold** ***Bold Italic***\nLiteral character examples: \\* or \\---\n\nBlank lines are preserved.\nFonts and colors follow the Theme.\nFont size reduces automatically to fit the card.")
        header = QHBoxLayout()
        header.addWidget(self._text_help_label(help_text))
        header.addStretch(1)
        self.text_clear_button = QPushButton(tr("text.clear_contents", "Clear Contents"))
        set_control_reminder(self.text_clear_button, tr("text.clear_contents_help", 'Clear the title and text to prepare another item. Keep formatting options, reveal settings, and Output Visuals. Existing queued items are unchanged.'))
        self.text_clear_button.setEnabled(False)
        self.text_clear_button.clicked.connect(self._clear_text_contents)
        header.addWidget(self.text_clear_button)
        layout.addLayout(header)
        group = QGroupBox()
        body_layout = QVBoxLayout(group)
        position_form = QFormLayout()
        self.text_alignment_combo = _TextIconSelector(
            "horizontal",
            [(key, tr("text.align_" + key, label)) for key, label in
             (("start", "Start"), ("left", "Left"),
              ("center", "Center"), ("right", "Right"))],
            "center", group,
        )
        position_form.addRow(tr("text.body_alignment", "Text alignment"), self.text_alignment_combo)
        self.text_anchor_combo = _TextIconSelector(
            "vertical",
            [(key, tr("text.anchor_" + key, label)) for key, label in
             (("default", "Use Default"), ("top", "Top"),
              ("center", "Center"), ("bottom", "Bottom"))],
            "default", group,
        )
        position_form.addRow(tr("text.content_anchor", "Vertical placement"), self.text_anchor_combo)
        body_layout.addLayout(position_form)
        self.text_body_edit = TextFormatEditor(translate=tr)
        self.text_body_edit.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.text_body_edit.setPlaceholderText(tr("text.placeholder", "### Heading\n1. First point\n   - Supporting thought\n2. Next point"))
        self.text_body_edit.setAccessibleName(tr("text.body", "Text"))
        body_layout.addWidget(self.text_body_edit, 1)
        # Direction follows content automatically. Retain explicit overrides
        # only when editing older items that already stored one.
        self._text_direction_override = "auto"
        layout.addWidget(group, 1)
        reveal_form = QFormLayout()
        self.text_reveal_combo = QComboBox()
        for key, label in (("all", "All at once"), ("cue", "On cue"), ("automatic", "Automatic")):
            self.text_reveal_combo.addItem(tr("text.reveal_" + key, label), key)
        reveal_help = tr("text.reveal_help", "All at once: show all text.\nOn cue: Down reveals, Up hides, Top restarts. Introductory text starts visible. Each main list item and its nested points share a reveal; following text stays grouped until the next main item.\nAutomatic: reveal at the selected interval. Top restarts.\nHidden text keeps its place, so the layout stays steady. Next Item advances the queue.")
        reveal_form.addRow(self._text_help_label(reveal_help, tr("text.reveal", "Reveal Text")), self.text_reveal_combo)
        self.text_remember_position_check = QCheckBox(tr("text.remember_position", "Remember last reveal position"))
        set_control_reminder(self.text_remember_position_check, tr("text.remember_position_help", "Resume this queued item's reveal when returning to it. Unchecked starts from the beginning. Saved Service Plans always start fresh."))
        self.text_remember_position_check.setEnabled(False)
        self.text_reveal_combo.currentIndexChanged.connect(lambda: self.text_remember_position_check.setEnabled(self.text_reveal_combo.currentData() != "all"))
        reveal_form.addRow(self.text_remember_position_check)
        self.text_interval_spin = QDoubleSpinBox()
        self.text_interval_spin.setRange(0.5, 300)
        self.text_interval_spin.setDecimals(1)
        self.text_interval_spin.setValue(5)
        self.text_interval_spin.setEnabled(False)
        reveal_form.addRow(tr("text.interval", "Seconds between points"), self.text_interval_spin)
        layout.addLayout(reveal_form)
        layout.addWidget(self._front_scene_image_group("text"))
        self.text_title_entry.textChanged.connect(self._refresh_text_clear_button)
        self.text_body_edit.textChanged.connect(self._refresh_text_clear_button)
        self.text_reveal_combo.currentIndexChanged.connect(
            lambda: self.text_interval_spin.setEnabled(self.text_reveal_combo.currentData() == "automatic"))
        return panel

    def _refresh_text_clear_button(self):
        self.text_clear_button.setEnabled(bool(self.text_title_entry.text() or self.text_body_edit.toPlainText()))

    def _clear_text_contents(self):
        self.text_title_entry.clear()
        self.text_body_edit.setPlainText("")
        self._text_direction_override = "auto"
        self.text_body_edit.setFocus()
        self._refresh_text_clear_button()

    def _text_help_label(self, help_text, label=None):
        from .main_window import _scene_control_help_label
        return _scene_control_help_label(label if label is not None else self.i18n.tr("text.body", "Text"), help_text, self.i18n)

    def _selected_text_queue_item(self):
        body = self.text_body_edit.toPlainText()
        if not body.strip() or not self.text_body_edit.displayedText().strip():
            raise ValueError(self.i18n.tr("text.empty", "Enter text before adding it to the queue."))
        if len(body) > MAX_TEXT_LENGTH:
            raise ValueError(self.i18n.tr("text.too_long", "Text must contain no more than {count} characters.", count=MAX_TEXT_LENGTH))
        return normalize_text_item({
            "text_title": self.text_title_entry.text(), "text_body": body,
            "text_show_title": self.text_show_title_check.isChecked(),
            "text_title_alignment": self.text_title_alignment_combo.currentData(),
            "text_reveal": self.text_reveal_combo.currentData(),
            "text_remember_position": self.text_remember_position_check.isChecked(),
            "text_interval": self.text_interval_spin.value(),
            "text_direction": self._text_direction_override,
            "text_alignment": self.text_alignment_combo.currentData(),
            "text_content_anchor": self.text_anchor_combo.currentData(),
        })

    def _load_text_queue_item_into_editor(self, item):
        item = normalize_text_item(item)
        self.selection_tabs.setCurrentIndex(3)
        self.text_title_entry.setText(item["text_title"])
        self.text_show_title_check.setChecked(item["text_show_title"])
        self._text_direction_override = item["text_direction"]
        self.text_body_edit.setPlainText(item["text_body"])
        for widget, key in ((self.text_reveal_combo, "text_reveal"),
                            (self.text_alignment_combo, "text_alignment"),
                            (self.text_anchor_combo, "text_content_anchor"),
                            (self.text_title_alignment_combo, "text_title_alignment")):
            widget.setCurrentIndex(widget.findData(item[key]))
        self.text_remember_position_check.setChecked(item["text_remember_position"])
        self.text_interval_spin.setValue(item["text_interval"])
        self._refresh_front_scene_image_controls("text", queue_item=item)

    def add_text_next(self, *, insert_at=None):
        if getattr(self, "_service_plan_open_active", False):
            return
        try:
            item = self._selected_text_queue_item()
        except ValueError as error:
            QMessageBox.warning(self, self.i18n.tr("text.body", "Text"), str(error))
            return
        if insert_at is None:
            insert_at = self._queue_insert_index("next")
        insert_at = max(0, min(int(insert_at), len(self.queue)))
        self._apply_front_scene_image_selection(item, "text", insertion_index=insert_at)
        self._snapshot_queue_background_visual_style(item, "text")
        assign_new_occurrence_id(item)
        self._schedule_queue_thumbnail(item)
        if 0 <= self.current_queue_index < len(self.queue) and insert_at <= self.current_queue_index:
            self.current_queue_index += 1
        self.queue.insert(insert_at, item)
        self.queue_list.insertItem(insert_at, self._queue_label(item))
        self.queue_list.setCurrentRow(insert_at)
        self._refresh_queue_labels(force=True)
        self._save_session()

    def update_selected_text(self):
        try:
            item = self._selected_text_queue_item()
        except ValueError as error:
            QMessageBox.warning(self, self.i18n.tr("text.body", "Text"), str(error))
            return
        self._apply_front_scene_image_selection(item, "text", insertion_index=self.queue_list.currentRow())
        self._replace_selected_queue_item(item)

    def _remember_text_progress(self):
        snapshot = self.state.snapshot()
        if snapshot.get("content_type") != "text":
            return
        identity = snapshot.get("text_occurrence_id")
        for item in self.queue:
            if (identity and item.get("queue_occurrence_id") == identity
                    and text_content_key(item) == snapshot.get("text_content_key")):
                if item.get("text_remember_position") is True:
                    item["_runtime_text_visible_steps"] = snapshot.get("text_visible_steps", 0)
                else:
                    item.pop("_runtime_text_visible_steps", None)
                break

    def _text_navigate(self, direction=0, *, restart=False):
        if self.state.current_content_type() != "text":
            return False
        if restart:
            self.state.restart_text()
        else:
            self.state.step_text(direction)
        self._remember_text_progress()
        self._refresh_active_verse_label()
        return True

    def _refresh_text_output_status(self, snapshot):
        if snapshot.get("content_type") != "text" or snapshot.get("idle"):
            return False
        current = int(snapshot.get("text_visible_steps", 0))
        total = int(snapshot.get("text_step_count", 0))
        cue = snapshot.get("text_reveal") == "cue"
        self.active_verse_label.setText(self.i18n.tr(
            "text.progress", "Text -- {current} of {total} points -- {title}",
            current=current, total=total, title=snapshot.get("reference", "")))
        self.active_verse_label.setStyleSheet(self._active_notice_style(current == total))
        self.passage_boundary_label.setText(self.i18n.tr(
            "text.boundary", "Use NEXT ITEM or Space to continue to the next queue item."))
        self.passage_boundary_label.setVisible(True)
        self.passage_boundary_label.setStyleSheet(self._boundary_notice_style(current == total))
        self.top_button.setEnabled(snapshot.get("text_reveal") != "all" and current > 0)
        self.up_button.setEnabled(cue and current > 0)
        self.down_button.setEnabled(cue and current < total)
        self._refresh_queue_labels(current == total)
        return True
