# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""One approval (Sundeep, 19 Dec 2026), with PRAYOGA_REQUIRE_APPROVAL=true as on the live site: someone who signs up
with a group's e-mail domain waits for that group's admin, and the group admin's approval of the join also approves
the account (audited "approved by <group admin> for <group>"; a notice). An account in no group still waits for a
site admin; a group admin cannot approve it by other means; declining leaves the account waiting."""


def test_one_approval_by_the_group_admin(client, login, admin, env):
    env(PRAYOGA_REQUIRE_APPROVAL="true")
    g = client.post("/api/admin/groups", headers=admin, json={"name": "CNQT Lab", "kind": "lab",
                                                              "email_domains": ["cnqt.example.org"]}).json()["id"]
    gail = login("gail@cnqt.example.org", "Gail")              # waits like everyone; a site admin approves her ...
    gid = client.get("/api/me", headers=gail).json()["id"]
    client.patch(f"/api/admin/users/{gid}", headers=admin, json={"status": "active"})
    client.post(f"/api/groups/{g}/members/{gid}/approve", headers=admin)
    assert client.patch(f"/api/groups/{g}/members/{gid}", headers=admin, json={"group_admin": True}).status_code == 200
    # ... Xavier signs up with the group's domain: account and membership both wait
    xavier = login("xavier@cnqt.example.org", "Xavier")
    me = client.get("/api/me", headers=xavier).json()
    assert me["status"] == "pending"
    row = next(m for m in client.get(f"/api/groups/{g}/members", headers=gail).json() if m["user_id"] == me["id"])
    assert row["status"] == "pending" and row["account_pending"] is True and row["joined_by"] == "domain"
    # the group admin approves the join: the account is approved too
    r = client.post(f"/api/groups/{g}/members/{me['id']}/approve", headers=gail)
    assert r.status_code == 200 and r.json()["status"] == "active" and r.json()["account_pending"] is False
    assert client.get("/api/me", headers=xavier).json()["status"] == "active"
    p = client.post("/api/projects", headers=xavier, json={"product": "properties", "name": "first"})
    assert p.status_code == 201, p.text                                     # he can work
    log = [a for a in client.get("/api/admin/audit?limit=100", headers=admin).json() if a["action"] == "account.approved"]
    assert log and log[0]["detail"]["text"] == "approved by Gail for CNQT Lab" and log[0]["group_id"] == g
    notes = client.get("/api/me/notifications", headers=xavier).json()
    notes = notes.get("items", notes) if isinstance(notes, dict) else notes
    assert any(n["title"] == "Your account is active" for n in notes)
    # declining a join leaves the account waiting
    yann = login("yann@cnqt.example.org", "Yann")
    yid = client.get("/api/me", headers=yann).json()["id"]
    assert client.post(f"/api/groups/{g}/members/{yid}/decline", headers=gail).status_code == 200
    assert client.get("/api/me", headers=yann).json()["status"] == "pending"
    # no group: a site admin approves; the group admin cannot
    olga = login("olga@elsewhere.example.org", "Olga")
    oid = client.get("/api/me", headers=olga).json()["id"]
    assert client.get(f"/api/admin/users/{oid}", headers=gail).status_code in (403, 404)
    assert client.patch(f"/api/admin/users/{oid}", headers=gail, json={"status": "active"}).status_code in (403, 404)
    assert client.get("/api/me", headers=olga).json()["status"] == "pending"
    assert client.patch(f"/api/admin/users/{oid}", headers=admin, json={"status": "active"}).status_code == 200
    assert client.get("/api/me", headers=olga).json()["status"] == "active"
