# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""G7: illustrative projects on an education site (PRAYOGA_SITE=edu). Closed to everyone but site admins; open only
those the user's groups allow (chosen by the group admins, logged), while nothing else closes them - a student in an
open class still has them hidden; teachers grant only from the class's group's subset. Unchanged on a "both" site."""
import pytest

from test_dft_examples import dft_examples  # noqa: F401  (fixture: the hBN DFT illustrative project)


def _ids(client, h):
    return [e["id"] for e in client.get("/api/examples", headers=h).json()]


@pytest.fixture
def edu(client, login, admin, env, dft_examples):  # noqa: F811
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("gita", "tina", "rita", "sam", "bea")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    A = client.post("/api/admin/groups", headers=admin, json={"name": "Group A"}).json()["id"]
    B = client.post("/api/admin/groups", headers=admin, json={"name": "Group B"}).json()["id"]
    for n in ("gita", "tina", "rita"):
        client.post(f"/api/groups/{A}/members", headers=admin, json={"who": f"{n}@example.org"})
    client.post(f"/api/groups/{B}/members", headers=admin, json={"who": "bea@example.org"})
    client.patch(f"/api/groups/{A}/members/{ids['gita']}", headers=admin, json={"group_admin": True})
    client.patch(f"/api/groups/{B}/members/{ids['bea']}", headers=admin, json={"group_admin": True})
    client.patch(f"/api/admin/users/{ids['tina']}", headers=admin, json={"teacher": True, "group_id": A})
    k = client.post("/api/classes", headers=hs["tina"], json={"title": "Nano"}).json()
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "open"})
    client.post("/api/classes/join", headers=hs["sam"], json={"code": k["join_code"]})
    client.post(f"/api/classes/{k['id']}/requests/{ids['sam']}/approve", headers=hs["tina"])
    hs["admin"] = admin
    return hs, ids, A, B, k["id"]


def test_both_site_unchanged(client, edu):
    hs, ids, A, B, k = edu
    assert "grantable_examples" not in client.get(f"/api/classes/{k}", headers=hs["tina"]).json()      # any
    assert client.get("/api/me", headers=hs["sam"]).json()["examples_group_allowed"] == []
    assert "dft-hbn" in _ids(client, hs["rita"])                            # "both": open by plan, as before
    assert "dft-hbn" not in _ids(client, hs["sam"])                         # the class block, as before


def test_edu_site(client, edu, env):
    hs, ids, A, B, k = edu
    env(PRAYOGA_SITE="edu")
    rita, sam, gita = hs["rita"], hs["sam"], hs["gita"]
    # closed by default; site admins are never blocked
    assert _ids(client, rita) == [] and client.get("/api/examples/dft-hbn", headers=rita).status_code == 404
    me = client.get("/api/me", headers=rita).json()
    assert me["examples_hidden"] and me["examples_block"] == ["site"] and me["examples_granted"] == []
    assert "dft-hbn" in _ids(client, hs["admin"])
    # the group admin chooses the group's subset (logged); another group's admin cannot
    rows = client.get(f"/api/groups/{A}/examples", headers=gita).json()
    assert {r["id"]: r["allowed"] for r in rows}["dft-hbn"] is False
    assert client.put(f"/api/groups/{A}/examples", headers=gita, json={"allowed": ["nope"]}).status_code == 422
    assert client.put(f"/api/groups/{A}/examples", headers=hs["bea"], json={"allowed": ["dft-hbn"]}).status_code == 404
    rows = client.put(f"/api/groups/{A}/examples", headers=gita, json={"allowed": ["dft-hbn"]}).json()
    assert {r["id"]: r["allowed"] for r in rows}["dft-hbn"] is True
    log = [a for a in client.get("/api/admin/audit", headers=gita).json() if a["action"] == "group.examples"]
    assert log[0]["detail"] == {"added": ["dft-hbn"], "removed": []} and log[0]["group_id"] == A
    # a member of the group: open; Bea's group allows nothing
    assert _ids(client, rita) == ["dft-hbn"] and client.get("/api/examples/dft-hbn", headers=rita).status_code == 200
    assert client.get("/api/me", headers=rita).json()["examples_granted"] == ["dft-hbn"]
    assert _ids(client, hs["bea"]) == []
    # a student in an open class (a student-only member of A): still hidden until a grant; /me says what the
    # group allows as well, for the note to give both reasons (18 Dec)
    me = client.get("/api/me", headers=sam).json()
    assert _ids(client, sam) == [] and me["examples_block"] == ["site", "class"]
    assert me["examples_group_allowed"] == ["dft-hbn"]
    assert client.get(f"/api/classes/{k}", headers=hs["tina"]).json()["grantable_examples"] == ["dft-hbn"]
    g = client.post(f"/api/classes/{k}/grants", headers=hs["tina"],
                    json={"user_id": ids["sam"], "example_id": "dft-hbn", "reason": "for the project"})
    assert g.status_code == 201, g.text
    assert _ids(client, sam) == ["dft-hbn"]
    # teachers grant only from the class's group's subset
    client.put(f"/api/groups/{A}/examples", headers=gita, json={"allowed": []})
    client.delete(f"/api/grants/{g.json()['id']}", headers=hs["tina"])
    r = client.post(f"/api/classes/{k}/grants", headers=hs["tina"],
                    json={"user_id": ids["sam"], "example_id": "dft-hbn", "reason": "again"})
    assert r.status_code == 403 and "group allows" in r.json()["detail"]
    assert client.get(f"/api/classes/{k}", headers=hs["tina"]).json()["grantable_examples"] == []   # the dialog: none
    assert _ids(client, rita) == []                                         # taken away again
    # a site admin grants any, outside a class's subset
    assert client.post(f"/api/admin/users/{ids['rita']}/grants", headers=hs["admin"],
                       json={"example_id": "dft-hbn", "reason": "a demo"}).status_code == 201
    assert _ids(client, rita) == ["dft-hbn"]
