from __future__ import annotations

import base64
import re

from .church_qr import qr_svg_bytes


class HtmlSceneChurchIdentityReferenceError(ValueError):
    """Raised when a CRS HTML Church Identity reference cannot be resolved."""


_REFERENCE_PATTERN = re.compile(
    r"\{CID\.([A-Za-z][A-Za-z0-9]*)(?:\.([^{}]+))?\}"
)

_CID_CANDIDATE_PATTERN = re.compile(
    r"\{CID\.[^{}]*\}"
)

_SCALAR_REFERENCES = {
    "Name": "name",
    "Logo": "logo_url",
    "Phone": "phone",
    "BibleVerse": "bible_verse",
    "Saying": "saying",
}


# Stable public names used by CRS HTML tokens.
#
# These are deliberately separate from localized operator labels and from
# the internal workspace values stored on each saved link.
_LINK_PUBLIC_TYPES = {
    "website": "Website",
    "donation": "Giving",
    "social": "Social",
    "livestream": "Livestream",
    "contact": "Contact",
    "registration": "Registration",
    "other": "Other",
}

_LINK_INTERNAL_TYPES = {
    public.casefold(): internal
    for internal, public in _LINK_PUBLIC_TYPES.items()
}


def _identity_value(
    church_identity: dict,
    field: str,
) -> str:
    return str(
        church_identity.get(field, "") or ""
    ).strip()


def church_link_reference_name(
    value: object,
) -> str:
    """Return the token-safe public name for one saved-link display name.

    The visible saved-link name remains operator-owned. The public reference
    form replaces runs of punctuation/whitespace with a single hyphen so the
    generated token remains readable and deterministic.
    """

    text = str(value or "").strip()
    if not text:
        return ""

    result: list[str] = []
    pending_separator = False

    for character in text:
        if character.isalnum():
            if pending_separator and result:
                result.append("-")
            result.append(character)
            pending_separator = False
        else:
            pending_separator = True

    return "".join(result).strip("-")


def church_link_public_type(
    value: object,
) -> str:
    """Return the stable public token type for one internal saved-link type."""

    internal = str(value or "").strip().casefold()

    return _LINK_PUBLIC_TYPES.get(
        internal,
        _LINK_PUBLIC_TYPES["other"],
    )


def church_link_reference_key(
    link_type: object,
    name: object,
) -> tuple[str, str]:
    """Return the case-insensitive public identity for one saved link."""

    return (
        church_link_public_type(link_type).casefold(),
        church_link_reference_name(name).casefold(),
    )


def _saved_links(
    church_identity: dict,
) -> list[dict]:
    raw_links = church_identity.get("links", [])
    if not isinstance(raw_links, list):
        return []

    return [
        raw_link
        for raw_link in raw_links
        if isinstance(raw_link, dict)
    ]


def _links_by_reference(
    church_identity: dict,
) -> dict[tuple[str, str], list[dict]]:
    links: dict[
        tuple[str, str],
        list[dict],
    ] = {}

    for raw_link in _saved_links(
        church_identity
    ):
        name = str(
            raw_link.get("name", "") or ""
        ).strip()
        url = str(
            raw_link.get("url", "") or ""
        ).strip()

        if not name or not url:
            continue

        key = church_link_reference_key(
            raw_link.get("type", "other"),
            name,
        )

        # A name made entirely of punctuation cannot form a public token.
        if not key[1]:
            continue

        links.setdefault(
            key,
            [],
        ).append(raw_link)

    return links


def _required_value(
    value: str,
    *,
    token: str,
) -> str:
    if value:
        return value

    raise HtmlSceneChurchIdentityReferenceError(
        f"Church Identity reference {token} has no value."
    )


def _saved_link_from_qualifier(
    qualifier: str | None,
    church_identity: dict,
    *,
    token: str,
) -> dict:
    value = str(qualifier or "").strip()

    type_name, separator, link_name = value.partition(".")

    type_name = type_name.strip()
    link_name = link_name.strip()

    if not separator or not type_name or not link_name:
        raise HtmlSceneChurchIdentityReferenceError(
            f"Church Identity reference {token} "
            "requires Type.Name."
        )

    internal_type = _LINK_INTERNAL_TYPES.get(
        type_name.casefold()
    )
    if internal_type is None:
        raise HtmlSceneChurchIdentityReferenceError(
            f"Church Identity reference {token} "
            f"uses unsupported saved-link type: {type_name}"
        )

    reference_name = church_link_reference_name(
        link_name
    )
    if not reference_name:
        raise HtmlSceneChurchIdentityReferenceError(
            f"Church Identity reference {token} "
            "requires a valid saved-link name."
        )

    key = (
        church_link_public_type(
            internal_type
        ).casefold(),
        reference_name.casefold(),
    )

    matches = _links_by_reference(
        church_identity
    ).get(
        key,
        [],
    )

    if not matches:
        raise HtmlSceneChurchIdentityReferenceError(
            f"Church Identity reference {token} "
            "does not match a saved link."
        )

    if len(matches) > 1:
        raise HtmlSceneChurchIdentityReferenceError(
            f"Church Identity reference {token} "
            "is ambiguous because more than one saved link "
            "has that Type and Name."
        )

    return matches[0]


def _resolve_reference(
    kind: str,
    qualifier: str | None,
    church_identity: dict,
    *,
    token: str,
) -> str:
    if kind in _SCALAR_REFERENCES:
        if qualifier is not None:
            raise HtmlSceneChurchIdentityReferenceError(
                f"Church Identity reference {token} "
                "does not accept a qualifier."
            )

        return _required_value(
            _identity_value(
                church_identity,
                _SCALAR_REFERENCES[kind],
            ),
            token=token,
        )

    if kind == "Address":
        address = _required_value(
            _identity_value(
                church_identity,
                "address",
            ),
            token=token,
        )

        if qualifier is None:
            return address

        try:
            line_number = int(qualifier)
        except (TypeError, ValueError) as error:
            raise HtmlSceneChurchIdentityReferenceError(
                f"Church Identity reference {token} "
                "requires a positive address line number."
            ) from error

        if line_number < 1:
            raise HtmlSceneChurchIdentityReferenceError(
                f"Church Identity reference {token} "
                "requires a positive address line number."
            )

        lines = address.splitlines()

        if line_number > len(lines):
            raise HtmlSceneChurchIdentityReferenceError(
                f"Church Identity reference {token} "
                "does not exist."
            )

        return _required_value(
            lines[line_number - 1].strip(),
            token=token,
        )

    if kind not in {
        "Link",
        "LinkName",
        "QR",
    }:
        raise HtmlSceneChurchIdentityReferenceError(
            f"Unsupported Church Identity reference: {token}"
        )

    link = _saved_link_from_qualifier(
        qualifier,
        church_identity,
        token=token,
    )

    if kind == "LinkName":
        return _required_value(
            str(
                link.get("name", "") or ""
            ).strip(),
            token=token,
        )

    url = _required_value(
        str(
            link.get("url", "") or ""
        ).strip(),
        token=token,
    )

    if kind == "Link":
        return url

    svg = qr_svg_bytes(url)
    encoded = base64.b64encode(
        svg
    ).decode("ascii")

    return (
        "data:image/svg+xml;base64,"
        + encoded
    )


def resolve_church_identity_references(
    value: str,
    church_identity: dict | None,
) -> str:
    """Resolve CRS Church Identity references in one text value.

    Saved links use the public Type.Name identity. Their internal UUID remains
    a workspace implementation detail and never appears in the HTML token.
    """

    text = str(value or "")
    identity = (
        church_identity
        if isinstance(church_identity, dict)
        else {}
    )

    def replace(
        match: re.Match[str],
    ) -> str:
        token = match.group(0)
        kind = match.group(1)
        qualifier = match.group(2)

        if qualifier is not None:
            qualifier = qualifier.strip()

        return _resolve_reference(
            kind,
            qualifier,
            identity,
            token=token,
        )

    resolved = _REFERENCE_PATTERN.sub(
        replace,
        text,
    )

    malformed = _CID_CANDIDATE_PATTERN.search(
        resolved
    )
    if malformed is not None:
        raise HtmlSceneChurchIdentityReferenceError(
            "Unsupported or malformed Church Identity "
            f"reference: {malformed.group(0)}"
        )

    return resolved


def _project_html_scene_control_church_identity_references(
    manifest: dict | None,
    control_values: dict | None,
    church_identity: dict | None,
    *,
    preserve_errors: bool,
    error_control_ids: list[str] | None = None,
) -> tuple[dict[str, object], list[str]]:
    """Project CID references into one copied effective-control mapping."""

    resolved = (
        dict(control_values)
        if isinstance(control_values, dict)
        else {}
    )
    errors: list[str] = []

    if not isinstance(manifest, dict):
        return resolved, errors

    controls = manifest.get("controls", [])
    if not isinstance(controls, list):
        return resolved, errors

    identity = (
        church_identity
        if isinstance(church_identity, dict)
        else {}
    )

    def project_value(
        value: object,
        target: str,
        label: str,
    ) -> object:
        if not isinstance(value, str):
            return value
        try:
            return resolve_church_identity_references(value, identity)
        except HtmlSceneChurchIdentityReferenceError as error:
            if not preserve_errors:
                raise HtmlSceneChurchIdentityReferenceError(
                    f"{label}: {error}"
                ) from error
            errors.append(f"{label}: {error}")
            if error_control_ids is not None:
                error_control_ids.append(target)
            return value

    def resolve_scope(
        declared_controls: object,
    ) -> None:
        if not isinstance(declared_controls, list):
            return

        for control in declared_controls:
            if not isinstance(control, dict):
                continue

            control_type = str(
                control.get("type", "") or ""
            ).strip()

            if control_type == "group":
                resolve_scope(
                    control.get("controls", [])
                )
                continue

            if control_type == "repeatable":
                parent_id = str(control.get("id", "") or "").strip()
                rows = resolved.get(parent_id)
                children = control.get("controls", [])
                if not isinstance(rows, list) or not isinstance(children, list):
                    continue
                parent_label = str(control.get("label", "") or "").strip() or parent_id
                rule = control.get("max_items_by")
                if isinstance(rule, dict):
                    limit = rule.get("values", {}).get(resolved.get(rule.get("control")))
                    if isinstance(limit, int) and len(rows) > limit:
                        message = (
                            f"{parent_label}: {len(rows)} rows exceed the "
                            f"{limit} allowed for {resolved.get(rule.get('control'))}. "
                            "Remove the extra rows before Bake."
                        )
                        if not preserve_errors:
                            raise HtmlSceneChurchIdentityReferenceError(message)
                        errors.append(message)
                projected_rows = []
                for index, row in enumerate(rows):
                    if not isinstance(row, dict):
                        projected_rows.append(row)
                        continue
                    projected_row = dict(row)
                    for child in children:
                        if (
                            not isinstance(child, dict)
                            or child.get("type") not in {"text", "multiline", "markdown"}
                            or child.get("church_identity") is not True
                        ):
                            continue
                        child_id = str(child.get("id", "") or "").strip()
                        if not child_id or child_id not in row:
                            continue
                        child_label = str(child.get("label", "") or "").strip() or child_id
                        projected_row[child_id] = project_value(
                            row[child_id],
                            f"{parent_id}[{index}].{child_id}",
                            f"{parent_label} {index + 1} / {child_label}",
                        )
                    projected_rows.append(projected_row)
                resolved[parent_id] = projected_rows
                continue

            if (
                control_type
                not in {"text", "multiline", "markdown"}
                or control.get("church_identity") is not True
            ):
                continue

            control_id = str(
                control.get("id", "") or ""
            ).strip()
            if not control_id:
                continue

            label = str(control.get("label", "") or "").strip() or control_id
            resolved[control_id] = project_value(
                resolved.get(control_id), control_id, label,
            )

    resolve_scope(controls)

    return resolved, errors


def resolve_html_scene_control_church_identity_references(
    manifest: dict | None,
    control_values: dict | None,
    church_identity: dict | None,
) -> dict[str, object]:
    """Strictly resolve CID references in opted-in HTML scene controls.

    This is the deterministic form intended for operations such as Bake.
    Invalid, missing, or ambiguous references remain explicit errors.
    """

    resolved, _errors = (
        _project_html_scene_control_church_identity_references(
            manifest,
            control_values,
            church_identity,
            preserve_errors=False,
        )
    )
    return resolved


def resolve_html_scene_control_church_identity_references_for_preview(
    manifest: dict | None,
    control_values: dict | None,
    church_identity: dict | None,
    *,
    error_control_ids: list[str] | None = None,
) -> tuple[dict[str, object], list[str]]:
    """Resolve Draft Preview CID references without breaking the preview.

    A failing control keeps its original raw token text while other controls
    continue resolving. The returned errors are for inline operator feedback.
    When supplied, error_control_ids receives the corresponding control IDs.
    """

    return _project_html_scene_control_church_identity_references(
        manifest,
        control_values,
        church_identity,
        preserve_errors=True,
        error_control_ids=error_control_ids,
    )


def church_identity_reference_candidates(
    church_identity: dict | None,
) -> list[dict]:
    """Return available public CID references for the native insertion UI."""

    identity = (
        church_identity
        if isinstance(church_identity, dict)
        else {}
    )

    candidates: list[dict] = []

    for kind, field in _SCALAR_REFERENCES.items():
        value = _identity_value(
            identity,
            field,
        )
        if not value:
            continue

        candidates.append(
            {
                "token": f"{{CID.{kind}}}",
                "kind": field,
                "preview": value,
            }
        )

    address = _identity_value(
        identity,
        "address",
    )
    if address:
        candidates.append(
            {
                "token": "{CID.Address}",
                "kind": "address",
                "preview": address,
            }
        )

        for index, line in enumerate(
            address.splitlines(),
            start=1,
        ):
            line = line.strip()
            if not line:
                continue

            candidates.append(
                {
                    "token": (
                        f"{{CID.Address.{index}}}"
                    ),
                    "kind": "address_line",
                    "line": index,
                    "preview": line,
                }
            )

    by_reference = _links_by_reference(
        identity
    )

    for link in _saved_links(identity):
        name = str(
            link.get("name", "") or ""
        ).strip()
        link_type = str(
            link.get("type", "other") or "other"
        ).strip().casefold()
        url = str(
            link.get("url", "") or ""
        ).strip()

        reference_name = (
            church_link_reference_name(name)
        )
        public_type = church_link_public_type(
            link_type
        )

        if (
            not name
            or not reference_name
            or not url
        ):
            continue

        key = (
            public_type.casefold(),
            reference_name.casefold(),
        )

        # Never offer a token that would resolve ambiguously.
        if len(by_reference.get(key, [])) != 1:
            continue

        reference = (
            f"{public_type}.{reference_name}"
        )

        common = {
            "link_name": name,
            "link_type": link_type,
            "link_public_type": public_type,
            "link_reference_name": reference_name,
        }

        candidates.append(
            {
                **common,
                "token": (
                    f"{{CID.LinkName.{reference}}}"
                ),
                "kind": "link_name",
                "preview": name,
            }
        )
        candidates.append(
            {
                **common,
                "token": (
                    f"{{CID.Link.{reference}}}"
                ),
                "kind": "link_url",
                "preview": url,
            }
        )
        candidates.append(
            {
                **common,
                "token": (
                    f"{{CID.QR.{reference}}}"
                ),
                "kind": "link_qr",
                "preview": url,
            }
        )

    return candidates
