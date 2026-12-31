#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The extra fields of the PRAYOGA registration form (Keycloak "user profile"), in one place.

    Organization(s) affiliated with   free text, required
    Country                           drop-down list (deploy/keycloak/countries.tsv, ISO 3166), required
    I'm joining as a student          tick box, optional: ticked at registration, the illustrative projects are closed
                                      for the account until an admin opens them
    I want to teach with PRAYOGA      tick box, optional: ticked at registration, the PRAYOGA server files a request
                                      for the Teacher permission for an admin to decide (classes)

Keycloak shows them on the registration page and in "Password and sign-in" (account console), asks existing
users once at their next login, and puts them into the login token (claims "organization" and "country"), from
which the PRAYOGA server copies them to its user list (Admin -> Users); "student" and "teach" count only at the account's
first login.

    python3 deploy/keycloak/user_profile.py merge < current.json > new.json   # a realm's profile + the fields
    python3 deploy/keycloak/user_profile.py mappers                           # token mappers, one JSON per line
    python3 deploy/keycloak/user_profile.py realm-json deploy/keycloak/prayoga-realm.json   # new installations

A running server is updated with deploy/keycloak-profile.sh (which uses the first two). To change a field (e.g.
make it optional), edit FIELDS below and run that script again. Only the Python standard library is used.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLAIMS = ("organization", "country", "student", "teach")  # user attribute = token claim
MULTIVALUED = ("student", "teach")                        # tick boxes: the ticked option(s) as a list


def countries() -> list:
    """Country names for the drop-down (English, ISO 3166 list; sorted)."""
    import unicodedata
    rows = [line.split("\t") for line in (HERE / "countries.tsv").read_text(encoding="utf-8").splitlines() if line]
    names = [name.strip() for _code, name in rows]
    plain = lambda n: unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()   # noqa: E731
    return sorted(names, key=plain)                      # Åland Islands with the A's


def fields() -> list:
    """The attributes, in Keycloak's user-profile format."""
    everyone = {"view": ["admin", "user"], "edit": ["admin", "user"]}
    return [
        {"name": "organization", "displayName": "Organization(s) affiliated with",
         "validations": {"length": {"min": 2, "max": 255}},
         "annotations": {"inputHelperTextAfter": "Several? Separate them with a semicolon, "
                                                 "e.g. IIT Bombay; QMD Hub"},
         "required": {"roles": ["user"]}, "permissions": everyone, "multivalued": False},
        {"name": "country", "displayName": "Country",
         "validations": {"options": {"options": countries()}},
         "annotations": {"inputType": "select"},
         "required": {"roles": ["user"]}, "permissions": everyone, "multivalued": False},
        {"name": "student", "displayName": "I'm joining PRAYOGA as a student in a course",
         "validations": {"options": {"options": ["yes"]}},
         "annotations": {"inputType": "multiselect-checkboxes", "inputOptionLabels": {"yes": "Yes"},
                         "inputHelperTextAfter": "The illustrative projects (worked examples) stay closed for your "
                                                 "account until an administrator opens them."},
         "permissions": everyone, "multivalued": True},
        {"name": "teach", "displayName": "I want to teach with PRAYOGA (needs admin approval)",
         "validations": {"options": {"options": ["yes"]}},
         "annotations": {"inputType": "multiselect-checkboxes", "inputOptionLabels": {"yes": "Yes"},
                         "inputHelperTextAfter": "An administrator decides; you can also ask later under "
                                                 "Request access."},
         "permissions": everyone, "multivalued": True},
    ]


def merge(config: dict) -> dict:
    """``config`` (a realm's user profile) with the fields added or replaced, after lastName."""
    attrs = [a for a in config.get("attributes", []) if a.get("name") not in CLAIMS]
    at = next((i + 1 for i, a in enumerate(attrs) if a.get("name") == "lastName"), len(attrs))
    config = dict(config, attributes=attrs[:at] + fields() + attrs[at:])
    return config


def mappers() -> list:
    """Protocol mappers of the web client (prayoga-web; prayog-web before the rename): each attribute as a claim of the same name in the tokens."""
    return [{"name": f"{c} claim", "protocol": "openid-connect", "protocolMapper": "oidc-usermodel-attribute-mapper",
             "config": {"user.attribute": c, "claim.name": c, "jsonType.label": "String",
                        **({"multivalued": "true"} if c in MULTIVALUED else {}),
                        "id.token.claim": "true", "access.token.claim": "true", "userinfo.token.claim": "true",
                        "introspection.token.claim": "true"}} for c in CLAIMS]


# Keycloak's own default profile (26.x), the starting point for a new realm
DEFAULT_PROFILE = {
    "attributes": [
        {"name": "username", "displayName": "${username}",
         "validations": {"length": {"min": 3, "max": 255}, "username-prohibited-characters": {},
                         "up-username-not-idn-homograph": {}},
         "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}, "multivalued": False},
        {"name": "email", "displayName": "${email}", "validations": {"email": {}, "length": {"max": 255}},
         "required": {"roles": ["user"]},
         "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}, "multivalued": False},
        {"name": "firstName", "displayName": "${firstName}",
         "validations": {"length": {"max": 255}, "person-name-prohibited-characters": {}},
         "required": {"roles": ["user"]},
         "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}, "multivalued": False},
        {"name": "lastName", "displayName": "${lastName}",
         "validations": {"length": {"max": 255}, "person-name-prohibited-characters": {}},
         "required": {"roles": ["user"]},
         "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}, "multivalued": False},
    ],
    "groups": [{"name": "user-metadata", "displayHeader": "User metadata",
                "displayDescription": "Attributes, which refer to user metadata"}],
}


def realm_json(path: Path) -> None:
    """Put the profile and the mappers into a realm file (used when Keycloak first creates the realm)."""
    realm = json.loads(path.read_text(encoding="utf-8"))
    profile = merge(DEFAULT_PROFILE)
    realm.setdefault("components", {})["org.keycloak.userprofile.UserProfileProvider"] = [
        {"providerId": "declarative-user-profile", "subComponents": {},
         "config": {"kc.user.profile.config": [json.dumps(profile, ensure_ascii=False)]}}]
    for client in realm.get("clients", []):
        if client.get("clientId") in ("prayoga-web", "prayog-web"):     # COMPAT(prayog): realms from before the rename
            keep = [m for m in client.get("protocolMappers", []) if m.get("name") not in {x["name"] for x in mappers()}]
            client["protocolMappers"] = keep + mappers()
    path.write_text(json.dumps(realm, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv) -> int:
    if argv[:1] == ["merge"]:
        json.dump(merge(json.load(sys.stdin)), sys.stdout, ensure_ascii=False)
    elif argv[:1] == ["mappers"]:
        for m in mappers():
            print(json.dumps(m))
    elif argv[:1] == ["realm-json"] and len(argv) == 2:
        realm_json(Path(argv[1]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
