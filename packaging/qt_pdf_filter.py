"""Exclude Qt PDF binaries when CRS does not expose PDF as an image format."""
from __future__ import annotations

import importlib
from pathlib import Path


QT_PDF_FILES = (
    "_internal/PySide6/Qt6Pdf.dll",
    "_internal/PySide6/plugins/imageformats/qpdf.dll",
)
_PE_SUFFIXES = {".dll", ".exe", ".pyd"}
_SOURCE_MARKERS = (b"qtpdf", b"qpdf", b".pdf", b"application/pdf")


def _check_source(source_root: Path) -> None:
    paths = [source_root / "app.py", *(source_root / "chi_rho_studio").rglob("*.py")]
    for path in paths:
        if path.is_file() and any(marker in path.read_bytes().lower()
                                  for marker in _SOURCE_MARKERS):
            raise RuntimeError(f"CRS source now references PDF: {path}")


def _imports_qt_pdf(path: Path, pefile_module: object) -> bool:
    pe = pefile_module.PE(str(path), fast_load=True)
    try:
        entry = pefile_module.DIRECTORY_ENTRY
        pe.parse_data_directories(directories=[
            entry["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            entry["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        imports = (*getattr(pe, "DIRECTORY_ENTRY_IMPORT", ()),
                   *getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", ()))
        return any(item.dll.decode("ascii", errors="replace").casefold()
                   == "qt6pdf.dll" for item in imports)
    finally:
        pe.close()


def exclude_unused_qt_pdf(package: Path, source_root: Path,
                          *, pefile_module: object | None = None) -> list[str]:
    """Remove only the known pair after checking source and native imports."""
    _check_source(source_root)
    expected = set(QT_PDF_FILES)
    found = {path.relative_to(package).as_posix()
             for path in package.rglob("*")
             if path.is_file() and ("pdf" in path.name.casefold())
             and path.suffix.casefold() in _PE_SUFFIXES}
    if found and found != expected:
        raise RuntimeError("Unexpected Qt PDF bundle members: "
                           + ", ".join(sorted(found ^ expected)))

    pefile_module = pefile_module or importlib.import_module("pefile")
    for path in package.rglob("*"):
        if not path.is_file() or path.suffix.casefold() not in _PE_SUFFIXES:
            continue
        relative = path.relative_to(package).as_posix()
        if relative in expected:
            continue
        try:
            imports_pdf = _imports_qt_pdf(path, pefile_module)
        except Exception as exc:
            raise RuntimeError(f"Cannot inspect native imports: {path}") from exc
        if imports_pdf:
            raise RuntimeError(f"Native binary requires Qt PDF: {path}")

    for relative in QT_PDF_FILES:
        (package / relative).unlink(missing_ok=True)
    return sorted(found)
