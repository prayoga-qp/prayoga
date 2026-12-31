# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""G8: plans per group. A group's admins set its members' values of Base / Advanced within the ceiling a site admin
sets; a user in several groups gets the most generous, each capped; a site admin's per-user overrides win; users
without a group keep the site's values; usage counts against the pool of the group whose values apply (an assignment
copy's work against the class's group), and a site admin may cap the pool; Advanced resources for a class by a
group's admin when the ceiling allows; every change logged; My plan & usage names the group."""
import pytest

from conftest import upload

CPU = "platform.cpu_hours_per_month"
STORAGE = "storage.max_total_mb"


def _limits(client, h):
    return client.get("/api/me", headers=h).json()["limits"]


@pytest.fixture
def groups(client, login, admin):
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("gita", "rita", "mona", "solo", "bea", "tina", "sam")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    A = client.post("/api/admin/groups", headers=admin, json={"name": "Group A"}).json()["id"]
    B = client.post("/api/admin/groups", headers=admin, json={"name": "Group B"}).json()["id"]
    for g, names in ((A, ("gita", "rita", "mona", "tina")), (B, ("bea", "mona", "sam"))):
        for n in names:
            client.post(f"/api/groups/{g}/members", headers=admin, json={"who": f"{n}@example.org"})
    client.patch(f"/api/groups/{A}/members/{ids['gita']}", headers=admin, json={"group_admin": True})
    client.patch(f"/api/groups/{B}/members/{ids['bea']}", headers=admin, json={"group_admin": True})
    hs["admin"] = admin
    return hs, ids, A, B


def test_values_ceiling_and_most_generous(client, groups):
    hs, ids, A, B = groups
    gita, admin = hs["gita"], hs["admin"]
    site = _limits(client, hs["solo"])
    assert _limits(client, hs["rita"])[CPU] == site[CPU]                     # nothing set: the site's values
    me = client.get("/api/me", headers=hs["rita"]).json()
    assert me["plan_group"]["name"] == "Group A" and me["plan_group"]["own_values"] is False
    assert client.get("/api/me", headers=hs["solo"]).json()["plan_group"] is None
    # lower: always; higher: only within the ceiling
    v = client.put(f"/api/groups/{A}/plans", headers=gita, json={"plans": {"base": {CPU: 5}}}).json()
    row = next(x for x in v["plans"]["base"]["limits"] if x["key"] == CPU)
    assert (row["site"], row["group"], row["cap"]) == (site[CPU], 5, site[CPU])
    assert _limits(client, hs["rita"])[CPU] == 5
    r = client.put(f"/api/groups/{A}/plans", headers=gita, json={"plans": {"base": {CPU: site[CPU] + 30}}})
    assert r.status_code == 422 and "ask a site admin to raise the cap" in r.json()["detail"]
    assert client.put(f"/api/groups/{A}/plans", headers=gita, json={"plans": {"base": {"dft.max_atoms": 1}}}).status_code == 422
    assert client.patch(f"/api/admin/groups/{A}", headers=gita, json={"plan_ceiling": {"limits": {CPU: 99}}}).status_code == 403
    assert client.patch(f"/api/admin/groups/{A}", headers=admin, json={"plan_ceiling": {"limits": {"x.y": 1}}}).status_code == 422
    assert client.patch(f"/api/admin/groups/{A}", headers=admin, json={"plan_ceiling": {"limits": {CPU: 40}}}).status_code == 200
    client.put(f"/api/groups/{A}/plans", headers=gita, json={"plans": {"base": {CPU: 30}}})
    assert _limits(client, hs["rita"])[CPU] == 30
    assert client.get("/api/me", headers=hs["rita"]).json()["plan_group"]["own_values"] is True
    # Group B: more storage, less compute -> Mona (in both) gets A's (compared on compute first)
    client.patch(f"/api/admin/groups/{B}", headers=admin, json={"plan_ceiling": {"limits": {STORAGE: 99999}}})
    client.put(f"/api/groups/{B}/plans", headers=hs["bea"], json={"plans": {"base": {STORAGE: 9000, CPU: 2}}})
    mona = _limits(client, hs["mona"])
    assert (mona[CPU], mona[STORAGE]) == (30, site[STORAGE])
    assert client.get("/api/me", headers=hs["mona"]).json()["plan_group"]["name"] == "Group A"
    # a ceiling lowered later caps the group's value; a ceiling never takes a plan below the site's own value
    client.patch(f"/api/admin/groups/{A}", headers=admin, json={"plan_ceiling": {"limits": {CPU: 12}}})
    assert _limits(client, hs["rita"])[CPU] == 12
    adv = next(x for x in client.get(f"/api/groups/{A}/plans", headers=gita).json()["plans"]["advanced"]["limits"]
               if x["key"] == CPU)
    assert adv["cap"] == adv["site"] > 12
    # a site admin's override for one user wins
    client.patch(f"/api/admin/users/{ids['rita']}", headers=admin, json={"set_overrides": {CPU: 3}})
    assert _limits(client, hs["rita"])[CPU] == 3
    # logged with the group; B's admin cannot touch A's
    log = [a for a in client.get("/api/admin/audit?limit=500", headers=gita).json() if a["action"] == "group.plans"]
    assert log and log[0]["detail"]["now"] == {"base": {CPU: 30}}
    assert client.put(f"/api/groups/{A}/plans", headers=hs["bea"], json={"plans": {}}).status_code == 404


def test_site_admin_raises_the_cap_with_the_values(client, groups):
    """Sundeep, 18 Dec: a site admin sets the caps on the Plans tab, in the same save as the values ("Raise the cap
    to 20 too"); a group admin cannot."""
    hs, ids, A, B = groups
    admin, gita = hs["admin"], hs["gita"]
    site = _limits(client, hs["solo"])[CPU]
    r = client.put(f"/api/groups/{A}/plans", headers=admin, json={"plans": {"base": {CPU: site + 20}}})
    assert r.status_code == 422 and "raise the cap with it" in r.json()["detail"]
    assert client.put(f"/api/groups/{A}/plans", headers=gita,
                      json={"plans": {}, "caps": {CPU: site + 20}}).status_code == 403
    v = client.put(f"/api/groups/{A}/plans", headers=admin,
                   json={"plans": {"base": {CPU: site + 20}}, "caps": {CPU: site + 20}}).json()
    row = next(x for x in v["plans"]["base"]["limits"] if x["key"] == CPU)
    assert (row["group"], row["cap"]) == (site + 20, site + 20) and v["ceiling"]["limits"] == {CPU: site + 20}
    assert _limits(client, hs["rita"])[CPU] == site + 20
    # the caps alone (the pool and the Advanced switch are kept); logged as a change of the group
    client.patch(f"/api/admin/groups/{A}", headers=admin, json={"plan_ceiling": {"limits": {CPU: site + 20},
                                                                                "pool": {"jobs_per_day": 7}}})
    v = client.put(f"/api/groups/{A}/plans", headers=admin,
                   json={"plans": {"base": {CPU: site + 20}}, "caps": {CPU: site + 25}}).json()
    assert v["ceiling"]["limits"] == {CPU: site + 25} and v["ceiling"]["pool"] == {"jobs_per_day": 7}
    log = [a for a in client.get("/api/admin/audit?limit=500", headers=admin).json() if a["action"] == "group.changed"]
    assert log[0]["detail"]["plan_ceiling"]["limits"] == {CPU: site + 25}


def test_the_pool(client, groups):
    hs, ids, A, B = groups
    admin = hs["admin"]
    client.patch(f"/api/admin/groups/{A}", headers=admin, json={"plan_ceiling": {"pool": {"jobs_per_day": 2, "storage_mb": 1}}})
    p = client.post("/api/projects", headers=hs["rita"], json={"product": "demo", "name": "p"}).json()["id"]
    for _ in range(2):
        assert client.post("/api/jobs", headers=hs["rita"], json={"kind": "demo.compute", "project_id": p,
                                                                   "params": {"nx": 4, "ny": 4}}).status_code == 201
    r = client.post("/api/jobs", headers=hs["tina"], json={"kind": "demo.compute", "params": {"nx": 4, "ny": 4}})
    assert r.status_code == 403 and r.json()["limit"] == "group.jobs_per_day" and "Group A" in r.json()["detail"]
    assert client.post("/api/jobs", headers=hs["solo"], json={"kind": "demo.compute", "params": {"nx": 4, "ny": 4}}).status_code == 201
    big = upload(client, hs["rita"], p, name="big.bin", data=b"x" * 1_200_000)
    assert big.status_code == 403 and big.json()["limit"] == "group.storage_mb"
    pool = client.get(f"/api/groups/{A}/plans", headers=hs["gita"]).json()["pool"]
    assert pool["caps"] == {"jobs_per_day": 2, "storage_mb": 1.0} and pool["usage"]["jobs_per_day"] == 2
    assert client.get("/api/me", headers=hs["rita"]).json()["plan_group"]["pool"]["usage"]["jobs_per_day"] == 2


def test_assignment_copies_count_against_the_class_group(client, groups):
    """Sam (a member of B only) works in a copy of A's class: the work counts against A's pool, not B's."""
    from prayoga_server import group_plans as GP
    from prayoga_server.db import session_factory
    from prayoga_server.models import Assignment, Job, Project, SchoolClass, User
    hs, ids, A, B = groups
    with session_factory()() as s:
        k = SchoolClass(owner_id=ids["tina"], title="Nano", group_id=A, status="open")
        s.add(k)
        s.flush()
        a = Assignment(class_id=k.id, title="Bands", status="open")
        s.add(a)
        s.flush()
        copy = Project(owner_id=ids["sam"], product="demo", name="copy", assignment_id=a.id)
        own = Project(owner_id=ids["sam"], product="demo", name="own")
        s.add_all([copy, own])
        s.flush()
        s.add_all([Job(owner_id=ids["sam"], project_id=copy.id, product="demo", kind="demo.compute", params={},
                       status="succeeded", cpu_seconds=3600),
                   Job(owner_id=ids["sam"], project_id=own.id, product="demo", kind="demo.compute", params={},
                       status="succeeded", cpu_seconds=7200)])
        s.commit()
        assert GP.pool_usage(s, A)["cpu_hours_month"] == 1.0
        assert GP.pool_usage(s, B)["cpu_hours_month"] == 2.0
        sam = s.get(User, ids["sam"])
        assert GP.charged_group(s, sam, s.get(Project, copy.id)) == A and GP.charged_group(s, sam) == B


def test_advanced_resources_for_a_class(client, groups):
    hs, ids, A, B = groups
    admin, gita = hs["admin"], hs["gita"]
    client.patch(f"/api/admin/users/{ids['tina']}", headers=admin, json={"teacher": True, "group_id": A})
    k = client.post("/api/classes", headers=hs["tina"], json={"title": "Nano"}).json()["id"]
    assert client.patch(f"/api/admin/classes/{k}", headers=gita, json={"advanced": True}).status_code == 403
    client.patch(f"/api/admin/groups/{A}", headers=admin, json={"plan_ceiling": {"advanced_classes": True}})
    assert client.patch(f"/api/admin/classes/{k}", headers=gita, json={"advanced": True}).json()["advanced"] is True
    assert client.patch(f"/api/admin/classes/{k}", headers=hs["bea"], json={"advanced": False}).status_code == 404
    v = client.get(f"/api/groups/{A}/plans", headers=gita).json()
    assert v["ceiling"]["advanced_classes"] is True
