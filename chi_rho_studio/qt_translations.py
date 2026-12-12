"""Translate Qt-owned controls using CRS's selected application language."""
from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator


def install_qt_translations(application, locale, *, translations_path=None):
    """Load Qt's own catalog and retain it for the application's lifetime.

    CRS JSON packs still translate CRS text. Qt's qtbase catalog supplies
    standard dialog buttons and widget menus. Missing catalogs leave Qt's
    English source text intact. Call at startup, before translated controls.
    """
    if application is None:
        return False
    previous = getattr(application, '_crs_qt_translator', None)
    if previous is not None:
        application.removeTranslator(previous)
        previous.deleteLater()
    application._crs_qt_translator = None
    code = str(locale or 'en-US').replace('-', '_')
    selected = QLocale(code)
    if selected.language() == QLocale.Language.C:
        return False
    directory = (QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
                 if translations_path is None else str(translations_path))
    translator = QTranslator(application)
    loaded = translator.load(selected, 'qtbase', '_', directory)
    if loaded and application.installTranslator(translator):
        application._crs_qt_translator = translator
        return True
    translator.deleteLater()
    return False
