# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C2c: admins clean up a user's projects and files from the admin pages (the project routes give them
read-only access): list a user's projects, delete a file or a project (not while a job of it runs), each with a
notice to the owner and an audit entry with the reason; only admins."""
from conftest import upload


def test_admin_deletes_a_users_file_and_project(client, alice, admin, login):
    me = client.get("/api/me", headers=alice).json()["id"]
    pid = client.post("/api/projects", headers=alice, json={"product": "properties", "name": "Old"}).json()["id"]
    f1 = upload(client, alice, pid, name="a.json", data=b"{}").json()["id"]
    f2 = upload(client, alice, pid, name="b.json", data=b"{}" * 10).json()["id"]
    bob = login("bob@example.org", "Bob")
    client.get("/api/me", headers=bob)
    for h in (alice, bob):
        assert client.get(f"/api/admin/users/{me}/projects", headers=h).status_code == 403
        assert client.delete(f"/api/admin/projects/{pid}", headers=h).status_code == 403
    rows = client.get(f"/api/admin/users/{me}/projects", headers=admin).json()
    assert [(r["id"], r["files"], r["bytes"], r["members"]) for r in rows] == [(pid, 2, 22, 0)]
    assert client.delete(f"/api/projects/{pid}", headers=admin).status_code == 404        # not through project routes
    r = client.request("DELETE", f"/api/admin/files/{f1}", headers=admin, json={"reason": "too large"})
    assert r.status_code == 200 and client.get(f"/api/files/{f1}", headers=alice).status_code == 404
    assert client.delete(f"/api/admin/files/{f1}", headers=admin).status_code == 404
    # a running job blocks the project's deletion
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog, Job, Notification
    with session_factory()() as s:
        j = Job(owner_id=me, project_id=pid, kind="demo.compute", product="demo", params={}, status="running")
        s.add(j)
        s.commit()
        jid = j.id
    assert client.delete(f"/api/admin/projects/{pid}", headers=admin).status_code == 409
    with session_factory()() as s:
        s.get(Job, jid).status = "cancelled"
        s.commit()
    r = client.request("DELETE", f"/api/admin/projects/{pid}", headers=admin, json={"reason": "account closed"})
    assert r.status_code == 200 and r.json()["deleted_files"] == 1
    assert client.get(f"/api/projects/{pid}", headers=alice).status_code == 404
    assert client.get(f"/api/files/{f2}", headers=alice).status_code == 404
    titles = [n["title"] for n in client.get("/api/me/notifications", headers=alice).json()]
    assert "An administrator deleted your project “Old”" in titles and "An administrator deleted your file “a.json”" in titles
    with session_factory()() as s:
        acts = {(a.action, a.target): a.detail for a in s.query(AuditLog).filter(AuditLog.action.like("admin.%"))}
        assert s.query(Notification).filter_by(user_id=me, kind="admin_cleanup").count() == 2
    assert acts[("admin.project_deleted", pid)] == {"owner": me, "name": "Old", "files": 1, "reason": "account closed"}
    assert acts[("admin.file_deleted", f1)]["reason"] == "too large"
