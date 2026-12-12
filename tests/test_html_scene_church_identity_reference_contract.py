from __future__ import annotations

import base64

from chi_rho_studio.church_qr import (
    qr_svg_bytes,
)
from chi_rho_studio.html_scene_church_identity import (
    HtmlSceneChurchIdentityReferenceError,
    church_identity_reference_candidates,
    church_link_public_type,
    church_link_reference_name,
    resolve_church_identity_references,
)


identity = {
    "name": "Smalltown Church",
    "logo_url": "/user-assets/church_logo.png",
    "address": (
        "123 Main Street\n"
        "Smalltown, ND 58000"
    ),
    "phone": "(555) 555-1234",
    "bible_verse": "John 3:16",
    "saying": "Welcome home.",
    "links": [
        {
            "id": "internal-giving-id",
            "name": "Offering",
            "type": "donation",
            "url": "https://example.test/give",
        },
        {
            "id": "internal-website-id",
            "name": "Offering",
            "type": "website",
            "url": "https://example.test/offering",
        },
        {
            "id": "internal-registration-id",
            "name": "Youth Signup",
            "type": "registration",
            "url": "https://example.test/youth",
        },
    ],
}


# Ordinary scalar references remain unchanged.
assert resolve_church_identity_references(
    "{CID.Name}",
    identity,
) == "Smalltown Church"

assert resolve_church_identity_references(
    "{CID.Phone}",
    identity,
) == "(555) 555-1234"

assert resolve_church_identity_references(
    "{CID.Logo}",
    identity,
) == "/user-assets/church_logo.png"

assert resolve_church_identity_references(
    "{CID.BibleVerse}",
    identity,
) == "John 3:16"

assert resolve_church_identity_references(
    "{CID.Saying}",
    identity,
) == "Welcome home."


# Address can still be consumed whole or by physical line.
assert resolve_church_identity_references(
    "{CID.Address}",
    identity,
) == "123 Main Street\nSmalltown, ND 58000"

assert resolve_church_identity_references(
    "{CID.Address.1}",
    identity,
) == "123 Main Street"

assert resolve_church_identity_references(
    "{CID.Address.2}",
    identity,
) == "Smalltown, ND 58000"


# Public saved-link type vocabulary is stable and independent of localized
# operator labels and internal workspace values.
assert church_link_public_type(
    "website"
) == "Website"

assert church_link_public_type(
    "donation"
) == "Giving"

assert church_link_public_type(
    "registration"
) == "Registration"


# Saved-link display names become readable token-safe reference names.
assert church_link_reference_name(
    "Offering"
) == "Offering"

assert church_link_reference_name(
    "Online Giving"
) == "Online-Giving"

assert church_link_reference_name(
    "Youth / Children Signup"
) == "Youth-Children-Signup"


# Type + Name identifies saved links publicly. The same visible name may be
# used by different types without collision.
assert resolve_church_identity_references(
    "{CID.Link.Giving.Offering}",
    identity,
) == "https://example.test/give"

assert resolve_church_identity_references(
    "{CID.Link.Website.Offering}",
    identity,
) == "https://example.test/offering"

assert resolve_church_identity_references(
    "{CID.LinkName.Giving.Offering}",
    identity,
) == "Offering"

assert resolve_church_identity_references(
    "{CID.LinkName.Website.Offering}",
    identity,
) == "Offering"

assert resolve_church_identity_references(
    "{CID.Link.Registration.Youth-Signup}",
    identity,
) == "https://example.test/youth"


# Literal content may freely mix scalar and public saved-link references.
assert resolve_church_identity_references(
    (
        "Call {CID.Phone} or give at "
        "{CID.Link.Giving.Offering}"
    ),
    identity,
) == (
    "Call (555) 555-1234 or give at "
    "https://example.test/give"
)


# QR remains derived data.
qr_value = resolve_church_identity_references(
    "{CID.QR.Giving.Offering}",
    identity,
)

prefix = "data:image/svg+xml;base64,"
assert qr_value.startswith(prefix)

decoded_svg = base64.b64decode(
    qr_value[len(prefix):]
)

assert decoded_svg == qr_svg_bytes(
    "https://example.test/give"
)


# Candidate generation exposes public Type.Name tokens and never leaks the
# internal saved-link UUID/id.
candidates = church_identity_reference_candidates(
    identity
)

tokens = {
    candidate["token"]
    for candidate in candidates
}

for expected in (
    "{CID.Name}",
    "{CID.Phone}",
    "{CID.Address}",
    "{CID.Address.1}",
    "{CID.Address.2}",
    "{CID.LinkName.Giving.Offering}",
    "{CID.Link.Giving.Offering}",
    "{CID.QR.Giving.Offering}",
    "{CID.LinkName.Website.Offering}",
    "{CID.Link.Website.Offering}",
    "{CID.QR.Website.Offering}",
    "{CID.Link.Registration.Youth-Signup}",
):
    assert expected in tokens, expected

for candidate in candidates:
    token = candidate["token"]
    assert "internal-giving-id" not in token
    assert "internal-website-id" not in token
    assert "internal-registration-id" not in token


# Old UUID/id-based public references are no longer accepted.
try:
    resolve_church_identity_references(
        "{CID.Link.internal-giving-id}",
        identity,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "requires Type.Name" in str(error)
else:
    raise AssertionError(
        "Internal saved-link ID leaked into the public CID contract."
    )


# Position-based references are also unsupported.
try:
    resolve_church_identity_references(
        "{CID.Link.1}",
        identity,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "requires Type.Name" in str(error)
else:
    raise AssertionError(
        "Position-based Church Identity link reference was accepted."
    )


# Unknown public types fail explicitly.
try:
    resolve_church_identity_references(
        "{CID.Link.Unknown.Offering}",
        identity,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "unsupported saved-link type" in str(error)
else:
    raise AssertionError(
        "Unknown Church Identity saved-link type was accepted."
    )


# Missing Type.Name references do not silently rebind.
try:
    resolve_church_identity_references(
        "{CID.Link.Giving.Missing}",
        identity,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "does not match a saved link" in str(error)
else:
    raise AssertionError(
        "Missing Church Identity saved-link reference was accepted."
    )


# Duplicate Type + Name is ambiguous rather than selecting arbitrarily.
ambiguous = {
    **identity,
    "links": [
        *identity["links"],
        {
            "id": "second-giving-id",
            "name": "Offering",
            "type": "donation",
            "url": "https://example.test/second-give",
        },
    ],
}

try:
    resolve_church_identity_references(
        "{CID.Link.Giving.Offering}",
        ambiguous,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "ambiguous" in str(error)
else:
    raise AssertionError(
        "Ambiguous Type + Name silently selected one saved link."
    )

ambiguous_tokens = {
    candidate["token"]
    for candidate in church_identity_reference_candidates(
        ambiguous
    )
}

assert (
    "{CID.Link.Giving.Offering}"
    not in ambiguous_tokens
)


# Empty scalar fields still fail explicitly.
empty_phone = dict(identity)
empty_phone["phone"] = ""

try:
    resolve_church_identity_references(
        "{CID.Phone}",
        empty_phone,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "has no value" in str(error)
else:
    raise AssertionError(
        "Empty Church Identity reference became a silent blank."
    )


# Address line numbers remain one-based and must exist.
for invalid in (
    "{CID.Address.0}",
    "{CID.Address.3}",
):
    try:
        resolve_church_identity_references(
            invalid,
            identity,
        )
    except HtmlSceneChurchIdentityReferenceError:
        pass
    else:
        raise AssertionError(
            f"Invalid address reference was accepted: {invalid}"
        )


# Unknown CID references remain errors.
try:
    resolve_church_identity_references(
        "{CID.SomethingElse}",
        identity,
    )
except HtmlSceneChurchIdentityReferenceError as error:
    assert "Unsupported Church Identity reference" in str(error)
else:
    raise AssertionError(
        "Unknown Church Identity reference was accepted."
    )


print(
    "CRS HTML Church Identity reference contract tests passed."
)
