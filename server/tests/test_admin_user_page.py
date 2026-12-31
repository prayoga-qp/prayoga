# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C8: the admin's page of one user - their projects (own and shared, with the people besides the
owner), their jobs (running first) and the audit entries about them (their own actions, admins' changes to the
account, admins' views of their projects, members of their projects). Admins only."""
from conftest import upload


def test_projects_jobs_and_activity_of_a_user(client, login, admin):
    alice, bob = login("alice@example.org", "Alice"), login("bob@example.org", "Bob")
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in (("alice", alice), ("bob", bob))}
    mine = client.post("/api/projects", headers=alice, json={"product": "demo", "name": "Alice's"}).json()["id"]
    upload(client, alice, mine, name="a.bin", data=b"x" * 100)
    theirs = client.post("/api/projects", headers=bob, json={"product": "demo", "name": "Bob's"}).json()["id"]
    client.post(f"/api/projects/{theirs}/members", headers=bob, json={"who": "alice@example.org", "role": "editor"})
    client.post(f"/api/me/invitations/{theirs}/accept", headers=alice)
    job = client.post("/api/jobs", headers=alice, json={"kind": "demo.compute", "project_id": mine,
                                                         "params": {"nx": 3, "ny": 3}}).json()
    assert job["status"] == "succeeded"
    client.get(f"/api/projects/{mine}", headers=admin)                       # an admin's view: logged
    client.patch(f"/api/admin/users/{ids['alice']}", headers=admin, json={"set_overrides": {"storage.max_files": 7}})

    base = f"/api/admin/users/{ids['alice']}"
    for h in (alice, bob):
        for tail in ("/projects", "/jobs", "/activity"):
            assert client.get(base + tail, headers=h).status_code == 403
    assert client.get("/api/admin/users/999999/jobs", headers=admin).status_code == 404

    rows = {r["id"]: r for r in client.get(base + "/projects", headers=admin).json()}
    assert rows[mine]["relation"] == "owner" and rows[mine]["files"] >= 2 and rows[mine]["bytes"] > 100   # + results
    assert rows[mine]["others"] == 0 and rows[mine]["owner_name"] == "Alice"
    assert rows[theirs]["relation"] == "editor" and rows[theirs]["owner_name"] == "Bob" and rows[theirs]["others"] == 1

    jobs = client.get(base + "/jobs", headers=admin).json()
    assert [(j["id"], j["project_name"]) for j in jobs] == [(job["id"], "Alice's")]

    acts = client.get(base + "/activity", headers=admin).json()
    by = {(a["action"], a["target"]) for a in acts}
    assert ("admin.view", f"project:{mine}") in by                          # the admin's look at her project
    assert ("admin.user_updated", str(ids["alice"])) in by                  # the admin's change to her account
    assert ("project.invitation_accepted", theirs) in by                    # her own action
    assert ("project.member_invited", theirs) in by                         # Bob invited her (detail user = her)
    assert ("job.submitted", job["id"]) in by
    assert all(a["actor"] in ("Alice", "Bob", "Admin", None) for a in acts)
    assert [a["id"] for a in acts] == sorted((a["id"] for a in acts), reverse=True)
