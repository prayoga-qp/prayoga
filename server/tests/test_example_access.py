# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Admin control of the illustrative projects: who may open each one (all users - the default - or a list of users)
and whether its projects run with the Advanced plan's per-job resources (default: no)."""
import glob
import os

from conftest import ROOT

# every illustrative project: the Materials (SKFitter) ones and the DFT ones
SPECS = glob.glob(os.path.join(ROOT, "examples", "*", "*", "example.json"))
N_EXAMPLES = len(SPECS)


def _for_some_plans(path: str) -> bool:
    import json
    with open(path, encoding="utf-8") as fh:
        return bool(json.load(fh).get("plans"))


# the ones a Base-plan user sees by default: all but those for some plans only (example.json "plans")
N_FOR_ALL = sum(1 for p in SPECS if not _for_some_plans(p))


def access_rows(client, admin):
    r = client.get("/api/admin/examples", headers=admin)
    assert r.status_code == 200, r.text
    return {row["id"]: row for row in r.json()}


def user_id(client, headers):
    return client.get("/api/me", headers=headers).json()["id"]


def test_defaults_everybody_no_advanced(client, alice, admin):
    rows = access_rows(client, admin)
    assert len(rows) == N_EXAMPLES and all(r["all_users"] and not r["advanced"] and r["users"] == [] for r in rows.values())
    assert rows["iron-magnetic"]["name"] == "Iron-Magnetic" and rows["iron-magnetic"]["projects"] == 0
    listed = client.get("/api/examples", headers=alice).json()
    assert len(listed) == N_FOR_ALL and not any(r["advanced"] for r in listed)
    assert client.get("/api/admin/examples", headers=alice).status_code == 403


def test_only_listed_users(client, alice, admin, login):
    bob = login("bob@example.org", "Bob")
    bob_id = user_id(client, bob)
    r = client.put("/api/admin/examples/hbn-valley", headers=admin, json={"all_users": False, "user_ids": [bob_id]})
    assert r.status_code == 200, r.text
    assert r.json()["users"] == [{"id": bob_id, "email": "bob@example.org", "name": "Bob", "status": "active"}]
    # alice no longer sees or opens it; bob and the admin do
    assert "hbn-valley" not in [e["id"] for e in client.get("/api/examples", headers=alice).json()]
    assert client.get("/api/examples/hbn-valley", headers=alice).status_code == 404
    assert client.post("/api/examples/hbn-valley/open", headers=alice).status_code == 404
    assert "hbn-valley" in [e["id"] for e in client.get("/api/examples", headers=bob).json()]
    assert client.post("/api/examples/hbn-valley/open", headers=bob).status_code == 200
    assert len(client.get("/api/examples", headers=admin).json()) == N_EXAMPLES
    assert access_rows(client, admin)["hbn-valley"]["projects"] == 1
    # the change is audited; unknown users and examples are refused
    log = client.get("/api/admin/audit", headers=admin).json()
    assert any(e["action"] == "example.access" and e["target"] == "hbn-valley" for e in log)
    assert client.put("/api/admin/examples/hbn-valley", headers=admin, json={"all_users": False, "user_ids": [9999]}).status_code == 422
    assert client.put("/api/admin/examples/nope", headers=admin, json={}).status_code == 404
    # back to all users
    client.put("/api/admin/examples/hbn-valley", headers=admin, json={"all_users": True, "user_ids": [bob_id]})
    assert client.get("/api/examples/hbn-valley", headers=alice).status_code == 200


def dft_and_setup(client, h, project):
    mem = project["settings"]["skfitter"]
    job = client.post("/api/jobs", headers=h, json={"kind": "skfitter.dft", "project_id": project["id"],
                                                    "params": {"dft": {"code": mem["code"], "files": mem["files"]},
                                                               "seed": mem["seed"]}}).json()
    assert job["status"] == "succeeded", job
    setup = client.post("/api/skfitter/setup", headers=h, json={"job_id": job["id"], "cfg": mem["cfg"],
                                                                "opts": {"method": "ls", "n_starts": 20}}).json()
    return job, setup


def test_advanced_resources_for_one_project(client, alice, admin):
    p = client.post("/api/examples/graphene-basic/open", headers=alice).json()
    detail = client.get(f"/api/projects/{p['id']}", headers=alice).json()
    assert "limits" not in detail and "advanced_resources" not in detail
    job, setup = dft_and_setup(client, alice, p)                   # Base plan: 900 s, 8 starts at most
    assert job["time_limit_s"] == 900 and job["queue"] == "normal"
    assert setup["limit"]["limit"] == "skfitter.max_ls_starts"

    client.put("/api/admin/examples/graphene-basic", headers=admin, json={"all_users": True, "advanced": True})
    assert [e["advanced"] for e in client.get("/api/examples", headers=alice).json() if e["id"] == "graphene-basic"] == [True]
    detail = client.get(f"/api/projects/{p['id']}", headers=alice).json()
    lim = detail["limits"]
    assert detail["advanced_resources"] is True
    assert lim["properties.geometric.enabled"] is True and lim["skfitter.max_ls_starts"] == 32
    assert lim["platform.job_time_limit_s"] == 14400 and lim["platform.queue"] == "high"
    assert lim["storage.max_projects"] == 3 and lim["platform.max_jobs_per_day"] == 20    # the account's own quotas
    job, setup = dft_and_setup(client, alice, p)
    assert job["time_limit_s"] == 14400 and job["queue"] == "high" and setup["limit"] is None
    # only this project: alice's own project and her plan are unchanged
    me = client.get("/api/me", headers=alice).json()
    assert me["plan"] == "base" and me["limits"]["properties.geometric.enabled"] is False
    own = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "mine"}).json()
    assert "limits" not in client.get(f"/api/projects/{own['id']}", headers=alice).json()
    # Advanced resources go with access: a user taken off the list loses them
    client.put("/api/admin/examples/graphene-basic", headers=admin,
               json={"all_users": False, "user_ids": [], "advanced": True})
    assert "limits" not in client.get(f"/api/projects/{p['id']}", headers=alice).json()


def test_switched_off_skfitter_stays_off(client, alice, admin):
    client.put("/api/admin/examples/graphene-basic", headers=admin, json={"all_users": True, "advanced": True})
    p = client.post("/api/examples/graphene-basic/open", headers=alice).json()
    uid = user_id(client, alice)
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"skfitter.enabled": False}})
    assert client.get(f"/api/projects/{p['id']}", headers=alice).json()["limits"]["skfitter.enabled"] is False


def test_example_marker_is_set_by_the_server_only(client, alice, admin):
    client.put("/api/admin/examples/platinum-soc", headers=admin, json={"all_users": True, "advanced": True})
    # a project cannot make itself an illustrative project (Advanced resources, not counted as a project)
    own = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "mine",
                                                             "settings": {"example": "platinum-soc"}}).json()
    assert "example" not in own["settings"]
    r = client.patch(f"/api/projects/{own['id']}", headers=alice, json={"settings": {"example": "platinum-soc", "x": 1}})
    assert r.json()["settings"] == {"x": 1}
    assert "limits" not in client.get(f"/api/projects/{own['id']}", headers=alice).json()
    # and an example project keeps its marker when the web saves its settings
    p = client.post("/api/examples/platinum-soc/open", headers=alice).json()
    r = client.patch(f"/api/projects/{p['id']}", headers=alice, json={"settings": {"skfitter": {"seed": "x"}}})
    assert r.json()["settings"]["example"] == "platinum-soc"
    assert client.get(f"/api/projects/{p['id']}", headers=alice).json()["advanced_resources"] is True
