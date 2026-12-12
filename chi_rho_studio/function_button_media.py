"""Quick Recall references with explicit Host/temporary Guest ownership."""

import hashlib

from .media_library import MediaLibraryError


GUEST_PREFIX = "guest-media:"


def _guest_scope(library):
    # Guest roots are unique per opening, including repeated opens of one plan.
    return hashlib.sha256(str(library.root.resolve()).encode("utf-8")).hexdigest()


def recall_media_reference(library, record, *, guest=False):
    if guest:
        return f"{GUEST_PREFIX}{_guest_scope(library)}:{record['id']}"
    return library.named_recall_reference(record)


def resolve_recall_media(host_library, guest_library, reference):
    """Return (owning library, record, is_guest); never cross library scopes."""
    reference = str(reference or "").strip()
    if reference.startswith(GUEST_PREFIX):
        parts = reference.split(":", 2)
        if (
            guest_library is None
            or len(parts) != 3
            or parts[1] != _guest_scope(guest_library)
            or not parts[2]
        ):
            return None
        library, record, guest = guest_library, guest_library.get(parts[2]), True
    else:
        library, record, guest = (
            host_library,
            host_library.resolve_recall_record(reference),
            False,
        )
    return (library, record, guest) if record else None


def recall_media_path(library, record, *, named_revisions=None):
    """Return the available file for a reusable Recall target."""
    if not library.is_presentation_eligible(record, named_revisions=named_revisions):
        return None
    try:
        path = library.source_path(record)
        return path if path.is_file() else None
    except (MediaLibraryError, OSError):
        return None


def recall_media_choices(host_library, guest_library):
    for library, guest in ((host_library, False), (guest_library, True)):
        if library is None:
            continue
        for record in library.list_presentation_items():
            reference = recall_media_reference(library, record, guest=guest)
            if reference:
                yield reference, record, guest


def recall_media_title(translator, record, *, guest=False):
    title = str(record.get("title", "Untitled"))
    if guest:
        title = translator.tr("media.guest_media_label", "{title} [Guest]", title=title)
    return title
