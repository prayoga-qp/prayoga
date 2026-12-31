# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C2b: sharing a project - invite an active account by e-mail or name, accept / decline, roles,
remove, leave, hand over; the notices and the audit log; what the project list and the project say about the role."""
import pytest

from conftest import upload


@pytest.fixture
def people(client, login):
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("alice", "bob", "carol", "dave")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    pid = client.post("/api/projects", headers=hs["alice"], json={"product": "properties", "name": "MoS2"}).json()["id"]
    return hs, ids, pid


def _notices(client, h):
    return [n["title"] for n in client.get("/api/me/notifications", headers=h).json()]


def test_invite_accept_and_roles(client, people):
    hs, ids, pid = people
    url = f"/api/projects/{pid}/members"
    assert client.post(url, headers=hs["alice"], json={"who": "nobody@example.org"}).status_code == 404
    assert client.post(url, headers=hs["alice"], json={"who": "Bob", "role": "owner"}).status_code == 422
    r = client.post(url, headers=hs["alice"], json={"who": "BOB@example.org", "role": "editor"})
    assert r.status_code == 201 and r.json()["status"] == "invited" and r.json()["role"] == "editor"
    assert client.post(url, headers=hs["alice"], json={"who": "bob@example.org"}).status_code == 409
    assert client.post(url, headers=hs["alice"], json={"who": "alice@example.org"}).status_code == 409
    assert client.post(url, headers=hs["alice"], json={"who": "Carol"}).status_code == 201         # by name, viewer
    # invited: no access yet; the invitation is listed and noticed
    assert client.get(f"/api/projects/{pid}", headers=hs["bob"]).status_code == 404
    inv = client.get("/api/me/invitations", headers=hs["bob"]).json()
    assert [(i["project_id"], i["role"], i["invited_by"]) for i in inv] == [(pid, "editor", "Alice")]
    assert any("invited you to the project “MoS2” as editor" in t for t in _notices(client, hs["bob"]))
    assert client.post(f"/api/me/invitations/{pid}/accept", headers=hs["dave"]).status_code == 404
    assert client.post(f"/api/me/invitations/{pid}/accept", headers=hs["bob"]).status_code == 200
    assert client.post(f"/api/me/invitations/{pid}/accept", headers=hs["bob"]).status_code == 404   # once
    assert client.post(f"/api/me/invitations/{pid}/decline", headers=hs["carol"]).status_code == 200
    assert any("Bob joined" in t for t in _notices(client, hs["alice"]))
    assert any("Carol declined" in t for t in _notices(client, hs["alice"]))
    # Bob: an editor now
    p = client.get(f"/api/projects/{pid}", headers=hs["bob"]).json()
    assert p["my_role"] == "editor" and p["can"]["run"] and not p["can"]["manage_members"]
    listed = {x["id"]: x for x in client.get("/api/projects", headers=hs["bob"]).json()}
    assert listed[pid]["my_role"] == "editor" and listed[pid]["owner_name"] == "Alice"
    assert client.get("/api/projects", headers=hs["alice"]).json()[0]["my_role"] == "owner"
    # members: everyone sees names, the owner also the addresses; only the owner invites
    seen = client.get(url, headers=hs["bob"]).json()
    assert [(m["name"], m["role"], m["status"]) for m in seen] == [("Alice", "owner", "active"),
                                                                    ("Bob", "editor", "active")]
    assert "email" not in seen[0] and client.get(url, headers=hs["alice"]).json()[1]["email"] == "bob@example.org"
    assert client.post(url, headers=hs["bob"], json={"who": "dave@example.org"}).status_code == 403
    assert client.post(url, headers=hs["dave"], json={"who": "dave@example.org"}).status_code == 404
    # role change, then removal
    assert client.patch(f"{url}/{ids['bob']}", headers=hs["alice"], json={"role": "viewer"}).json()["role"] == "viewer"
    assert client.get(f"/api/projects/{pid}", headers=hs["bob"]).json()["can"]["run"] is False
    assert any("now viewer" in t for t in _notices(client, hs["bob"]))
    assert client.patch(f"{url}/{ids['alice']}", headers=hs["alice"], json={"role": "viewer"}).status_code == 404
    assert client.delete(f"{url}/{ids['bob']}", headers=hs["alice"]).status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=hs["bob"]).status_code == 404


def test_invited_by_an_ambiguous_name_or_an_inactive_account(client, people, login, env):
    hs, ids, pid = people
    login("other@example.org", "Bob")                    # a second "Bob"
    client.get("/api/me", headers=login("other@example.org", "Bob"))
    r = client.post(f"/api/projects/{pid}/members", headers=hs["alice"], json={"who": "Bob"})
    assert r.status_code == 409 and "e-mail" in r.json()["detail"]
    from prayoga_server.db import session_factory
    from prayoga_server.models import User
    with session_factory()() as s:
        s.get(User, ids["dave"]).status = "pending"
        s.commit()
    assert client.post(f"/api/projects/{pid}/members", headers=hs["alice"],
                       json={"who": "dave@example.org"}).status_code == 404


def test_leave_and_hand_over(client, people):
    hs, ids, pid = people
    url = f"/api/projects/{pid}/members"
    for who, role in (("bob", "editor"), ("carol", "viewer")):
        client.post(url, headers=hs["alice"], json={"who": f"{who}@example.org", "role": role})
        client.post(f"/api/me/invitations/{pid}/accept", headers=hs[who])
    f = upload(client, hs["bob"], pid, name="b.json", data=b"{}").json()["id"]       # Bob's file stays his
    assert client.delete(f"{url}/{ids['carol']}", headers=hs["carol"]).status_code == 200           # Carol leaves
    assert any("Carol left" in t for t in _notices(client, hs["alice"]))
    assert client.delete(f"{url}/{ids['alice']}", headers=hs["alice"]).status_code == 409          # owner: no
    assert client.post(f"/api/projects/{pid}/transfer", headers=hs["bob"], json={"user_id": ids["bob"]}).status_code == 403
    assert client.post(f"/api/projects/{pid}/transfer", headers=hs["alice"],
                       json={"user_id": ids["carol"]}).status_code == 404                           # not a member
    r = client.post(f"/api/projects/{pid}/transfer", headers=hs["alice"], json={"user_id": ids["bob"]})
    assert r.status_code == 200 and r.json()["owner_id"] == ids["bob"]
    assert client.get(f"/api/projects/{pid}", headers=hs["bob"]).json()["my_role"] == "owner"
    assert client.get(f"/api/projects/{pid}", headers=hs["alice"]).json()["my_role"] == "editor"
    assert client.delete(f"/api/projects/{pid}", headers=hs["alice"]).status_code == 403
    assert client.get(f"/api/files/{f}", headers=hs["alice"]).status_code == 200
    assert any("handed the project “MoS2” over to you" in t for t in _notices(client, hs["bob"]))
    assert client.delete(f"/api/projects/{pid}", headers=hs["bob"]).status_code == 200
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, ProjectMember
    with session_factory()() as s:
        assert s.query(ProjectMember).filter_by(project_id=pid).count() == 0                       # cascade
        acts = {a.action for a in s.query(AuditLog).filter_by(target=pid)}
    assert {"project.member_invited", "project.invitation_accepted", "project.member_left",
            "project.transferred"} <= acts
