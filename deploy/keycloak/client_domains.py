# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The web client's addresses for every name the site is served under (used by deploy/keycloak-domains.sh).

    MAIN=new.example.org ALSO="old.example.org" python3 deploy/keycloak/client_domains.py < client.json > new.json

Reads the client (Keycloak's JSON) on stdin and writes it back with rootUrl = https://MAIN and redirectUris,
webOrigins and the post-logout redirect URIs = MAIN and each name of ALSO (space-separated); other fields unchanged.
"""
import json
import os
import sys


def names(main: str, also: str) -> list:
    out = []
    for n in [main, *also.split()]:
        n = n.strip().rstrip("/")
        n = n[len("https://"):] if n.startswith("https://") else n
        if n and n not in out:
            out.append(n)
    return out


def with_domains(client: dict, main: str, also: str = "") -> dict:
    hosts = names(main, also)
    if not hosts:
        raise SystemExit("no domain given (MAIN)")
    c = dict(client)
    c["rootUrl"] = f"https://{hosts[0]}"
    c["redirectUris"] = [f"https://{h}/*" for h in hosts]
    c["webOrigins"] = [f"https://{h}" for h in hosts]
    attrs = dict(c.get("attributes") or {})
    attrs["post.logout.redirect.uris"] = "##".join(f"https://{h}/*" for h in hosts)
    c["attributes"] = attrs
    return c


if __name__ == "__main__":
    json.dump(with_domains(json.load(sys.stdin), os.environ.get("MAIN", ""), os.environ.get("ALSO", "")), sys.stdout,
              indent=2)
