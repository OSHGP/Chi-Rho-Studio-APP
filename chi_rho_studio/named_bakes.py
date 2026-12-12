"""Host-owned named drafts and immutable published revisions for CRS HTML."""

from __future__ import annotations

import copy
import unicodedata
import uuid


def bake_name(value):
    name = unicodedata.normalize("NFC", str(value or "")).strip()
    if (
        not name
        or len(name) > 120
        or any(unicodedata.category(c).startswith("C") for c in name)
    ):
        raise ValueError(
            "Enter a preset name of 1–120 characters without control characters."
        )
    return name


def named_entries(source):
    entries = source.get("crs_named_bakes") if isinstance(source, dict) else None
    return copy.deepcopy(entries) if isinstance(entries, list) else []


def named_projection(source, entry):
    result = copy.deepcopy(source)
    result["crs_named_selected_id"] = entry["id"]
    result["crs_scene_values"] = copy.deepcopy(entry.get("values", {}))
    result["crs_scene_baked_media_id"] = entry.get("baked_media_id", "")
    return result


def selected_bake_preview_record(media, library):
    """Use the selected published revision for a named Settings row preview."""

    if not isinstance(media, dict) or not isinstance(media.get("crs_named_bakes"), list):
        return media
    selected_id = str(media.get("crs_named_selected_id", ""))
    entry = next(
        (item for item in named_entries(media) if item.get("id") == selected_id),
        None,
    )
    baked_id = str(entry.get("baked_media_id", "")).strip() if entry else ""
    baked = library.get(baked_id) if baked_id else None
    if (
        isinstance(baked, dict)
        and baked.get("kind") == "html"
        and baked.get("crs_named_source_id") == media.get("id")
        and baked.get("crs_named_bake_id") == selected_id
        and isinstance(baked.get("crs_scene_bake"), dict)
    ):
        return baked
    return media


class NamedBakeLibraryMixin:
    def _named_presentation_revisions(self):
        """Index owned and current artifacts without enumerating Media files."""
        current = {}
        owned = set()
        for source in self._items.values():
            if not isinstance(source.get("crs_scene_manifest"), dict):
                continue
            owned.update(source.get("crs_named_revision_ids", []))
            for entry in named_entries(source):
                current[entry.get("baked_media_id", "")] = (source, entry)
        return owned, current

    def named_owner(self, media_id):
        """Only source-owned revision membership establishes local ownership."""
        item = self._items.get(str(media_id))
        if item is None:
            return None
        if isinstance(item.get("crs_scene_manifest"), dict):
            return self.get(media_id)
        for source in self._items.values():
            if isinstance(source.get("crs_scene_manifest"), dict) and str(
                media_id
            ) in source.get("crs_named_revision_ids", []):
                return copy.deepcopy(source)
        return None

    def _commit_named_record(self, item, *, related=()):
        updates = {record["id"]: copy.deepcopy(record) for record in (*related, item)}
        previous = {key: copy.deepcopy(self._items[key]) for key in updates}
        self._items.update(updates)
        try:
            self.save()
        except BaseException:
            self._items.update(previous)
            raise
        return self.get(item["id"])

    def ensure_named_bakes(self, media_id, *, default_name="View 1"):
        """Lazily adopt the legacy draft and published artifact as View 1."""
        from .media_library import MediaLibraryError

        source = self.editable_source_for(media_id)
        if not source or not isinstance(source.get("crs_scene_manifest"), dict):
            raise MediaLibraryError("Media item is not an editable CRS HTML scene")
        if "crs_named_bakes" in source:
            return source
        linked = str(source.get("crs_scene_baked_media_id", ""))
        entry = {
            "id": uuid.uuid4().hex,
            "name": bake_name(default_name),
            "values": copy.deepcopy(source.get("crs_scene_values", {})),
            "baked_media_id": linked,
        }
        source["crs_named_bakes"] = [entry]
        source["crs_named_selected_id"] = entry["id"]
        source["crs_named_legacy_entry_id"] = entry["id"]
        source["crs_named_revision_ids"] = [linked] if linked else []
        # No artifact bytes or legacy queue references are changed by adoption.
        return self._commit_named_record(source)

    def named_bake(self, media_id, selected_id=None):
        source = self.editable_source_for(media_id)
        if not source:
            return None
        selected_id = selected_id or source.get("crs_named_selected_id")
        entry = next((e for e in named_entries(source) if e["id"] == selected_id), None)
        return named_projection(source, entry) if entry else source

    def save_named_draft(
        self, media_id, name, values, *, entry_id=None, remember_last_view=None
    ):
        """Save by stable preset ID, or explicitly create with entry_id="".

        Omitting entry_id retains the name-based API for older internal callers.
        The editor always supplies an ID so renaming cannot create or merge.
        """
        from .media_library import MediaLibraryError

        if remember_last_view is not None and type(remember_last_view) is not bool:
            raise MediaLibraryError("Remember Last View must be true or false.")
        try:
            name = bake_name(name)
        except ValueError as error:
            raise MediaLibraryError(str(error)) from error
        source = self.ensure_named_bakes(media_id)
        entries = named_entries(source)
        matching = next(
            (e for e in entries if e["name"].casefold() == name.casefold()), None
        )
        entry = (
            matching
            if entry_id is None
            else next((e for e in entries if e["id"] == entry_id), None)
        )
        if entry_id and entry is None:
            raise MediaLibraryError("The preset is unavailable.")
        if matching is not None and (entry is None or matching["id"] != entry["id"]):
            raise MediaLibraryError("A preset with this name already exists.")
        if entry is None:
            entry = {
                "id": uuid.uuid4().hex,
                "name": name,
                "values": {},
                "baked_media_id": "",
            }
            entries.append(entry)
        previous_name = entry["name"]
        entry["name"] = name
        if remember_last_view is not None:
            entry["remember_last_view"] = remember_last_view
        # Reuse production value/asset validation on an isolated index snapshot.
        staged = copy.copy(self)
        staged._items = copy.deepcopy(self._items)
        staged.save = lambda: None
        from .media_library import _html_scene_scalar_controls

        if not _html_scene_scalar_controls(
            source["crs_scene_manifest"].get("controls", [])
        ):
            if values:
                raise MediaLibraryError(
                    "HTML media does not declare CRS scene controls"
                )
            candidate = {**source, "crs_scene_values": {}}
        else:
            candidate = staged.update_html_scene_values(source["id"], values or {})
        entry["values"] = copy.deepcopy(candidate.get("crs_scene_values", {}))
        source["crs_named_bakes"] = entries
        source = named_projection(source, entry)
        related = []
        baked_id = entry.get("baked_media_id", "")
        revisions = source.get("crs_named_revision_ids", [])
        baked = self.get(baked_id) if baked_id in revisions else None
        if (
            previous_name != name
            and baked
            and (
                baked.get("crs_named_bake_id") == entry["id"]
                or (
                    not baked.get("crs_named_bake_id")
                    and entry["id"] == source.get("crs_named_legacy_entry_id")
                    and baked_id == revisions[0]
                )
            )
        ):
            # Only display metadata changes. Prepared HTML, signature, revision
            # ID and already queued occurrence labels remain intact.
            baked["title"] = source["title"] + "-" + name
            baked["crs_named_name"] = name
            related.append(baked)
        return self._commit_named_record(source, related=related)

    def select_named_bake(self, media_id, entry_id):
        from .media_library import MediaLibraryError

        source = self.ensure_named_bakes(media_id)
        entry = next((e for e in named_entries(source) if e["id"] == entry_id), None)
        if entry is None:
            raise MediaLibraryError("The preset is unavailable.")
        return self._commit_named_record(named_projection(source, entry))

    def remove_named_bake(self, media_id, entry_id, *, retain_revision_ids=None):
        from .media_library import MediaLibraryError

        source = self.ensure_named_bakes(media_id)
        entries = named_entries(source)
        if not any(e["id"] == entry_id for e in entries):
            raise MediaLibraryError("The preset is unavailable.")
        source["crs_named_bakes"] = [e for e in entries if e["id"] != entry_id]
        if source["crs_named_bakes"]:
            source = named_projection(source, source["crs_named_bakes"][0])
        else:
            source.update(
                crs_named_selected_id="",
                crs_scene_values={},
                crs_scene_baked_media_id="",
            )
        # UI callers supply the current queue/live dependency set. Unknown
        # callers conservatively retain revisions rather than losing a service.
        discard = {}
        if retain_revision_ids is not None:
            retained = set(retain_revision_ids)
            for revision_id in source.get("crs_named_revision_ids", []):
                record = self._items.get(revision_id)
                same_name = record and (
                    record.get("crs_named_bake_id") == entry_id
                    or (
                        source.get("crs_named_legacy_entry_id") == entry_id
                        # Only an adopted pre-named artifact lacks this marker.
                        # An unbaked initial entry has no legacy artifact; the
                        # first revision can belong to a different named bake.
                        and not record.get("crs_named_bake_id")
                        and revision_id
                        == source.get("crs_named_revision_ids", [None])[0]
                    )
                )
                if same_name and revision_id not in retained:
                    discard[revision_id] = copy.deepcopy(record)
            source["crs_named_revision_ids"] = [
                r for r in source.get("crs_named_revision_ids", []) if r not in discard
            ]
        previous = copy.deepcopy(self._items[source["id"]])
        self._items[source["id"]] = source
        for revision_id in discard:
            self._items.pop(revision_id)
        try:
            self.save()
        except BaseException:
            self._items[source["id"]] = previous
            self._items.update(discard)
            raise
        # Index commit precedes best-effort cleanup. Each artifact directory is
        # confined and instance-owned, never the editable package or its assets.
        import shutil

        for revision_id, record in discard.items():
            directory = self.items_root / revision_id
            expected = directory.relative_to(self.root).as_posix()
            if (
                record.get("source", {}).get("root") == expected
                and not directory.is_symlink()
            ):
                shutil.rmtree(directory, ignore_errors=True)
        return self.get(source["id"])

    def list_front_media_items(self):
        """One package row even before its first preset has been saved."""
        rows = [
            i for i in self.list_presentation_items() if not self.named_owner(i["id"])
        ]
        for source in self.list_items():
            if isinstance(source.get("crs_scene_manifest"), dict):
                rows.append(source)
        return sorted(rows, key=lambda i: (i["title"].casefold(), i["id"]))

    def named_recall_reference(self, record):
        owner = self.named_owner(record["id"])
        if owner:
            entry = next(
                (
                    e
                    for e in named_entries(owner)
                    if e.get("baked_media_id") == record["id"]
                ),
                None,
            )
            if entry:
                return "named-bake:" + owner["id"] + ":" + entry["id"]
        return record["id"]

    def resolve_recall_record(self, reference):
        reference = str(reference or "")
        if reference.startswith("named-bake:"):
            parts = reference.split(":")
            if len(parts) != 3:
                return None
            owner = self.get(parts[1])
            entry = next((e for e in named_entries(owner) if e["id"] == parts[2]), None)
            return self.get(entry.get("baked_media_id", "")) if entry else None
        record = self.get(reference)
        owner = self.named_owner(reference) if record else None
        if (
            owner
            and isinstance(owner.get("crs_named_bakes"), list)
            and owner["id"] != record["id"]
        ):
            # Also keep pre-upgrade Function Buttons attached to their name.
            for e in named_entries(owner):
                if e.get("baked_media_id") == reference:
                    return record
                if record.get("crs_named_bake_id") == e["id"]:
                    return self.get(e.get("baked_media_id", ""))
            # The legacy View 1 revision has no portable name marker.
            revisions = owner.get("crs_named_revision_ids", [])
            if (
                revisions
                and reference == revisions[0]
                and not record.get("crs_named_bake_id")
            ):
                entry = next(
                    (
                        e
                        for e in named_entries(owner)
                        if e["id"] == owner.get("crs_named_legacy_entry_id")
                    ),
                    None,
                )
                return self.get(entry.get("baked_media_id", "")) if entry else None
            return None
        return record
