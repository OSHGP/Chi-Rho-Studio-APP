from __future__ import annotations

import json
from pathlib import Path

from chi_rho_studio.html_scene_church_identity import (
    church_link_reference_key,
)


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


# Public saved-link identity is Type + token-normalized Name.
assert (
    church_link_reference_key(
        "website",
        "Offering",
    )
    == church_link_reference_key(
        "website",
        "offering",
    )
)

assert (
    church_link_reference_key(
        "website",
        "Online Giving",
    )
    == church_link_reference_key(
        "website",
        "Online-Giving",
    )
)

assert (
    church_link_reference_key(
        "website",
        "Offering",
    )
    != church_link_reference_key(
        "donation",
        "Offering",
    )
)


# main_window uses the same canonical helper rather than inventing a second
# normalization rule.
assert (
    "church_link_reference_key,"
    in source
)

helper = source.split(
    "    def _church_link_reference_conflicts(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "church_link_reference_key(" in helper
assert "exclude_id" in helper
assert "item.get(\"type\", \"other\")" in helper
assert "item.get(\"name\", \"\")" in helper


def method_body(name: str) -> str:
    marker = f"    def {name}("
    start = source.find(marker)
    assert start >= 0, name

    end = source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(source)

    return source[start:end]


add = method_body(
    "_save_church_link_editor"
)
edit = method_body(
    "_save_church_link_edit"
)


# Add rejects an occupied public Type.Name identity and keeps the Add
# editor open with inline validation instead of opening a QMessageBox.
assert (
    "self._church_link_reference_conflicts("
    in add
)
assert "link_type," in add
assert "name," in add
assert "exclude_id=" not in add
assert (
    "self._show_duplicate_church_link_validation("
    in add
)
assert (
    "label=self.church_link_validation_label"
    in add
)
assert (
    "name_entry=self.church_link_name_entry"
    in add
)
assert (
    "type_combo=self.church_link_type_combo"
    in add
)


# Edit applies the same rule but ignores the card being edited. A duplicate
# returns before the existing saved-link record is mutated or the card is
# rebuilt.
assert (
    "self._church_link_reference_conflicts("
    in edit
)
assert "exclude_id=link_id" in edit
assert (
    "self._show_duplicate_church_link_validation("
    in edit
)
assert (
    "label=self.church_link_edit_validation_label"
    in edit
)
assert (
    "name_entry=self.church_link_edit_name_entry"
    in edit
)
assert (
    "type_combo=self.church_link_edit_type_combo"
    in edit
)

duplicate_call = edit.index(
    "self._show_duplicate_church_link_validation("
)
name_mutation = edit.index(
    'existing["name"] = name'
)
assert duplicate_call < name_mutation


# Duplicate validation is inline. Both Add and Edit provide a red validation
# label, visually mark Name + Type, and clear that presentation as soon as
# either public-identity field changes.
assert (
    'self.church_link_validation_label = QLabel("")'
    in source
)
assert (
    'self.church_link_edit_validation_label = QLabel("")'
    in source
)

assert (
    "self.church_link_name_entry.textChanged.connect(\n"
    "            self._clear_church_link_add_duplicate_validation"
    in source
)
assert (
    "self.church_link_type_combo.currentIndexChanged.connect(\n"
    "            self._clear_church_link_add_duplicate_validation"
    in source
)

assert (
    "self.church_link_edit_name_entry.textChanged.connect(\n"
    "            self._clear_church_link_edit_duplicate_validation"
    in source
)
assert (
    "self.church_link_edit_type_combo.currentIndexChanged.connect(\n"
    "            self._clear_church_link_edit_duplicate_validation"
    in source
)

show_duplicate = method_body(
    "_show_duplicate_church_link_validation"
)
assert "label.setVisible(True)" in show_duplicate
assert 'error_style = "border: 1px solid #d9534f;"' in show_duplicate
assert "name_entry.setStyleSheet(error_style)" in show_duplicate
assert "type_combo.setStyleSheet(error_style)" in show_duplicate
assert "name_entry.setFocus()" in show_duplicate

clear_widgets = method_body(
    "_clear_church_link_duplicate_validation_widgets"
)
assert "label.setVisible(False)" in clear_widgets
assert 'name_entry.setStyleSheet("")' in clear_widgets
assert 'type_combo.setStyleSheet("")' in clear_widgets

# The duplicate path no longer owns a QMessageBox warning helper.
assert "_warn_duplicate_church_link" not in source


# Internal UUIDs remain the storage/edit identity and are not replaced by
# Type.Name.
assert "uuid.uuid4().hex" in add
assert '"id": uuid.uuid4().hex' in add


# Both shipped locales contain the inline duplicate message. The old
# QMessageBox-only title is deliberately gone.
for locale in (
    "en-US.json",
    "ru-RU.json",
):
    data = json.loads(
        (
            ROOT
            / "locales"
            / locale
        ).read_text(encoding="utf-8")
    )

    church = data["settings"]["church_identity"]

    assert "duplicate_link_title" not in church

    message = church["duplicate_link_message"]
    assert "{name}" in message
    assert "{type}" in message


print(
    "Church Identity saved-link public identity uniqueness "
    "contract tests passed."
)
