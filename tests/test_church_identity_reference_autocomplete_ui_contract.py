from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from chi_rho_studio.main_window import (
    _ChurchIdentityLineEdit,
    _ChurchIdentityPlainTextEdit,
)


app = QApplication.instance() or QApplication([])
items = lambda: [
    ("Church name", "{CID.Name}"),
    ("Church phone", "{CID.Phone}"),
    ("Our Website → Website → URL", "{CID.Link.Website.Our-Website}"),
    ("Our Website → Website → QR", "{CID.QR.Website.Our-Website}"),
    ("Our Website → Website → Name", "{CID.LinkName.Website.Our-Website}"),
    ("Giving → Donation → URL", "{CID.Link.Donation.Giving}"),
]

for widget_type in (_ChurchIdentityLineEdit, _ChurchIdentityPlainTextEdit):
    editor = widget_type(items)
    editor.show()
    editor.setFocus()

    def content() -> str:
        return editor.text() if isinstance(editor, _ChurchIdentityLineEdit) else editor.toPlainText()

    QTest.keyClicks(editor, "{weekends only}")
    assert content() == "{weekends only}", content()

    editor.clear()
    QTest.keyClicks(editor, "{")
    app.processEvents()
    popup = editor._reference_completer.popup()
    assert popup.isVisible(), "Reference suggestions did not open"
    assert popup.width() >= 360, popup.width()
    first = editor._reference_model.index(0, 0)
    assert first.data(Qt.ItemDataRole.DisplayRole) == "Church name → {CID.Name}"
    assert first.data(Qt.ItemDataRole.EditRole) == "{CID.Name}"
    editor.clear()

    editor.setFocus()
    QTest.keyClicks(editor, "{CID.Na")
    app.processEvents()
    assert editor._reference_completer.completionCount() == 1
    assert editor._reference_completer.currentCompletion() == "{CID.Name}"
    editor.clear()
    editor.setFocus()
    QTest.keyClicks(editor, "{Website")
    app.processEvents()
    assert editor._reference_completer.completionCount() == 3
    editor._insert_church_identity_reference("{CID.QR.Website.Our-Website}")
    assert content() == "{CID.QR.Website.Our-Website}", content()
    editor.clear()
    editor.setFocus()
    QTest.keyClicks(editor, "{Website}")
    assert content() == "{Website}", content()
    editor.clear()
    editor.setFocus()
    QTest.keyClicks(editor, "{CID.QR.Website.")
    app.processEvents()
    assert editor._reference_completer.completionCount() == 1
    assert editor._reference_completer.currentCompletion() == "{CID.QR.Website.Our-Website}"
    editor.clear()
    editor.setFocus()
    QTest.keyClicks(editor, "{CID.Name}")
    assert content() == "{CID.Name}", content()

    editor.clear()
    QTest.keyClicks(editor, "Before {CID.Na")
    editor._insert_church_identity_reference("{CID.Name}")
    assert content() == "Before {CID.Name}", content()
    editor.close()

print("Church Identity reference autocomplete UI contract tests passed.")
