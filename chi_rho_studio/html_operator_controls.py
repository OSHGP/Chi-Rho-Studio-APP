"""Package-defined actions for the live scene; CRS owns keyboard shortcuts."""
from __future__ import annotations
import json
import re
import time
from collections import OrderedDict
from .html_operator_contract import normalize_controller, action_allowed, MISSING
from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget
from .text_safety import plain_text_tooltip
from .settings_dialog_size import settings_dialog_dimensions
_ID = re.compile('^[A-Za-z0-9_.:-]{1,128}$')
MAX_BYTES = 16384

def normalize_operator_menu(value):
    if isinstance(value, dict) and type(value.get("version")) is int and value["version"] == 2:
        return normalize_controller(value)
    if not isinstance(value, dict) or set(value) - {'version', 'title', 'revision', 'items', 'current'}:
        raise ValueError('Invalid operator controls')

    def label(text):
        return isinstance(text, str) and bool(text.strip()) and (len(text) <= 160) and (not any((ord(c) < 32 for c in text)))
    if value.get('version') != 1 or type(value.get('version')) is not int or (not label(value.get('title'))):
        raise ValueError('Invalid operator controls version/title')
    revision = value.get('revision')
    if not isinstance(revision, str) or not _ID.fullmatch(revision):
        raise ValueError('Invalid operator controls revision')
    items = value.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 128:
        raise ValueError('Invalid operator controls items')
    normalized = []
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) - {'id', 'label', 'enabled'}:
            raise ValueError('Invalid operator action')
        action = item.get('id')
        if not isinstance(action, str) or not _ID.fullmatch(action) or action in seen or (not label(item.get('label'))) or (type(item.get('enabled', True)) is not bool):
            raise ValueError('Invalid operator action')
        seen.add(action)
        normalized.append({'id': action, 'label': item['label'], 'enabled': item.get('enabled', True)})
    current = value.get('current')
    if current is not None and (not isinstance(current, str) or current not in seen):
        raise ValueError('Invalid current operator action')
    result = {'version': 1, 'title': value['title'], 'revision': revision, 'items': normalized, 'current': current}
    if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_BYTES:
        raise ValueError('Operator controls too large')
    return result

class HtmlOperatorController(QObject):
    changed = Signal()

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.menu = None
        self.busy = False
        self.status = 'unavailable'
        self.identity = None
        self.document = None
        self._pending = None
        self._serial = 0
        self._next_poll = 0.0
        self._closed = False
        manager.session.operatorStateReady.connect(self._receive)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def _context(self):
        manager = self.manager
        session = manager.session
        state = manager.state.snapshot()
        source = manager._html_source(state)
        if self._closed or not source or (not manager._custom_visible) or (source != manager._live_source) or (state.get('content_revision') != manager._live_content_revision) or (getattr(session, '_operator_bridge_version', 0) not in (1, 2)) or (not session._current_url):
            return None
        # HTML -> HTML keeps the outgoing raster visible, while _current_url
        # already names the incoming page. Wait for that page's first usable
        # frame: an early request can be silently dropped by the native URL or
        # document guard and otherwise stalls discovery until its timeout.
        if (
            session._suppress_frames
            or session._reveal_after_load
            or not session._first_frame_seen
            or bool(getattr(getattr(manager, 'view_memory', None), 'hold_frames', False))
        ):
            return None
        return (source, state['content_revision'], session._generation, session._current_url)

    def _sync_context(self):
        context = self._context()
        if context != self.identity:
            self.identity = context
            self.menu = None
            self.document = None
            self.busy = False
            self.status = 'unavailable'
            self._pending = None
            self._next_poll = 0.0
            self.changed.emit()
        return context

    def tick(self):
        if self._closed:
            return
        context = self._sync_context()
        now = time.monotonic()
        if self._pending and now > self._pending['deadline']:
            action = self._pending['action']
            self._pending = None
            self.busy = False
            self.menu = None
            self.document = None
            self.status = 'failed' if action else 'unavailable'
            self.changed.emit()
            self._next_poll = now + 1.0
        if context and self._pending is None and (now >= self._next_poll):
            self._send(False)

    def _send(self, action, action_id=None, value=MISSING):
        self._serial = self._serial % 1000000000 + 1
        packet = {'request': self._serial, 'source': bytes(QUrl(self.identity[3]).toEncoded()).decode('ascii')}
        if action:
            packet.update(document=self.document, action=action_id, menu_revision=self.menu['revision'])
            if value is not MISSING:
                packet['value'] = value
        self._pending = {'request': self._serial, 'identity': self.identity, 'deadline': time.monotonic() + 5, 'action': action}
        if action:
            self.busy = True
            self.status = 'pending'
            self.changed.emit()
        command = 'operator-action ' if action else 'operator-state '
        self.manager.session.send_command(command + json.dumps(packet, ensure_ascii=True, separators=(',', ':')))

    def activate(self, action_id, revision, identity, value=MISSING):
        context = self._sync_context()
        if not context or identity != (context, self.document) or self.busy or (not self.menu) or (revision != self.menu['revision']) or (not action_allowed(self.menu, action_id, value)):
            return False
        self._send(True, action_id, value)
        return True

    def _receive(self, report):
        context = self._sync_context()
        pending = self._pending
        if not pending or not context or pending['identity'] != context or (type(report.get('request')) is not int) or (report['request'] != pending['request']) or (time.monotonic() > pending['deadline']):
            return
        self._pending = None
        self.busy = False
        document = report.get('document')
        value = report.get('value')
        try:
            if type(document) is not int or document <= 0 or (not isinstance(value, dict)) or (value.get('ok') is not True):
                raise ValueError('No operator controls')
            menu = normalize_operator_menu(value.get('state'))
            if menu['version'] == 2 and getattr(self.manager.session, '_operator_bridge_version', 0) < 2:
                raise ValueError('Controller v2 requires the updated helper')
            if pending['action'] and document != self.document:
                raise ValueError('Document changed')
        except (ValueError, TypeError, OverflowError):
            self.menu = None
            self.document = None
            self.status = 'failed' if pending['action'] else 'unavailable'
        else:
            self.menu = menu
            self.document = document
            self.status = 'ready'
        self._next_poll = time.monotonic() + (0.5 if self.menu else 2.0)
        self.changed.emit()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self.timer.stop()
        self._sync_context()
        try:
            self.manager.session.operatorStateReady.disconnect(self._receive)
        except (RuntimeError, TypeError):
            pass

class _OperatorActionButton(QPushButton):

    def __init__(self, label):
        super().__init__(label.replace('&', '&&'))
        self._label = label
        self.setAccessibleName(label)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        shown = self.fontMetrics().elidedText(self._label, Qt.TextElideMode.ElideRight, max(20, self.width() - 28))
        self.setText(shown.replace('&', '&&'))
        self.setToolTip(plain_text_tooltip(self._label) if shown != self._label else '')

class HtmlOperatorWindow(QDialog):

    def __init__(self, controller, translator, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.translator = translator
        self._layout_key = None
        self.buttons = {}
        self._rich_body = None
        self._rich_scope = None
        self._navigation = OrderedDict()
        self._busy_focus = None
        self._busy_focus_fallback = None
        self.setWindowTitle(translator.tr('controls.package_window', 'Package Controls'))
        self.setModal(False)
        height = settings_dialog_dimensions(self)[1]
        self.setMinimumWidth(210)
        self.setMinimumHeight(height)
        self.resize(370, height)
        layout = QVBoxLayout(self)
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.body = QWidget()
        self.actions = QVBoxLayout(self.body)
        self.actions.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.body)
        layout.addWidget(self.scroll, 1)
        self.feedback = QLabel()
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(translator.tr('common.close', 'Close'))
        layout.addWidget(buttons)
        self._subscribed = False
        self.refresh()

    def showEvent(self, event):
        if self._rich_body is not None:
            self._rich_body.active = True
        if not self._subscribed:
            self.controller.changed.connect(self.refresh)
            self._subscribed = True
        self.refresh()
        super().showEvent(event)

    def hideEvent(self, event):
        if self._rich_body is not None:
            self._rich_body.active = False
            self._rich_body._focus = self._rich_body._fallback = None
        self._busy_focus = None
        self._busy_focus_fallback = None
        if self._subscribed:
            try:
                self.controller.changed.disconnect(self.refresh)
            except (RuntimeError, TypeError):
                pass
            self._subscribed = False
        super().hideEvent(event)

    def refresh(self):
        c = self.controller
        if c.menu and c.menu.get("version", 1) == 2:
            self._refresh_rich()
            return
        if self._rich_body is not None:
            self._retire_rich()
            # Force cleanup even when the incoming menu/key is also None.
            self._layout_key = object()
        if c.busy and self._busy_focus is None and self.isActiveWindow():
            focused = QApplication.focusWidget()
            if focused in self.buttons.values():
                self._busy_focus = focused
        menu = c.menu
        identity = (c.identity, c.document)
        key = json.dumps([identity, menu['revision'], menu['title'], menu['items']], ensure_ascii=True) if menu else None
        if key != self._layout_key:
            while self.actions.count():
                item = self.actions.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self.buttons = {}
            self._layout_key = key
            if menu:
                for item in menu['items']:
                    button = _OperatorActionButton(item['label'])
                    button.setCheckable(True)
                    button.setAutoDefault(False)
                    button.setMinimumHeight(34)
                    button.clicked.connect(lambda _checked=False, a=item['id'], r=menu['revision'], i=identity: self._activate(a, r, i))
                    self.actions.addWidget(button)
                    self.buttons[item['id']] = button
        self.heading.setText(menu['title'] if menu else self.translator.tr('controls.package_window', 'Package Controls'))
        if menu:
            for item in menu['items']:
                button = self.buttons[item['id']]
                button.setEnabled(item['enabled'] and (not c.busy))
                button.setChecked(item['id'] == menu['current'])
        if self._busy_focus is not None:
            if c.busy:
                if self._busy_focus_fallback is None:
                    self._busy_focus_fallback = QApplication.focusWidget()
            else:
                # Disabling a focused button makes Qt move focus. Restore it
                # only for an unchanged available button, while this window
                # still owns the fallback focus. Respect deliberate focus moves.
                focused = self._busy_focus
                if (
                    self.isActiveWindow()
                    and QApplication.focusWidget() is self._busy_focus_fallback
                    and focused in self.buttons.values()
                    and focused.isEnabled()
                ):
                    focused.setFocus(Qt.FocusReason.OtherFocusReason)
                self._busy_focus = None
                self._busy_focus_fallback = None
        key, text = {'unavailable': ('controls.package_unavailable', 'No operator controls for the active content.'), 'pending': ('controls.package_pending', 'Sending command...'), 'failed': ('controls.package_failed', 'The scene did not confirm the command. Try again.'), 'ready': ('controls.package_ready', 'Ready')}[c.status]
        self.feedback.setText(self.translator.tr(key, text))

    def _activate(self, action, revision, identity):
        self.controller.activate(action, revision, identity)
        self.refresh()

    def _retire_rich(self):
        body = self._rich_body
        if body is None:
            return
        body.active = False
        body._focus = body._fallback = None
        self._navigation[self._rich_scope] = body.capture()
        self._navigation.move_to_end(self._rich_scope)
        while len(self._navigation) > 256:
            self._navigation.popitem(last=False)
        body.hide()
        self._rich_body = None

    def _refresh_rich(self):
        from .html_operator_widgets import ControllerBody, layout_shape
        c = self.controller
        menu = c.menu
        identity = (c.identity, c.document)
        key = json.dumps([identity, layout_shape(menu)], ensure_ascii=True)
        snapshot = c.manager.state.snapshot()
        view_key = snapshot.get('html_view_key')
        scope = (('remember', view_key) if snapshot.get('html_remember_last_view') is True
                 and isinstance(view_key, str) and len(view_key) == 64
                 else ('take', identity))
        if key != self._layout_key:
            self._retire_rich()
            while self.actions.count():
                item = self.actions.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self._busy_focus = self._busy_focus_fallback = None
            body = ControllerBody(menu, self.translator,
                lambda action, *value: self._activate_rich(body, action, *value))
            self._rich_body = body
            self._rich_scope = scope
            self.buttons = body.buttons
            self.actions.addWidget(body)
            self._layout_key = key
            body.restore(self._navigation.get(scope, {}))
        self._rich_identity = identity
        self._rich_revision = menu['revision']
        self._rich_body.update_state(menu, c.busy)
        self.heading.setText(menu['title'])
        key, text = {'unavailable': ('controls.package_unavailable', 'No operator controls for the active content.'),
                     'pending': ('controls.package_pending', 'Sending command...'),
                     'failed': ('controls.package_failed', 'The scene did not confirm the command. Try again.'),
                     'ready': ('controls.package_ready', 'Ready')}[c.status]
        self.feedback.setText(self.translator.tr(key, text))

    def _activate_rich(self, body, action, *value):
        if body is self._rich_body and body.active:
            self.controller.activate(action, self._rich_revision, self._rich_identity, *value)
            self.refresh()
