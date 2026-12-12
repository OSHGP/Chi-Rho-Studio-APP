"""Named-bake selectors; authoring stays in Details and playback stays explicit."""

from __future__ import annotations
import copy
from PySide6.QtCore import Qt, QTimer, QRect, QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyleOptionComboBox,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)
from .media_bake_indicator import (
    BAKE_WARNING_ROLE,
    BAKE_UNBAKED_ROLE,
    _MediaBakeIconDelegate,
    rebake_oven_icon,
)
from .named_bakes import bake_name, named_entries
from .settings_bake_status import SettingsBakeStatusWorker
from .text_safety import plain_text_tooltip
from .html_scene_values import resolve_html_scene_control_values
from .html_view_state import view_definition


class NamedBakeCombo(QComboBox):
    """Reuse the oven at the text's trailing edge, including popup rows."""

    def __init__(self, parent=None, *, editable=False):
        super().__init__(parent)
        self.setEditable(editable)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMinimumWidth(0)
        self.setSizePolicy(
            self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy()
        )
        self.oven = rebake_oven_icon()
        self.unbaked_oven = rebake_oven_icon(color="#d9534f")
        self.setItemDelegate(_MediaBakeIconDelegate(self, self.oven))
        self.currentIndexChanged.connect(self._sync_warning)
        if editable:
            self.warning_action = self.lineEdit().addAction(
                self.oven, QLineEdit.ActionPosition.TrailingPosition
            )
            self.warning_action.setVisible(False)

    def setWarning(self, index, warning, tooltip="", *, unbaked=False):
        self.setItemData(index, bool(warning), BAKE_WARNING_ROLE)
        self.setItemData(index, bool(unbaked), BAKE_UNBAKED_ROLE)
        self.setItemData(index, tooltip, Qt.ItemDataRole.ToolTipRole)
        self._sync_warning()

    def _sync_warning(self, *_args):
        if self.isEditable() and hasattr(self, "warning_action"):
            self.warning_action.setIcon(
                self.unbaked_oven if self.currentData(BAKE_UNBAKED_ROLE) else self.oven
            )
            self.warning_action.setVisible(bool(self.currentData(BAKE_WARNING_ROLE)))
            self.warning_action.setToolTip(
                str(self.currentData(Qt.ItemDataRole.ToolTipRole) or "")
            )
        self.update()

    def paintEvent(self, event):
        if self.isEditable() or not self.currentData(BAKE_WARNING_ROLE):
            return super().paintEvent(event)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        field = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox,
            option,
            QStyle.SubControl.SC_ComboBoxEditField,
            self,
        )
        option.currentText = self.fontMetrics().elidedText(
            option.currentText, Qt.TextElideMode.ElideRight, max(0, field.width() - 24)
        )
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)
        x = (
            field.left() + 3
            if self.layoutDirection() == Qt.LayoutDirection.RightToLeft
            else field.right() - 17
        )
        (self.unbaked_oven if self.currentData(BAKE_UNBAKED_ROLE) else self.oven).paint(
            painter, x, field.center().y() - 7, 14, 14
        )


class NamedBakeDetailsMixin:
    def _setup_named_bakes(
        self, library, save_callback, changed_callback, request_provider
    ):
        self._named_library = library
        self._named_save_callback = save_callback
        self._named_changed_callback = changed_callback
        self._named_request_provider = request_provider
        self._named_pending_name = None
        self._named_saved_on_finish = False
        self.named_bake_widget = QWidget(self)
        form = QFormLayout(self.named_bake_widget)
        form.setContentsMargins(0, 0, 0, 0)
        self.named_bake_combo = NamedBakeCombo(self, editable=True)
        self.named_bake_combo.setAccessibleName(
            self.translator.tr("media.baked_name", "Presets")
        )
        form.addRow(
            self.translator.tr("media.baked_name", "Presets"), self.named_bake_combo
        )
        self.remember_view_default = QCheckBox(
            self.translator.tr("media.remember_last_view", "Remember Last View")
        )
        form.addRow("", self.remember_view_default)
        self.named_bake_remove = QPushButton(
            self.translator.tr("common.remove", "Remove")
        )
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.named_bake_remove)
        form.addRow("", row)
        self.details_scroll_layout.addWidget(self.named_bake_widget)
        self.named_bake_combo.activated.connect(self._named_activate)
        self.named_bake_combo.lineEdit().textEdited.connect(self._named_name_edited)
        self.named_bake_remove.clicked.connect(self._named_remove)
        self._named_worker = SettingsBakeStatusWorker()
        self._named_poll = QTimer(self)
        self._named_poll.setInterval(40)
        self._named_poll.timeout.connect(self._named_apply_status)
        self.finished.connect(
            lambda *_: (self._named_poll.stop(), self._named_worker.close())
        )
        self.destroyed.connect(lambda *_args, worker=self._named_worker: worker.close())

    def _named_prepare(self, media):
        if media.get("_named_package_defaults") is True:
            return media
        if (
            self._named_library is not None
            and not self.read_only
            and isinstance(media.get("crs_scene_manifest"), dict)
        ):
            source = self._named_library.ensure_named_bakes(
                media["id"],
                default_name=self.translator.tr(
                    "media.named_default", "View {number}", number=1
                ),
            )
            if source != media and self._named_changed_callback:
                self._named_changed_callback(source["id"])
            return source
        return media

    def _named_load(self):
        supported = (
            self._named_library is not None
            and not self.read_only
            and isinstance(self.media.get("crs_named_bakes"), list)
        )
        self.named_bake_widget.setVisible(supported)
        self._named_pending_name = None
        self.named_bake_combo.blockSignals(True)
        self.named_bake_combo.clear()
        self.named_bake_combo.addItem("", "")
        self.named_bake_combo.setItemData(
            0,
            self.translator.tr(
                "media.package_defaults", "New preset (package defaults)"
            ),
            Qt.ItemDataRole.ToolTipRole,
        )
        self.named_bake_combo.setItemData(
            0,
            self.translator.tr(
                "media.package_defaults", "New preset (package defaults)"
            ),
            Qt.ItemDataRole.AccessibleTextRole,
        )
        entries = named_entries(self.media)
        for e in entries:
            self.named_bake_combo.addItem(e["name"], e["id"])
        self._named_default_mode = bool(
            self.media.get("_named_package_defaults") or not entries
        )
        selected = (
            0
            if self._named_default_mode
            else self.named_bake_combo.findData(self.media.get("crs_named_selected_id"))
        )
        self.named_bake_combo.setCurrentIndex(selected)
        if self._named_default_mode:
            self._named_pending_name = ""
            self.named_bake_combo.setEditText("")
        self.named_bake_combo.blockSignals(False)
        self.remember_view_default.setVisible(
            supported and bool(view_definition(self.media))
        )
        current = next((e for e in entries if e["id"] == self._named_edit_id()), {})
        self.remember_view_default.setChecked(current.get("remember_last_view") is True)
        self.named_bake_remove.setEnabled(supported and selected > 0)
        self._named_worker.invalidate()
        self._named_poll.stop()
        if supported and self._named_request_provider:
            request = self._named_request_provider(self.media)
            self._named_generation = self._named_worker.submit(request.variants)
            if request.variants:
                self._named_poll.start()

    def _named_name_edited(self, text):
        self._named_pending_name = text
        # Typing is draft-only. Focus loss/Close must never auto-save it.
        self._clear_validation()
        if hasattr(self, "bake_scene_button"):
            self._refresh_scene_bake_state(refresh_status=False)
        self.named_bake_remove.setEnabled(False)

    def _named_edit_id(self):
        return (
            ""
            if self._named_default_mode
            else self.media.get("crs_named_selected_id", "")
        )

    def _named_values(self):
        if self.named_bake_widget.isHidden() or self._named_unnamed_defaults():
            return {}
        return {
            **(
                {"remember_last_view_default": self.remember_view_default.isChecked()}
                if view_definition(self.media)
                else {}
            ),
            "named_bake_id": self._named_edit_id(),
            "named_bake_name": (
                self._named_pending_name
                if self._named_pending_name is not None
                else self.named_bake_combo.currentText()
            ),
        }

    def _named_unnamed_defaults(self):
        return (
            not self.named_bake_widget.isHidden()
            and getattr(self, "_named_default_mode", False)
            and not str(self._named_pending_name or "").strip()
        )

    def _named_default_media(self):
        media = self._named_library.get(self.media["id"])
        media["_named_package_defaults"] = True
        media["crs_named_selected_id"] = ""
        media["crs_scene_baked_media_id"] = ""
        media["crs_scene_values"] = resolve_html_scene_control_values(
            media.get("crs_scene_manifest"), {}
        )
        return media

    def _named_validate(self):
        if self.named_bake_widget.isHidden():
            return True
        try:
            name = bake_name(self._named_values().get("named_bake_name", ""))
        except ValueError:
            message = self.translator.tr(
                "media.bake_name_required",
                "Enter a preset name of 1–120 characters without control characters.",
            )
        else:
            source = self._named_library.get(self.media["id"]) or self.media
            entries = named_entries(source)
            identity = self._named_edit_id()
            if any(
                e["name"].casefold() == name.casefold() and e["id"] != identity
                for e in entries
            ):
                message = self.translator.tr(
                    "media.preset_name_exists",
                    "A preset with this name already exists.",
                )
            elif identity and not any(e["id"] == identity for e in entries):
                message = self.translator.tr(
                    "media.named_bake_unavailable", "Unavailable preset"
                )
            else:
                return True
        self.validation_label.setText(message)
        self.validation_label.show()
        self.named_bake_combo.setFocus()
        return False

    def _named_reload(self, media):
        self.load_media(
            media,
            kind_name=self.type_value.text(),
            managed_path=self.managed_value.text(),
            absolute_path=self.managed_value.toolTip(),
            file_status=self.status_value.text(),
            package_root=str(self._named_library.html_package_root(media) or ""),
            can_previous=self.previous_button.isEnabled(),
            can_next=self.next_button.isEnabled(),
        )

    def _named_activate(self, index):
        if self.read_only or self._named_library is None:
            return
        entry_id = self.named_bake_combo.itemData(index)
        # activated already changed the visible text; save the outgoing name.
        outgoing = next(
            (
                e
                for e in named_entries(self.media)
                if e["id"] == self.media.get("crs_named_selected_id")
            ),
            None,
        )
        values = self.values()
        outgoing_name = (
            self._named_pending_name
            if self._named_pending_name is not None
            else (outgoing["name"] if outgoing else "View 1")
        )
        unnamed_defaults = self._named_unnamed_defaults()
        if not unnamed_defaults:
            values["named_bake_name"] = outgoing_name
        pending = self._named_pending_name
        self._named_pending_name = outgoing_name
        try:
            valid = self._validate(allow_default=True)
        finally:
            self._named_pending_name = pending
        if not valid or not self._named_save_callback(values):
            self.named_bake_combo.blockSignals(True)
            self.named_bake_combo.setCurrentIndex(
                self.named_bake_combo.findData(self.media.get("crs_named_selected_id"))
            )
            self.named_bake_combo.blockSignals(False)
            if self._named_pending_name is not None:
                self.named_bake_combo.setEditText(self._named_pending_name)
            return
        try:
            media = (
                self._named_default_media()
                if entry_id == ""
                else self._named_library.select_named_bake(self.media["id"], entry_id)
            )
        except (ValueError, OSError, RuntimeError) as error:
            self.named_bake_combo.setCurrentIndex(
                self.named_bake_combo.findData(self.media.get("crs_named_selected_id"))
            )
            QMessageBox.warning(
                self, self.translator.tr("dialogs.media", "Media"), str(error)
            )
            return
        if self._named_changed_callback:
            self._named_changed_callback(media["id"])
        self._named_reload(media)

    def _named_remove(self):
        if self.read_only or self._named_pending_name is not None:
            return
        entry_id = self.media.get("crs_named_selected_id")
        entry = next(
            (e for e in named_entries(self.media) if e["id"] == entry_id), None
        )
        if not entry:
            return
        question = self.translator.tr(
            "media.remove_baked_question",
            "Remove preset “{name}”?",
            name=entry["name"],
        )
        if (
            QMessageBox.question(
                self,
                self.translator.tr("common.remove", "Remove"),
                plain_text_tooltip(question),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            retain = (
                self._named_retain_provider(self.media["id"])
                if self._named_retain_provider
                else None
            )
            media = self._named_library.remove_named_bake(
                self.media["id"], entry_id, retain_revision_ids=retain
            )
        except (ValueError, OSError, RuntimeError) as error:
            QMessageBox.warning(
                self, self.translator.tr("dialogs.media", "Media"), str(error)
            )
            return
        if self._named_changed_callback:
            self._named_changed_callback(media["id"])
        self._named_reload(media)

    def _named_apply_status(self):
        result = self._named_worker.take_result()
        if result is None:
            return
        generation, statuses = result
        if generation != self._named_generation:
            return
        self._named_poll.stop()
        statuses = dict(statuses)
        for i in range(self.named_bake_combo.count()):
            if self.named_bake_combo.itemData(i) == "":
                self.named_bake_combo.setWarning(
                    i,
                    False,
                    self.translator.tr(
                        "media.package_defaults", "New preset (package defaults)"
                    ),
                )
                continue
            status = statuses.get(self.named_bake_combo.itemData(i))
            self.named_bake_combo.setWarning(
                i,
                status in {"stale", "unbaked", "error"},
                self.translator.tr("media.bake_needs_rebake", "Needs Re-Bake"),
            )
        self._refresh_scene_bake_state(refresh_status=False)

    def _named_edit_warning(self, status):
        if self._named_edit_id():
            self.named_bake_combo.setWarning(
                self.named_bake_combo.findData(self._named_edit_id()),
                status in {"stale", "unbaked", "error"},
                self.translator.tr("media.bake_needs_rebake", "Needs Re-Bake"),
            )
            self.named_bake_combo.warning_action.setVisible(
                status in {"stale", "unbaked", "error"}
            )


class NamedBakeFrontPanel(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.choices = {}
        self.key = None
        self.source = None
        self.library = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.combo = NamedBakeCombo(self)
        self.combo.setAccessibleName(owner.i18n.tr("media.baked_name", "Presets"))
        layout.addWidget(self.heading)
        layout.addWidget(self.combo)
        self.combo.activated.connect(self._activated)
        self.hide()

    def resolve(self, record, library, scope):
        if not isinstance(record.get("crs_named_bakes"), list):
            self.key = None
            self.source = None
            self.hide()
            return record
        key = (scope, record["id"])
        self.source = record
        self.library = library
        if self.key != key or named_entries(record) != getattr(self, "entries", None):
            self.key = key
            self.entries = named_entries(record)
            self.combo.blockSignals(True)
            self.combo.clear()
            for e in self.entries:
                self.combo.addItem(e["name"], e["id"])
            selected = self.choices.get(key, record.get("crs_named_selected_id"))
            index = self.combo.findData(selected)
            self.combo.setCurrentIndex(
                index if index >= 0 else (0 if self.combo.count() else -1)
            )
            self.combo.blockSignals(False)
        self.heading.setText(record["title"])
        self.show()
        self.apply_statuses(getattr(self.owner, "_named_bake_statuses", {}))
        # Queue editing resolves the exact prepared revision, including one
        # whose reusable name has since been removed or re-baked.
        row = getattr(self.owner, "_media_queue_editor_row", -1)
        queue = getattr(self.owner, "queue", [])
        if 0 <= row < len(queue):
            occurrence = queue[row]
            bound_id = getattr(self.owner, "_media_queue_editor_media_id", "")
            bound_scope = "guest" if occurrence.get("_guest_media") else "host"
            bound_owner = library.named_owner(bound_id)
            if (
                bound_scope == scope
                and occurrence.get("media_id") == bound_id
                and bound_owner
                and bound_owner["id"] == record["id"]
            ):
                baked = library.get(bound_id)
                if baked:
                    selected = next(
                        (
                            e["id"]
                            for e in self.entries
                            if e.get("baked_media_id") == bound_id
                            or e["id"] == baked.get("crs_named_bake_id")
                        ),
                        None,
                    )
                    index = self.combo.findData(selected)
                    if index < 0:
                        transient = "queued:" + bound_id
                        index = self.combo.findData(transient)
                        if index < 0:
                            self.combo.addItem(
                                str(
                                    baked.get("crs_named_name")
                                    or occurrence.get("reference")
                                    or "View 1"
                                ),
                                transient,
                            )
                            index = self.combo.count() - 1
                            self.combo.model().item(index).setEnabled(False)
                    self.combo.blockSignals(True)
                    self.combo.setCurrentIndex(index)
                    self.combo.blockSignals(False)
                    baked["title"] = str(occurrence.get("reference") or baked["title"])
                    return baked
        entry = next(
            (e for e in named_entries(record) if e["id"] == self.combo.currentData()),
            None,
        )
        baked = library.get(entry.get("baked_media_id", "")) if entry else None
        if baked:
            baked["title"] = record["title"] + "-" + entry["name"]
            return baked
        return record

    def _activated(self, index):
        if self.key:
            self.choices[self.key] = self.combo.itemData(index)
        self.owner._media_selected(None)

    def apply_statuses(self, statuses):
        if not self.source:
            return
        for i in range(self.combo.count()):
            key = self.source["id"] + "::" + self.combo.itemData(i)
            status = statuses.get(key)
            entry = next(
                (e for e in self.entries if e["id"] == self.combo.itemData(i)), None
            )
            unbaked = bool(entry) and not self.library.get(
                str(entry.get("baked_media_id", ""))
            )
            tooltip = (
                self.owner.i18n.tr(
                    "media.no_baked_scene",
                    "No baked scenes available. Bake a preset before using it.",
                ) if unbaked else self.owner.i18n.tr(
                    "media.bake_needs_rebake", "Needs Re-Bake"
                )
            )
            self.combo.setWarning(
                i, status in {"stale", "unbaked", "error"} or unbaked,
                tooltip, unbaked=unbaked,
            )
