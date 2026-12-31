# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum Transport (Spin-Valley Qubits) and QTetris left PRAYOGA on 23 Nov 2026 (own repositories). What a database
from before keeps working: their projects and calculations are listed and open (the web says the module is not in this
version), nothing new can be started, and their limits leave plans, users' overrides and open access requests."""
import logging

from prayoga_server import db as D
from prayoga_server.entitlements import REGISTRY, effective_limits, seed_plans
from prayoga_server.models import AccessRequest, Job, Plan, Project, User
from prayoga_server.products import JOB_KINDS, PRODUCTS, RETIRED_PRODUCTS, load_products

OLD_LIMITS = {"transport.enabled": True, "transport.max_grid_points": 40_000, "tetris.enabled": True,
              "tetris.level2": True}


def _me(client, h):
    return client.get("/api/me", headers=h).json()


def test_the_modules_are_gone():
    load_products()
    assert set(RETIRED_PRODUCTS) == {"transport", "tetris"}
    assert not set(RETIRED_PRODUCTS) & set(PRODUCTS)
    assert not [k for k in JOB_KINDS if k.split(".")[0] in RETIRED_PRODUCTS]
    assert not [k for k in REGISTRY if k.split(".")[0] in RETIRED_PRODUCTS]


def test_old_projects_and_jobs_still_open(client, alice):
    uid = _me(client, alice)["id"]
    s = D.session_factory()()
    try:
        p = Project(owner_id=uid, product="transport", name="MoS2 quantum dot", settings={"transport": {"tab": "mos2"}})
        s.add(p)
        s.flush()
        j = Job(owner_id=uid, project_id=p.id, product="transport", kind="transport.compute", params={},
                status="succeeded", result={"mode": "energy"})
        s.add(j)
        s.commit()
        pid, jid = p.id, j.id
    finally:
        s.close()
    listed = client.get("/api/projects", headers=alice).json()
    assert [x["product"] for x in listed if x["id"] == pid] == ["transport"]
    detail = client.get(f"/api/projects/{pid}", headers=alice)
    assert detail.status_code == 200 and [x["kind"] for x in detail.json()["jobs"]] == ["transport.compute"]
    assert client.get(f"/api/jobs/{jid}", headers=alice).json()["result"] == {"mode": "energy"}
    assert any(x["id"] == jid for x in client.get("/api/jobs", headers=alice).json())
    # nothing new: no project, no job of these modules
    r = client.post("/api/projects", headers=alice, json={"product": "transport", "name": "new"})
    assert r.status_code == 422
    r = client.post("/api/jobs", headers=alice, json={"kind": "transport.compute", "project_id": pid, "params": {}})
    assert r.status_code in (404, 422)
    # the project can still be renamed and deleted
    assert client.patch(f"/api/projects/{pid}", headers=alice, json={"name": "old dot"}).status_code == 200
    assert client.delete(f"/api/projects/{pid}", headers=alice).status_code in (200, 204)
    # the modules' API routes are gone
    assert client.get("/api/transport/forms", headers=alice).status_code == 404
    assert client.get("/api/tetris/session", headers=alice).status_code in (404, 405)


def test_plans_and_overrides_lose_the_old_limits(client, alice, admin, caplog):
    uid = _me(client, alice)["id"]
    s = D.session_factory()()
    try:
        base = s.query(Plan).filter(Plan.key == "base").one()
        base.limits = {**base.limits, **OLD_LIMITS}
        u = s.get(User, uid)
        u.overrides = {"tetris.level3": True, "skfitter.max_ls_starts": 12}
        s.add(AccessRequest(user_id=uid, limit_key="transport.t1sim", requested_value="true", message="T1"))
        s.add(AccessRequest(user_id=uid, limit_key="skfitter.differential_evolution", requested_value=None, message="DE"))
        s.commit()
        # reading was already tolerant: the old keys are simply not limits
        lim = effective_limits(base.limits, u.overrides)
        assert not [k for k in lim if k.split(".")[0] in RETIRED_PRODUCTS]
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="prayoga.upgrade"):
            seed_plans(s)
        upgrade = [r.getMessage() for r in caplog.records if r.name == "prayoga.upgrade"]
        req = s.query(AccessRequest).filter(AccessRequest.limit_key == "transport.t1sim").one()
        # one line per removed entry: plan or user, the key and its old value
        assert upgrade == [
            "retired module: removed tetris.enabled from plan 'base' (value True)",
            "retired module: removed tetris.level2 from plan 'base' (value True)",
            "retired module: removed transport.enabled from plan 'base' (value True)",
            "retired module: removed transport.max_grid_points from plan 'base' (value 40000)",
            f"retired module: removed tetris.level3 from the overrides of user {uid} (value True)",
            f"retired module: rejected access request {req.id} of user {uid} for transport.t1sim",
        ]
        # users by id only: no e-mail address in the log
        email = s.get(User, uid).email
        assert email and not [m for m in upgrade if email in m or "@" in m]
        # once: a second start finds nothing left
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="prayoga.upgrade"):
            seed_plans(s)
        assert not [r for r in caplog.records if r.name == "prayoga.upgrade"]
        s.expire_all()
        base = s.query(Plan).filter(Plan.key == "base").one()
        assert not [k for k in base.limits if k.split(".")[0] in RETIRED_PRODUCTS]
        assert s.get(User, uid).overrides == {"skfitter.max_ls_starts": 12}
        reqs = {r.limit_key: r for r in s.query(AccessRequest).filter(AccessRequest.user_id == uid).all()}
        assert reqs["transport.t1sim"].status == "rejected"
        assert "not in this version" in reqs["transport.t1sim"].decision_note
        assert reqs["skfitter.differential_evolution"].status == "open"
    finally:
        s.close()
    # the admin page edits the plan again (it accepts only the registry's keys)
    r = client.patch("/api/admin/plans/base", headers=admin, json={"limits": {"storage.max_projects": 21}})
    assert r.status_code == 200, r.text
    assert "transport.enabled" not in r.json()["limits"]
    assert client.get("/api/me", headers=alice).status_code == 200
