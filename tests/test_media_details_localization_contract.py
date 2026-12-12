from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


def class_body(name: str) -> str:
    start = SOURCE.index(f"class {name}(")
    end = SOURCE.find("\nclass ", start + 1)
    if end < 0:
        end = len(SOURCE)
    return SOURCE[start:end]


close_pattern = re.compile(
    r"close_button\s*=\s*buttons\.button\(.*?"
    r"close_button\.setText\(.*?"
    r"self\.translator\.tr\(\s*"
    r'["\']common\.close["\']',
    re.DOTALL,
)


for class_name in (
    "MediaDetailsDialog",
    "ScenePackageDetailsDialog",
):
    body = class_body(class_name)

    assert (
        'self.translator.tr("common.save", "Save")'
        in body
    ), (
        f"{class_name} must translate its "
        "CRS-owned Save button"
    )

    assert close_pattern.search(body), (
        f"{class_name} must retrieve the Qt Close "
        "button and translate it through common.close"
    )


print(
    "Media Details localization contract tests passed."
)
