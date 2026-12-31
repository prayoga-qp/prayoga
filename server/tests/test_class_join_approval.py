# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""One approval for a class (Sundeep, 19 Dec 2026), with PRAYOGA_REQUIRE_APPROVAL=true: an account waiting for
approval may ask to join a class with its code; the teacher's or a TA's approval approves the account too - a
student-only member of the class's group, the Base plan, illustrative projects closed for the account; audited
"approved by <teacher/TA> for <class>"; the notice "Your account is active". Declining leaves it waiting; an account
that joins nothing still waits for a site admin. Also the trail of a student's copy and submission
(Classes › <class> › <assignment>)."""
from conftest import one_group


def test_class_approval_approves_the_account(client, login, admin, env):
    env(PRAYOGA_REQUIRE_APPROVAL="true")
    g = one_group(client, admin)
    tina, tara = login("tina@example.org", "Tina"), login("tara@example.org", "Tara")
    for h in (tina, tara):
        uid = client.get("/api/me", headers=h).json()["id"]
        client.patch(f"/api/admin/users/{uid}", headers=admin, json={"status": "active"})
    tid = client.get("/api/me", headers=tina).json()["id"]
    client.patch(f"/api/admin/users/{tid}", headers=admin, json={"teacher": True})
    k = client.post("/api/classes", headers=tina, json={"title": "Nano"}).json()
    client.patch(f"/api/classes/{k['id']}", headers=tina, json={"status": "open"})
    client.post(f"/api/classes/{k['id']}/tas", headers=tina, json={"who": "tara@example.org"})
    sam, sue, olga = (login(f"{n}@example.org", n.title()) for n in ("sam", "sue", "olga"))
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in (("sam", sam), ("sue", sue), ("olga", olga))}
    assert client.get("/api/me", headers=sam).json()["status"] == "pending"
    for h in (sam, sue):                                          # a pending account may ask
        r = client.post("/api/classes/join", headers=h, json={"code": k["join_code"]})
        assert r.status_code == 201, r.text
    # the TA approves Sam: his account is approved with it
    assert client.post(f"/api/classes/{k['id']}/requests/{ids['sam']}/approve", headers=tara).status_code == 200
    me = client.get("/api/me", headers=sam).json()
    assert (me["status"], me["plan"]) == ("active", "base")
    members = {m["user_id"]: m for m in client.get(f"/api/groups/{g}/members", headers=admin).json()}
    assert members[ids["sam"]]["status"] == "active" and members[ids["sam"]]["student_only"] is True
    log = client.get("/api/admin/audit?limit=200", headers=admin).json()
    approved = [a for a in log if a["action"] == "account.approved"]
    assert approved[0]["detail"]["text"] == "approved by Tara for Nano" and approved[0]["group_id"] == g
    assert any(a["action"] == "user.examples_closed" and a["target"] == str(ids["sam"]) for a in log)
    notes = client.get("/api/me/notifications", headers=sam).json()
    notes = notes.get("items", notes) if isinstance(notes, dict) else notes
    assert any(n["title"] == "Your account is active" for n in notes)
    assert client.post("/api/projects", headers=sam, json={"product": "properties", "name": "x"}).status_code == 201
    # declined: still waiting; joined nothing: a site admin approves
    assert client.post(f"/api/classes/{k['id']}/requests/{ids['sue']}/decline", headers=tina).status_code == 200
    assert client.get("/api/me", headers=sue).json()["status"] == "pending"
    assert client.get("/api/me", headers=olga).json()["status"] == "pending"
    assert client.patch(f"/api/admin/users/{ids['olga']}", headers=admin, json={"status": "active"}).status_code == 200


def test_the_trail_of_a_copy_and_a_submission(client, login, admin):
    from conftest import upload
    one_group(client, admin)
    tina, sam = login("tina@example.org", "Tina"), login("sam@example.org", "Sam")
    tid, sid = (client.get("/api/me", headers=h).json()["id"] for h in (tina, sam))
    client.patch(f"/api/admin/users/{tid}", headers=admin, json={"teacher": True})
    k = client.post("/api/classes", headers=tina, json={"title": "Nano"}).json()
    client.patch(f"/api/classes/{k['id']}", headers=tina, json={"status": "open"})
    client.post("/api/classes/join", headers=sam, json={"code": k["join_code"]})
    client.post(f"/api/classes/{k['id']}/requests/{sid}/approve", headers=tina)
    p = client.post("/api/projects", headers=tina, json={"product": "properties", "name": "tpl"}).json()["id"]
    upload(client, tina, p, name="m.json", data=b"{}")
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=tina, json={"title": "Bands", "template_project_id": p}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=tina, json={"status": "open"})
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=sam).json()
    copy_id = copy.get("project_id") or copy.get("id") or copy.get("my_copy", {}).get("id")
    client.post(f"/api/assignments/{a['id']}/submit", headers=sam, json={"note": ""})
    snap = client.get(f"/api/assignments/{a['id']}", headers=sam).json()["my_submissions"][0]["project_id"]
    want = {"class_id": k["id"], "class_title": "Nano", "assignment_id": a["id"], "assignment_title": "Bands"}
    for h in (sam, tina):
        for pid in (copy_id, snap):
            assert client.get(f"/api/projects/{pid}", headers=h).json()["assignment_trail"] == want
    assert "assignment_trail" not in client.get(f"/api/projects/{p}", headers=tina).json()
