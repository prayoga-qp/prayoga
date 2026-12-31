# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
def uid_of(client, h):
    return client.get("/api/me", headers=h).json()["id"]


def test_admin_only(client, alice):
    for path in ("/api/admin/users", "/api/admin/plans", "/api/admin/access-requests", "/api/admin/jobs",
                 "/api/admin/usage.csv", "/api/admin/audit"):
        assert client.get(path, headers=alice).status_code == 403, path


def test_change_plan_and_overrides(client, alice, admin):
    uid = uid_of(client, alice)
    r = client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    assert r.status_code == 200 and r.json()["limits"]["skfitter.differential_evolution"] is True
    me = client.get("/api/me", headers=alice).json()
    assert me["plan"] == "advanced" and me["limits"]["storage.max_projects"] == 20
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "base"})
    r = client.patch(f"/api/admin/users/{uid}", headers=admin,
                     json={"set_overrides": {"skfitter.differential_evolution": True, "skfitter.max_ls_starts": "16"}})
    lim = r.json()["limits"]
    assert lim["skfitter.differential_evolution"] is True and lim["skfitter.max_ls_starts"] == 16
    assert lim["storage.max_projects"] == 3                       # rest still from the Base plan
    r = client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"skfitter.max_ls_starts": None}})
    assert r.json()["overrides"] == {"skfitter.differential_evolution": True}
    assert client.patch(f"/api/admin/users/{uid}", headers=admin,
                        json={"set_overrides": {"skfitter.max_ls_starts": "lots"}}).status_code == 422
    assert client.patch(f"/api/admin/users/{uid}", headers=admin,
                        json={"set_overrides": {"no.such": 1}}).status_code == 422
    assert client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "gold"}).status_code == 404
    r = client.patch(f"/api/admin/users/{uid}", headers=admin, json={"overrides": {}})
    assert r.json()["overrides"] == {}


def test_admin_cannot_lock_themselves_out(client, admin):
    me = uid_of(client, admin)
    assert client.patch(f"/api/admin/users/{me}", headers=admin, json={"role": "user"}).status_code == 422
    assert client.patch(f"/api/admin/users/{me}", headers=admin, json={"status": "disabled"}).status_code == 422


def test_user_list_with_usage_and_search(client, alice, admin, login):
    for h in (alice, login("bob@example.org", "Bob")):          # accounts are created on first use
        client.get("/api/me", headers=h)
    rows = client.get("/api/admin/users", headers=admin).json()
    assert {r["email"] for r in rows} == {"alice@example.org", "bob@example.org", "admin@example.org"}
    assert "usage" in rows[0]
    assert [r["email"] for r in client.get("/api/admin/users?q=bob", headers=admin).json()] == ["bob@example.org"]


def test_plans_crud(client, admin):
    plans = client.get("/api/admin/plans", headers=admin).json()
    assert [p["key"] for p in plans] == ["base", "advanced"]
    r = client.post("/api/admin/plans", headers=admin,
                    json={"key": "lab", "name": "Lab group", "limits": {"storage.max_projects": 10}})
    assert r.status_code == 201
    assert r.json()["limits"]["storage.max_projects"] == 10
    assert r.json()["limits"]["skfitter.max_ls_starts"] == 8          # copied from Base
    r = client.patch("/api/admin/plans/lab", headers=admin, json={"limits": {"skfitter.differential_evolution": True}})
    assert r.json()["limits"]["skfitter.differential_evolution"] is True
    assert client.patch("/api/admin/plans/lab", headers=admin, json={"limits": {"x.y": 1}}).status_code == 422
    assert client.post("/api/admin/plans", headers=admin, json={"key": "lab", "name": "again"}).status_code == 409
    assert client.delete("/api/admin/plans/base", headers=admin).status_code == 422
    assert client.delete("/api/admin/plans/lab", headers=admin).json()["ok"] is True


def test_plan_change_applies_to_its_users(client, alice, admin):
    client.patch("/api/admin/plans/base", headers=admin, json={"limits": {"storage.max_projects": 4}})
    assert client.get("/api/me", headers=alice).json()["limits"]["storage.max_projects"] == 4


def test_access_request_flow(client, alice, admin):
    r = client.post("/api/me/access-requests", headers=alice,
                    json={"limit_key": "skfitter.differential_evolution", "message": "Need a global search for MoS2"})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.post("/api/me/access-requests", headers=alice,
                       json={"limit_key": "skfitter.differential_evolution"}).status_code == 409
    assert client.post("/api/me/access-requests", headers=alice, json={"limit_key": "bogus"}).status_code == 422
    pending = client.get("/api/admin/access-requests", headers=admin).json()
    assert [p["id"] for p in pending] == [rid] and pending[0]["user_email"] == "alice@example.org"
    r = client.post(f"/api/admin/access-requests/{rid}", headers=admin, json={"approve": True, "note": "OK for 3 months"})
    assert r.json()["status"] == "approved"
    me = client.get("/api/me", headers=alice).json()
    assert me["limits"]["skfitter.differential_evolution"] is True and me["unread_notifications"] == 1
    assert client.post(f"/api/admin/access-requests/{rid}", headers=admin, json={"approve": False}).status_code == 409
    notes = client.get("/api/me/notifications", headers=alice).json()
    assert "approved" in notes[0]["title"]
    client.post("/api/me/notifications/read", headers=alice)
    assert client.get("/api/me", headers=alice).json()["unread_notifications"] == 0


def test_access_request_for_a_number(client, alice, admin):
    rid = client.post("/api/me/access-requests", headers=alice,
                      json={"limit_key": "storage.max_projects", "requested_value": "6"}).json()["id"]
    client.post(f"/api/admin/access-requests/{rid}", headers=admin, json={"approve": True})
    assert client.get("/api/me", headers=alice).json()["limits"]["storage.max_projects"] == 6
    rid = client.post("/api/me/access-requests", headers=alice,
                      json={"limit_key": "storage.max_files"}).json()["id"]
    assert client.post(f"/api/admin/access-requests/{rid}", headers=admin, json={"approve": True}).status_code == 422
    r = client.post(f"/api/admin/access-requests/{rid}", headers=admin, json={"approve": False, "note": "no"})
    assert r.json()["status"] == "rejected"


def test_usage_csv_and_audit(client, alice, admin):
    client.post("/api/projects", headers=alice, json={"product": "demo", "name": "p"})
    uid = uid_of(client, alice)
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    csv = client.get("/api/admin/usage.csv", headers=admin).text.splitlines()
    assert csv[0].startswith("user_id,email") and any("alice@example.org,Alice,advanced" in l for l in csv)
    actions = [a["action"] for a in client.get("/api/admin/audit", headers=admin).json()]
    assert "admin.user_updated" in actions and "project.created" in actions


def test_admin_cancels_any_job(client, alice, admin):
    from prayoga_server.api import jobs as jobs_api
    jobs_api.set_dispatcher(lambda job: None)
    try:
        jid = client.post("/api/jobs", headers=alice, json={"kind": "demo.compute",
                                                           "params": {"nx": 5, "ny": 5}}).json()["id"]
    finally:
        jobs_api.set_dispatcher(None)
    assert [j["id"] for j in client.get("/api/admin/jobs", headers=admin).json()] == [jid]
    assert client.post(f"/api/admin/jobs/{jid}/cancel", headers=admin).json()["status"] == "cancelled"


def test_registry(client, alice):
    reg = client.get("/api/registry", headers=alice).json()
    keys = {l["key"] for l in reg["limits"]}
    assert "skfitter.differential_evolution" in keys
    assert {"key": "skfitter.fit", "product": "skfitter", "label": next(k["label"] for k in reg["job_kinds"]
                                                                         if k["key"] == "skfitter.fit")} in reg["job_kinds"]
    assert not [k for k in reg["job_kinds"] if k["product"] in ("transport", "tetris")]     # left PRAYOGA (23 Nov)
    assert not [p for p in reg["products"] if p["key"] in ("transport", "tetris")]


def test_admin_sees_and_finds_registration_fields(client, admin):
    t = client.post("/api/auth/dev-login", json={"email": "ravi@example.org", "name": "Ravi",
                                                 "organization": "IIT Bombay", "country": "India"}).json()["access_token"]
    client.get("/api/me", headers={"Authorization": f"Bearer {t}"})
    found = client.get("/api/admin/users", params={"q": "bombay"}, headers=admin).json()
    rows = found if isinstance(found, list) else found.get("users", found.get("items", []))
    assert [(u["email"], u["organization"], u["country"]) for u in rows] == [("ravi@example.org", "IIT Bombay", "India")]
    csv_text = client.get("/api/admin/usage.csv", headers=admin).text
    assert csv_text.splitlines()[0].endswith(",organization,country") and "IIT Bombay,India" in csv_text
