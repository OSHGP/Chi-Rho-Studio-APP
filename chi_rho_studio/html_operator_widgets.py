"""Native Controller controls. Browsing never sends a package command."""

from PySide6.QtCore import Qt, Signal, QEvent
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from .operator_controls import _operator_icon
from .text_safety import plain_text_tooltip


class ControllerCheckBox(QCheckBox):
    def __init__(self, label):
        super().__init__()
        self._label = label
        self.setAccessibleName(label)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._refresh_label()

    def _refresh_label(self):
        shown = self.fontMetrics().elidedText(
            self._label, Qt.TextElideMode.ElideRight, max(20, self.width() - 32)
        )
        self.setText(shown.replace("&", "&&"))
        self.setToolTip(plain_text_tooltip(self._label) if shown != self._label else "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refresh_label()

    def event(self, event):
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and event.key() == Qt.Key.Key_Space
        ):
            event.accept()
            return True
        return super().event(event)


class ControllerCombo(QComboBox):
    def __init__(self):
        super().__init__()
        self.setProperty("crs_operator_choice", True)

    def event(self, event):
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and event.key()
            in (
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
                Qt.Key.Key_Home,
                Qt.Key.Key_End,
                Qt.Key.Key_PageUp,
                Qt.Key.Key_PageDown,
                Qt.Key.Key_Space,
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
            )
        ):
            event.accept()
            return True
        return super().event(event)


class Breadcrumb(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def setPath(self, path):
        self.path = path
        self.renderPath()

    def renderPath(self):
        shown = self.fontMetrics().elidedText(
            self.path, Qt.TextElideMode.ElideLeft, max(20, self.width())
        )
        self.setText(shown)
        self.setToolTip(plain_text_tooltip(self.path) if shown != self.path else "")
        self.setAccessibleName(self.path)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.renderPath()


class ControllerTree(QTreeWidget):
    entered = Signal(object)
    triggered = Signal(object)
    backRequested = Signal()

    def __init__(self):
        super().__init__()
        self.setHeaderHidden(True)
        self.setColumnCount(1)
        self.setUniformRowHeights(True)
        self.setIndentation(14)
        self.setExpandsOnDoubleClick(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(0)
        self.setStyleSheet("QTreeView::item { min-height: 30px; }")

    def event(self, event):
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and event.key()
            in (
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
                Qt.Key.Key_Home,
                Qt.Key.Key_End,
                Qt.Key.Key_PageUp,
                Qt.Key.Key_PageDown,
                Qt.Key.Key_Backspace,
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
            )
        ):
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        branch = item is not None and item.childCount() > 0 and not item.isDisabled()
        was_expanded = item.isExpanded() if branch else False
        super().mousePressEvent(event)
        if branch and event.button() == Qt.MouseButton.LeftButton:
            # Qt may already toggle a decoration click; apply exactly one toggle.
            item.setExpanded(not was_expanded)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if (
            item is not None
            and not item.isDisabled()
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.setCurrentItem(item)
            (self.entered if item.childCount() else self.triggered).emit(item)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.modifiers() == Qt.KeyboardModifier.NoModifier:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = self.currentItem()
                if item is not None and not item.isDisabled():
                    (self.entered if item.childCount() else self.triggered).emit(item)
                event.accept()
                return
            if event.key() == Qt.Key.Key_Backspace:
                self.backRequested.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class TreeControl(QWidget):
    def __init__(self, definition, translator, dispatch):
        super().__init__()
        self.definition = definition
        self.dispatch = dispatch
        self.translator = translator
        self.items = {}
        self.root_item = None
        self._last_definition = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = QLabel(definition["label"])
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        row = QHBoxLayout()
        self.back = QPushButton(translator.tr("controls.controller_back", "Back"))
        self.home = QPushButton(translator.tr("controls.controller_home", "Home"))
        for button in (self.back, self.home):
            button.setAutoDefault(False)
            button.setMinimumHeight(30)
        row.addWidget(self.back)
        row.addWidget(self.home)
        row.addStretch(1)
        layout.addLayout(row)
        self.breadcrumb = Breadcrumb()
        layout.addWidget(self.breadcrumb)
        self.tree = ControllerTree()
        self.tree.setAccessibleName(definition["label"])
        layout.addWidget(self.tree, 1)

        def populate(nodes, parent=None):
            for node in nodes:
                item = QTreeWidgetItem([node["label"]])
                item.setData(0, Qt.ItemDataRole.UserRole, node["id"])
                item.setToolTip(0, plain_text_tooltip(node["label"]))
                if "icon" in node:
                    item.setIcon(0, _operator_icon(node["icon"]))
                (parent.addChild if parent else self.tree.addTopLevelItem)(item)
                self.items[node["id"]] = item
                populate(node.get("children", ()), item)

        populate(definition["nodes"])
        self.tree.entered.connect(self.enter)
        self.tree.triggered.connect(
            lambda item: self.dispatch(item.data(0, Qt.ItemDataRole.UserRole))
        )
        self.tree.backRequested.connect(self.go_back)
        self.back.clicked.connect(self.go_back)
        self.home.clicked.connect(self.go_home)
        self.update_state(definition, False)

    def enter(self, item):
        if not item.childCount() or item.isDisabled():
            return
        self.root_item = item
        self.tree.setRootIndex(self.tree.indexFromItem(item))
        self.tree.setCurrentItem(item.child(0))
        self.refresh_path()

    def go_back(self):
        if self.root_item is None:
            return
        old = self.root_item
        self.root_item = old.parent()
        self.tree.setRootIndex(self.tree.indexFromItem(self.root_item))
        self.tree.setCurrentItem(old)
        self.refresh_path()

    def go_home(self):
        self.root_item = None
        self.tree.setRootIndex(self.tree.indexFromItem(None))
        self.refresh_path()

    def refresh_path(self):
        labels = [self.definition["label"]]
        chain = []
        item = self.root_item
        while item is not None:
            chain.append(item.data(0, Qt.ItemDataRole.UserRole))
            item = item.parent()
        for ident in reversed(chain):
            labels.append(self.items[ident].data(0, Qt.ItemDataRole.UserRole + 1))
        self.breadcrumb.setPath(" / ".join(labels))
        self.back.setEnabled(self.root_item is not None)
        self.home.setEnabled(self.root_item is not None)

    def capture(self):
        current = self.tree.currentItem()
        return {
            "root": (
                self.root_item.data(0, Qt.ItemDataRole.UserRole)
                if self.root_item
                else None
            ),
            "selected": current.data(0, Qt.ItemDataRole.UserRole) if current else None,
            "expanded": [
                name for name, item in self.items.items() if item.isExpanded()
            ],
            "scroll": self.tree.verticalScrollBar().value(),
        }

    def restore(self, value):
        for name in value.get("expanded", ()):
            if name in self.items:
                self.items[name].setExpanded(True)
        root = self.items.get(value.get("root"))
        if root is not None and root.childCount() and not root.isDisabled():
            self.enter(root)
        selected = self.items.get(value.get("selected"))
        if selected is not None and not selected.isDisabled():
            # Restore selection only if it belongs to the displayed branch.
            ancestor = selected.parent()
            while ancestor is not None and ancestor is not self.root_item:
                ancestor = ancestor.parent()
            if self.root_item is None or ancestor is self.root_item:
                self.tree.setCurrentItem(selected)
        self.tree.verticalScrollBar().setValue(value.get("scroll", 0))

    def update_state(self, definition, busy):
        if self._last_definition == definition:
            return
        self._last_definition = definition
        self.definition = definition
        live = definition["current"]

        def apply(nodes, enabled):
            for node in nodes:
                item = self.items[node["id"]]
                item.setData(0, Qt.ItemDataRole.UserRole + 1, node["label"])
                available = enabled and node["enabled"]
                item.setDisabled(not available)
                font = QFont(item.font(0))
                font.setBold(node["id"] == live)
                item.setFont(0, font)
                item.setText(0, ("● " if node["id"] == live else "") + node["label"])
                apply(node.get("children", ()), available)

        apply(definition["nodes"], definition["enabled"])
        if self.root_item is not None and self.root_item.isDisabled():
            self.go_home()
        self.tree.setEnabled(definition["enabled"])
        self.refresh_path()


class ControllerBody(QWidget):
    def __init__(self, menu, translator, dispatch):
        super().__init__()
        from .html_operator_controls import _OperatorActionButton

        self.active = True
        self.dispatch = dispatch
        self.widgets, self.trees, self.buttons = {}, {}, {}
        self._focus = self._fallback = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for control in menu["controls"]:
            kind, name = control["type"], control["id"]
            if kind == "button":
                widget = _OperatorActionButton(control["label"])
                widget.setAutoDefault(False)
                widget.setMinimumHeight(34)
                widget.clicked.connect(lambda _=False, n=name: self.send(n))
                self.buttons[name] = widget
            elif kind == "tree":
                widget = TreeControl(control, translator, self.send)
                self.trees[name] = widget
            elif kind == "checkbox":
                widget = ControllerCheckBox(control["label"])
                widget.setAccessibleName(control["label"])
                widget.setMinimumHeight(32)
                widget.clicked.connect(lambda value, n=name: self.send(n, value))
            else:
                widget = ControllerCombo()
                widget.setAccessibleName(control["label"])
                widget.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
                )
                widget.setMinimumContentsLength(8)
                widget.setMinimumHeight(32)
                widget.setMinimumWidth(0)
                label = QLabel(control["label"])
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                label.setBuddy(widget)
                layout.addWidget(label)
                for option in control["options"]:
                    widget.addItem(option["label"], option["id"])
                widget.activated.connect(
                    lambda index, n=name, w=widget: self.send(n, w.itemData(index))
                )
            if "icon" in control and kind == "button":
                widget.setIcon(_operator_icon(control["icon"]))
            self.widgets[name] = widget
            layout.addWidget(widget, 1 if kind == "tree" else 0)
        if not self.trees:
            layout.addStretch(1)
        self.update_state(menu, False)

    def send(self, name, *value):
        if self.active:
            self.dispatch(name, *value)

    def capture(self):
        return {name: tree.capture() for name, tree in self.trees.items()}

    def restore(self, value):
        for name, tree in self.trees.items():
            tree.restore(value.get(name, {}))

    def update_state(self, menu, busy):
        focused = QApplication.focusWidget()
        if (
            busy
            and self._focus is None
            and self.window().isActiveWindow()
            and focused in self.widgets.values()
        ):
            self._focus = focused
        for control in menu["controls"]:
            widget = self.widgets[control["id"]]
            kind = control["type"]
            if kind == "tree":
                widget.update_state(control, busy)
                continue
            blocked = widget.blockSignals(True)
            if kind == "checkbox":
                widget.setChecked(control["value"])
            elif kind == "select":
                for index, option in enumerate(control["options"]):
                    widget.model().item(index).setEnabled(option["enabled"])
                widget.setCurrentIndex(widget.findData(control["value"]))
            widget.setEnabled(control["enabled"] and not busy)
            widget.blockSignals(blocked)
        if self._focus is not None:
            if busy:
                if self._fallback is None:
                    self._fallback = QApplication.focusWidget()
            else:
                if (
                    self.window().isActiveWindow()
                    and QApplication.focusWidget() is self._fallback
                    and self._focus.isEnabled()
                ):
                    self._focus.setFocus(Qt.FocusReason.OtherFocusReason)
                self._focus = self._fallback = None


def layout_shape(menu):
    """State-only polls/revision updates must not destroy focus or selection."""

    def shape(value):
        if isinstance(value, list):
            return [shape(item) for item in value]
        if isinstance(value, dict):
            return {
                key: shape(item)
                for key, item in value.items()
                if key not in ("enabled", "value", "current", "revision")
            }
        return value

    return shape(menu)
