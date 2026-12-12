"""Preview's right-click menu routes edit commands and the existing Reload."""

from __future__ import annotations

import base64
import os
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from chi_rho_studio.cef_custom_html import CefCustomHtmlSession, CefCustomHtmlSurface


app = QApplication.instance() or QApplication([])
commands = []
reloads = []
surface = CefCustomHtmlSurface(interactive=True, command_sink=commands.append)
surface.resize(320, 180)
surface.set_image(QImage(320, 180, QImage.Format.Format_ARGB32))
surface.set_target_geometry({
    "visible": True, "x": 0, "y": 0, "width": 320, "height": 180,
    "viewport_width": 320, "viewport_height": 180,
})
surface.set_reload_shortcut_provider(lambda: "Ctrl+R")
surface.reloadRequested.connect(lambda: reloads.append(True))
surface.show()
app.processEvents()


def open_menu(editable: bool, selection: bool) -> QMenu:
    QTest.mousePress(surface, Qt.MouseButton.RightButton, pos=QPoint(80, 80))
    QTest.mouseRelease(surface, Qt.MouseButton.RightButton, pos=QPoint(80, 80))
    surface.show_context_menu(editable, selection)
    menu = surface.findChildren(QMenu)[-1]
    return menu


menu = open_menu(False, True)
actions = [action for action in menu.actions() if not action.isSeparator()]
assert [action.text() for action in actions] == [
    "Select All", "Cut", "Copy", "Paste", "Reload\tCtrl+R",
]
assert [action.isEnabled() for action in actions] == [
    True, False, True, False, True,
]
actions[2].trigger()
assert commands[-1] == "copy-selected"
menu.close()
app.processEvents()

menu = open_menu(True, True)
actions = [action for action in menu.actions() if not action.isSeparator()]
assert all(action.isEnabled() for action in actions)
actions[0].trigger()
assert commands[-1] == "edit select-all"
menu.close()
app.processEvents()

for index, expected in ((1, "edit cut"), (3, "edit paste")):
    menu = open_menu(True, True)
    actions = [action for action in menu.actions() if not action.isSeparator()]
    actions[index].trigger()
    assert commands[-1] == expected
    menu.close()
    app.processEvents()

menu = open_menu(False, False)
actions = [action for action in menu.actions() if not action.isSeparator()]
actions[4].trigger()
assert reloads == [True]
menu.close()
surface.close()

with TemporaryDirectory() as temporary:
    session = CefCustomHtmlSession(
        application_root=Path(temporary),
        workspace_root=Path(temporary),
    )
    contexts = []
    session.contextMenuRequested.connect(
        lambda editable, selected: contexts.append((editable, selected))
    )
    assert session._handle_private_stdout_line(
        "[CEF OSR] CONTEXT_MENU editable=0 selection=1"
    )
    assert contexts == [(False, True)]
    selected = "A line of prayer\nДругой текст"
    payload = base64.b64encode(selected.encode("utf-8")).decode("ascii")
    assert session._handle_private_stdout_line(
        "[CEF OSR] CLIPBOARD_TEXT text64=" + payload
    )
    assert QApplication.clipboard().text() == selected
    session.shutdown()

print("CEF Preview context menu contract tests passed.")
