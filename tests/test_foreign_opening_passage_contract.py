from __future__ import annotations

import ast
import copy
import json
import os
import textwrap
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QToolButton

from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow

ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def method(name: str) -> str:
    tree = ast.parse(SOURCE)
    lines = SOURCE.splitlines()

    for node in tree.body:
        if (
            isinstance(node, ast.ClassDef)
            and node.name == "MainWindow"
        ):
            for child in node.body:
                if (
                    isinstance(
                        child,
                        (ast.FunctionDef, ast.AsyncFunctionDef),
                    )
                    and child.name == name
                ):
                    return "\n".join(
                        lines[
                            child.lineno - 1:
                            child.end_lineno
                        ]
                    )

    raise AssertionError(
        f"MainWindow.{name} not found"
    )


helper_source = method(
    "_normalize_foreign_opening_passages"
)

namespace = {}
exec(
    textwrap.dedent(helper_source),
    namespace,
)

normalize = namespace[
    "_normalize_foreign_opening_passages"
]


def bible(
    reference: str,
    *,
    opening: bool = False,
    resume: bool = False,
) -> dict:
    return {
        "type": "bible",
        "reference": reference,
        "opening_passage": opening,
        "opening_passage_resume_last_verse": resume,
    }


host = [
    bible(
        "Tobit 1:1-9",
        opening=True,
        resume=True,
    )
]

incoming = [
    bible(
        "Tobit 1:1-9",
        opening=True,
        resume=True,
    ),
    bible("1 Timothy 3:16"),
    bible("Titus 1:1-15"),
    bible("Matthew 24"),
]

incoming_copy = copy.deepcopy(incoming)

result = normalize(
    None,
    incoming_copy,
    existing_queue=host,
    append=True,
)

assert result == "existing_kept"
assert host[0]["opening_passage"] is True
assert incoming_copy[0]["reference"] == "Tobit 1:1-9"
assert incoming_copy[0]["opening_passage"] is False
assert (
    incoming_copy[0]["opening_passage_resume_last_verse"]
    is False
)

# Duplicate Bible scenes remain intact; only the Opening Passage marker
# is demoted.
assert len(incoming_copy) == 4
assert [
    item["reference"]
    for item in incoming_copy
] == [
    "Tobit 1:1-9",
    "1 Timothy 3:16",
    "Titus 1:1-15",
    "Matthew 24",
]


no_host_opening = [
    bible("Existing Host Bible")
]

multiple_incoming = [
    bible(
        "First imported",
        opening=True,
        resume=True,
    ),
    bible(
        "Second imported",
        opening=True,
        resume=True,
    ),
    bible(
        "Third imported",
        opening=True,
        resume=False,
    ),
]

result = normalize(
    None,
    multiple_incoming,
    existing_queue=no_host_opening,
    append=True,
)

assert result == "first_kept"
assert multiple_incoming[0]["opening_passage"] is True
assert (
    multiple_incoming[0][
        "opening_passage_resume_last_verse"
    ]
    is True
)
assert multiple_incoming[1]["opening_passage"] is False
assert multiple_incoming[2]["opening_passage"] is False


single_incoming = [
    bible(
        "Only imported",
        opening=True,
        resume=True,
    )
]

result = normalize(
    None,
    single_incoming,
    append=False,
)

assert result == ""
assert single_incoming[0]["opening_passage"] is True
assert (
    single_incoming[0][
        "opening_passage_resume_last_verse"
    ]
    is True
)


replacement_malformed = [
    bible("First", opening=True),
    bible("Second", opening=True),
]

result = normalize(
    None,
    replacement_malformed,
    append=False,
)

assert result == "first_kept"
assert replacement_malformed[0]["opening_passage"] is True
assert replacement_malformed[1]["opening_passage"] is False


local_open = method(
    "_open_foreign_service_plan_as_local_path"
)
guest_open = method(
    "_open_guest_service_plan_path"
)
review = method(
    "_show_foreign_plan_review_notice"
)

assert (
    "_normalize_foreign_opening_passages("
    in local_open
)
assert (
    "_normalize_foreign_opening_passages("
    in guest_open
)

assert (
    "opening_passage_review=opening_passage_review"
    in local_open
)
assert (
    "opening_passage_review=opening_passage_review"
    in guest_open
)

for key in (
    "foreign_review_opening_passage",
    "foreign_review_opening_existing_kept",
    "foreign_review_opening_first_kept",
):
    assert key in review


for locale_name in (
    "en-US.json",
    "ru-RU.json",
):
    locale = json.loads(
        (
            ROOT
            / "locales"
            / locale_name
        ).read_text(encoding="utf-8")
    )

    plans = locale["service_plans"]

    for key in (
        "foreign_review_opening_passage",
        "foreign_review_opening_existing_kept",
        "foreign_review_opening_first_kept",
    ):
        assert plans[key]


class QueueReviewWindow(SimpleNamespace):
    _show_queue_review_notice = MainWindow._show_queue_review_notice


def test_opening_passage_review_uses_localized_queue_notice() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    for locale in ("en-US", "ru-RU"):
        catalog = json.loads((ROOT / "locales" / f"{locale}.json").read_text(encoding="utf-8"))
        with_notice = catalog["service_plans"]
        button = QToolButton()
        try:
            window = QueueReviewWindow(
                foreign_plan_review_button=button,
                i18n=TranslationManager(ROOT / "locales", locale),
            )
            for outcome in ("existing_kept", "first_kept"):
                button.hide()
                MainWindow._show_foreign_plan_review_notice(window, opening_passage_review=outcome)
                assert not button.isHidden()
                assert window._foreign_plan_review_notice_pending
                assert with_notice["foreign_review_opening_passage"] in button.toolTip()
                assert with_notice["foreign_review_opening_" + outcome] in button.toolTip()
                assert button.accessibleDescription() == button.toolTip()
        finally:
            button.close()
    app.processEvents()


if __name__ == "__main__":
    test_opening_passage_review_uses_localized_queue_notice()
    print("Foreign Opening Passage uniqueness contract tests passed.")
