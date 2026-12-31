# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A4: the illustrative-project block, grants, and teacher requests.

While a user is an active student of a class that is not closed, every illustrative project and every copy of one they
are a member of is hidden from them: the example routes answer 404 or an empty list, and so does every project / file
/ job route given the ids of their copies (a route walk like C5's, over every "object" route, with the ids of Sam's own
copies - Open as my project, Try this - and of a copy another user shared with him). Lists leave them out. Other members
are not affected, admins never blocked, a pending request does not block. A grant opens one example (and the user's
copies of it) in every class until withdrawn; closing the class or removing the student ends the block. Teacher
requests: Request access, the dev login's tick box (the Keycloak claim in production), the admin's decision."""
import datetime
import os
import shutil

import pytest

from conftest import one_group, upload
from test_access_routes import CLASSES, _requests, _routes
from test_auth import oidc  # noqa: F401  (fixture: Keycloak tokens)
from test_dft_examples import dft_examples  # noqa: F401  (fixture: the hBN DFT illustrative project)

NEGF_EX = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "examples",
                       "negf", "negf-zigzag-ribbon")


@pytest.fixture
def world(client, login, admin, dft_examples, tmp_path):  # noqa: F811
    """Sam has copies of two illustrative projects (hBN opened and tried; NEGF zigzag if present), an ordinary project,
    and a copy of hBN that Olga shared with him. Tina teaches an open class; Dave another. Not blocked yet."""
    from prayoga_server import examples as EX
    from prayoga_server.db import session_factory
    from prayoga_server.models import ProjectMember
    if os.path.isdir(NEGF_EX):
        shutil.copytree(NEGF_EX, tmp_path / "examples" / "negf" / "negf-zigzag-ribbon")
        EX._load.cache_clear()
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("tina", "dave", "tom", "sam", "sue", "olga")}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    hs["admin"] = admin
    one_group(client, admin)
    for t in ("tina", "dave"):
        client.patch(f"/api/admin/users/{ids[t]}", headers=admin, json={"teacher": True})
    sam = hs["sam"]
    hbn = client.post("/api/examples/dft-hbn/open", headers=sam).json()
    tried = client.post("/api/examples/dft-hbn/try/dos", headers=sam)
    assert tried.status_code == 201, tried.text
    copies = {"hbn": hbn["id"], "tried": tried.json()["id"]}
    if os.path.isdir(NEGF_EX):
        copies["negf"] = client.post("/api/examples/negf-zigzag-ribbon/open", headers=sam).json()["id"]
    own = client.post("/api/projects", headers=sam, json={"product": "properties", "name": "My own"}).json()["id"]
    upload(client, sam, own, name="mine.json", data=b"{}")
    olga = client.post("/api/examples/dft-hbn/open", headers=hs["olga"]).json()["id"]
    with session_factory()() as s:
        s.add(ProjectMember(project_id=olga, user_id=ids["sam"], role="viewer", added_by=ids["olga"]))
        s.commit()
    copies["shared"] = olga
    worlds = []
    for name, pid in copies.items():
        p = client.get(f"/api/projects/{pid}", headers=sam).json()
        w = {"project": pid}
        if p["files"]:
            w["file"] = p["files"][0]["id"]
        if p["jobs"]:
            w["job"] = p["jobs"][0]["id"]
        worlds.append(w)
    classes = {}
    for t in ("tina", "dave"):
        k = client.post("/api/classes", headers=hs[t], json={"title": f"{t.title()}'s class"}).json()
        client.patch(f"/api/classes/{k['id']}", headers=hs[t], json={"status": "open"})
        classes[t] = k
    return hs, ids, copies, own, worlds, classes


def _join(client, hs, ids, k, who, teacher):
    assert client.post("/api/classes/join", headers=hs[who], json={"code": k["join_code"]}).status_code == 201
    assert client.post(f"/api/classes/{k['id']}/requests/{ids[who]}/approve", headers=hs[teacher]).status_code == 200


def _seen(client, h, copies):
    """What of the illustrative projects ``h`` sees: (example ids listed, copy names reachable, copies in lists)."""
    listed = sorted(e["id"] for e in client.get("/api/examples", headers=h).json())
    reach = sorted(n for n, pid in copies.items() if client.get(f"/api/projects/{pid}", headers=h).status_code == 200)
    in_list = {p["id"] for p in client.get("/api/projects", headers=h).json()}
    return listed, reach, sorted(n for n, pid in copies.items() if pid in in_list)


def test_the_block_hides_examples_and_copies_on_every_route(client, app, world):
    hs, ids, copies, own, worlds, classes = world
    sam = hs["sam"]
    every = sorted(copies)
    examples = sorted(e["id"] for e in client.get("/api/examples", headers=sam).json())
    assert "dft-hbn" in examples and _seen(client, sam, copies) == (examples, every, every)
    objects = [(key, path, m, r) for key, path, m, r in _routes(app) if CLASSES.get(key) == "object"]
    before = set()
    for key, path, m, r in objects:                     # what Sam reaches with his copies' ids before the block
        if m == "GET":
            for k in range(len(worlds)):
                url, query, body = _requests(path, r, worlds, k)
                if client.get("/api" + url, headers=sam, params=query).status_code < 300:
                    before.add(key)
    # a request alone does not block
    assert client.post("/api/classes/join", headers=sam, json={"code": classes["tina"]["join_code"]}).status_code == 201
    assert client.get("/api/me", headers=sam).json()["examples_hidden"] is False
    assert client.post(f"/api/classes/{classes['tina']['id']}/requests/{ids['sam']}/approve",
                       headers=hs["tina"]).status_code == 200
    me = client.get("/api/me", headers=sam).json()
    assert me["examples_hidden"] is True and me["examples_granted"] == []
    assert _seen(client, sam, copies) == ([], [], [])
    assert own in {p["id"] for p in client.get("/api/projects", headers=sam).json()}      # his own project stays
    assert client.get("/api/examples/dft-hbn", headers=sam).status_code == 404
    assert client.post("/api/examples/dft-hbn/open", headers=sam).status_code == 404
    assert client.post("/api/examples/dft-hbn/try/dos", headers=sam).status_code == 404
    job_ids = {w["job"] for w in worlds if "job" in w}
    assert not job_ids & {j["id"] for j in client.get("/api/jobs", headers=sam).json()}
    # the walk: every object route with the ids of his copies - never a 2xx, never a 5xx
    leaks, errors = [], []
    for key, path, m, r in objects:
        for k in range(len(worlds)):
            url, query, body = _requests(path, r, worlds, k)
            res = client.request(m, "/api" + url, headers=sam, params=query, json=body)
            if res.status_code < 300:
                leaks.append((key, url, res.status_code, res.text[:150]))
            elif res.status_code >= 500:
                errors.append((key, url, res.status_code, res.text[:150]))
    assert not leaks, leaks
    assert not errors, errors
    assert len(before) >= 10 and {"GET /projects/{project_id}", "GET /files/{file_id}/download",
                                  "GET /jobs/{job_id}"} <= before
    # the lists (self routes) name none of them
    hidden = set(copies.values()) | job_ids | {w["file"] for w in worlds if "file" in w}
    for key, path, m, r in _routes(app):
        if CLASSES.get(key) == "self" and m == "GET" and "{" not in path:
            text = client.get("/api" + path, headers=sam).text
            assert not [h for h in hidden if h in text], key
    # nothing was deleted; Olga (the shared copy's owner) and the admin are not affected
    assert client.get(f"/api/projects/{copies['shared']}", headers=hs["olga"]).status_code == 200
    assert "dft-hbn" in {e["id"] for e in client.get("/api/examples", headers=hs["olga"]).json()}
    assert client.get(f"/api/projects/{copies['hbn']}", headers=hs["admin"]).status_code == 200
    # the class closes: everything is back, unchanged, and Sam is told
    client.patch(f"/api/classes/{classes['tina']['id']}", headers=hs["tina"], json={"status": "closed"})
    assert _seen(client, sam, copies) == (examples, every, every)
    assert any(n["title"] == "Illustrative projects are back" for n in client.get("/api/me/notifications", headers=sam).json())
    for key in before:                                   # and every GET that worked before works again
        path, r = next((p, r) for k, p, m, r in objects if k == key and m == "GET")
        assert any(client.get("/api" + _requests(path, r, worlds, k)[0], headers=sam,
                              params=_requests(path, r, worlds, k)[1]).status_code < 300
                   for k in range(len(worlds))), key


def test_grants_open_one_example_in_every_class_until_withdrawn(client, world):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, copies, own, worlds, classes = world
    sam, tina, dave = hs["sam"], classes["tina"], classes["dave"]
    _join(client, hs, ids, tina, "sam", "tina")
    _join(client, hs, ids, dave, "sam", "dave")
    # Tom: TA in Tina's class, student in Dave's - blocked (TA elsewhere does not help)
    client.post(f"/api/classes/{tina['id']}/tas", headers=hs["tina"], json={"who": "tom@example.org"})
    _join(client, hs, ids, dave, "tom", "dave")
    assert client.get("/api/examples", headers=hs["tom"]).json() == []
    # the rules of granting
    url = f"/api/classes/{tina['id']}/grants"
    body = {"user_id": ids["sam"], "example_id": "dft-hbn", "reason": "for his project on 2D gaps"}
    assert client.post(url, headers=hs["tom"], json=body).status_code == 403                 # a TA does not grant
    assert client.post(url, headers=hs["dave"], json=body).status_code == 404                # not his class
    assert client.post(url, headers=hs["tina"], json={**body, "reason": "x"}).status_code == 422
    assert client.post(url, headers=hs["tina"], json={**body, "user_id": ids["olga"]}).status_code == 404
    assert client.post(url, headers=hs["tina"], json={**body, "example_id": "nope"}).status_code == 404
    g = client.post(url, headers=hs["tina"], json=body)
    assert g.status_code == 201, g.text
    g = g.json()
    assert g["in_force"] and g["class_title"] == "Tina's class" and g["granted_by"] == "Tina"
    assert client.post(url, headers=hs["tina"], json=body).status_code == 409
    tg = client.post(url, headers=hs["admin"], json={**body, "user_id": ids["tom"], "reason": "TA prep"})
    assert tg.status_code == 201
    # Sam: hBN and his copies of it are back, in both classes; NEGF stays hidden
    listed, reach, in_list = _seen(client, sam, copies)
    assert listed == ["dft-hbn"] and reach == in_list == sorted(n for n in copies if n != "negf")
    assert client.get("/api/me", headers=sam).json()["examples_granted"] == ["dft-hbn"]
    assert [e["id"] for e in client.get("/api/examples", headers=hs["tom"]).json()] == ["dft-hbn"]
    # closing Tina's class: Dave's still blocks, the grant still holds
    client.patch(f"/api/classes/{tina['id']}", headers=hs["tina"], json={"status": "closed"})
    assert _seen(client, sam, copies)[0] == ["dft-hbn"]
    # the lists of grants: the class page, the admin's user page; withdrawing
    assert [x["id"] for x in client.get(url, headers=hs["tom"]).json()] == [tg.json()["id"], g["id"]]
    assert client.get(f"/api/admin/users/{ids['sam']}/grants", headers=hs["admin"]).json()[0]["reason"] == body["reason"]
    assert client.get(f"/api/admin/users/{ids['sam']}/grants", headers=sam).status_code == 403
    assert client.delete(f"/api/grants/{g['id']}", headers=hs["tom"]).status_code == 403   # staff, not its maker
    assert client.delete(f"/api/grants/{g['id']}", headers=hs["dave"]).status_code == 404
    w = client.delete(f"/api/grants/{g['id']}", headers=hs["tina"])
    assert w.status_code == 200 and w.json()["withdrawn_by"] == "Tina" and not w.json()["in_force"]
    assert client.delete(f"/api/grants/{g['id']}", headers=hs["tina"]).status_code == 409
    assert _seen(client, sam, copies) == ([], [], [])
    assert client.get(f"/api/admin/users/{ids['sam']}/grants", headers=hs["admin"]).json()[0]["in_force"] is False
    # removed from Dave's class: the block ends
    client.delete(f"/api/classes/{dave['id']}/members/{ids['sam']}", headers=hs["dave"])
    assert _seen(client, sam, copies)[1] == sorted(copies)
    with session_factory()() as s:
        acts = [a.action for a in s.query(AuditLog).filter(AuditLog.action.like("grant.%")).order_by(AuditLog.id)]
    assert acts == ["grant.made", "grant.made", "grant.withdrawn"]


def test_the_clean_up_keeps_hidden_copies(client, world):
    from prayoga_server.cleanup import run_cleanup
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile
    hs, ids, copies, own, worlds, classes = world
    _join(client, hs, ids, classes["tina"], "sam", "tina")
    with session_factory()() as s:
        hbn = s.query(StoredFile).filter_by(project_id=copies["hbn"]).count()
    assert hbn
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    run_cleanup(now=now + datetime.timedelta(days=4000), notify=lambda *a, **k: True)
    with session_factory()() as s:
        assert s.query(StoredFile).filter_by(project_id=copies["hbn"]).count() == hbn       # hidden: kept
        assert s.query(StoredFile).filter_by(project_id=own).count() == 0                  # his own project: retention
        assert s.query(StoredFile).filter_by(project_id=copies["shared"]).count() == 0     # Olga's copy: hers


def test_teacher_requests(client, login, admin, env):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AccessRequest
    h = login("ann@example.org", "Ann")
    assert client.post("/api/me/access-requests", headers=h, json={"limit_key": "role.teacher"}).status_code == 422
    r = client.post("/api/me/access-requests", headers=h,
                    json={"limit_key": "role.teacher", "message": "Nanoelectronics, spring term"})
    assert r.status_code == 201 and r.json()["limit_key"] == "role.teacher"
    assert client.post("/api/me/access-requests", headers=h,
                       json={"limit_key": "role.teacher", "message": "again"}).status_code == 409
    rows = client.get("/api/admin/access-requests", headers=admin).json()
    req = next(x for x in rows if x["limit_key"] == "role.teacher")
    assert req["message"] == "Nanoelectronics, spring term" and req["group_id"] is None
    # G3: the role lives in a group - with none on the site yet, approving says so; with one, it goes there
    d = client.post(f"/api/admin/access-requests/{req['id']}", headers=admin, json={"approve": True})
    assert d.status_code == 422 and "no groups yet" in d.json()["detail"]
    gid = one_group(client, admin)
    d = client.post(f"/api/admin/access-requests/{req['id']}", headers=admin, json={"approve": True, "note": "welcome"})
    assert d.status_code == 200 and d.json()["status"] == "approved" and d.json()["group_id"] == gid
    me = client.get("/api/me", headers=h).json()
    assert me["is_teacher"] is True and [(g["id"], g["teacher"]) for g in me["groups"]] == [(gid, True)]
    assert client.get("/api/me/notifications", headers=h).json()[0]["title"].startswith("Your request to teach was approved")
    assert client.post("/api/me/access-requests", headers=h,
                       json={"limit_key": "role.teacher", "message": "more"}).status_code == 409
    # declined
    hb = login("ben@example.org", "Ben")
    rb = client.post("/api/me/access-requests", headers=hb, json={"limit_key": "role.teacher", "message": "labs"}).json()
    client.post(f"/api/admin/access-requests/{rb['id']}", headers=admin, json={"approve": False, "note": "not yet"})
    assert client.get("/api/me", headers=hb).json()["is_teacher"] is False
    # the registration tick box: the dev login (the Keycloak claim in production) files one request at first login
    t = client.post("/api/auth/dev-login", json={"email": "cat@example.org", "name": "Cat", "teach": True}).json()
    hc = {"Authorization": f"Bearer {t['access_token']}"}
    client.get("/api/me", headers=hc)
    client.get("/api/me", headers=hc)
    with session_factory()() as s:
        got = s.query(AccessRequest).filter_by(limit_key="role.teacher").all()
        cat = [x for x in got if x.user.email == "cat@example.org"]
        assert len(cat) == 1 and "when registering" in cat[0].message


def test_the_keycloak_tick_box(oidc):  # noqa: F811
    """The Keycloak field (a multivalued "teach" attribute, claim ["yes"]) files the request at the first login only."""
    c, token = oidc
    me = c.get("/api/me", headers=token(sub="kc-40", email="dee@example.org", teach=["yes"])).json()
    assert me["is_teacher"] is False
    reqs = c.get("/api/me/access-requests", headers=token(sub="kc-40", email="dee@example.org", teach=["yes"])).json()
    assert [r["limit_key"] for r in reqs] == ["role.teacher"]
    c.get("/api/me", headers=token(sub="kc-41", email="eve@example.org"))
    assert c.get("/api/me/access-requests", headers=token(sub="kc-41", email="eve@example.org")).json() == []
    import json as _json
    import subprocess
    import sys
    from conftest import ROOT
    up = os.path.join(ROOT, "deploy", "keycloak", "user_profile.py")
    lines = subprocess.run([sys.executable, up, "mappers"], capture_output=True, text=True, check=True).stdout
    teach = next(m for m in map(_json.loads, lines.splitlines()) if m["config"]["claim.name"] == "teach")
    assert teach["config"]["multivalued"] == "true"
    realm = open(os.path.join(ROOT, "deploy", "keycloak", "prayoga-realm.json"), encoding="utf-8").read()
    assert "I want to teach with PRAYOGA (needs admin approval)" in realm and "teach claim" in realm


# == the account switch (A5b): illustrative projects closed for an account, with or without a class ==================
def _no_way_in(client, app, h, worlds):
    """Every object route with the ids of the user's copies: neither a 2xx nor a 5xx (the C5-style walk)."""
    bad = []
    for key, path, m, r in _routes(app):
        if CLASSES.get(key) != "object":
            continue
        for k in range(len(worlds)):
            url, query, body = _requests(path, r, worlds, k)
            res = client.request(m, "/api" + url, headers=h, params=query, json=body)
            if res.status_code < 300 or res.status_code >= 500:
                bad.append((key, url, res.status_code, res.text[:120]))
    return bad


def test_the_account_switch_closes_illustrative_projects(client, app, world):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, copies, own, worlds, classes = world
    sam, admin = hs["sam"], hs["admin"]
    every = sorted(copies)
    examples = sorted(e["id"] for e in client.get("/api/examples", headers=sam).json())
    # an admin closes them (no class): everything hidden on every route, and Sam is told
    r = client.patch(f"/api/admin/users/{ids['sam']}", headers=admin, json={"examples_closed": True})
    assert r.status_code == 200 and r.json()["examples_closed"] is True
    me = client.get("/api/me", headers=sam).json()
    assert me["examples_hidden"] is True and me["examples_block"] == ["account"]
    assert _seen(client, sam, copies) == ([], [], [])
    assert not _no_way_in(client, app, sam, worlds)
    assert client.get("/api/me/notifications", headers=sam).json()[0]["title"] == \
        "Illustrative projects are closed for your account"
    # an admin's grant of one example, outside any class
    g = client.post(f"/api/admin/users/{ids['sam']}/grants", headers=admin,
                    json={"example_id": "dft-hbn", "reason": "project work"})
    assert g.status_code == 201 and g.json()["class_id"] is None
    assert client.post(f"/api/admin/users/{ids['sam']}/grants", headers=sam,
                       json={"example_id": "dft-hbn", "reason": "me"}).status_code == 403
    listed, reach, _ = _seen(client, sam, copies)
    assert listed == ["dft-hbn"] and reach == sorted(n for n in copies if n != "negf")
    client.delete(f"/api/grants/{g.json()['id']}", headers=admin)
    # with a class as well: both reasons; the admin opening the account leaves the class block
    _join(client, hs, ids, classes["tina"], "sam", "tina")
    assert client.get("/api/me", headers=sam).json()["examples_block"] == ["account", "class"]
    client.patch(f"/api/admin/users/{ids['sam']}", headers=admin, json={"examples_closed": False})
    assert client.get("/api/me", headers=sam).json()["examples_block"] == ["class"]
    assert _seen(client, sam, copies) == ([], [], []) and not _no_way_in(client, app, sam, worlds)
    client.patch(f"/api/classes/{classes['tina']['id']}", headers=hs["tina"], json={"status": "closed"})
    assert _seen(client, sam, copies) == (examples, every, every)
    with session_factory()() as s:
        got = [a.detail for a in s.query(AuditLog).filter_by(action="admin.user_updated", target=str(ids["sam"]))]
    assert got == [{"examples_closed": True}, {"examples_closed": False}]


def test_joining_as_a_student_closes_them_from_the_first_login(client, admin):
    """The registration tick box "I'm joining PRAYOGA as a student in a course" (the dev login here; a Keycloak claim
    in production): illustrative projects closed from the first login, recorded and audited; the user page shows it."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    t = client.post("/api/auth/dev-login", json={"email": "stu@example.org", "name": "Stu", "student": True}).json()
    h = {"Authorization": f"Bearer {t['access_token']}"}
    me = client.get("/api/me", headers=h).json()
    assert me["examples_closed"] is True and me["student_signup"] is True and me["examples_block"] == ["account"]
    assert client.get("/api/examples", headers=h).json() == []
    u = client.get(f"/api/admin/users/{me['id']}", headers=admin).json()
    assert u["examples_closed"] is True and u["student_signup"] is True
    with session_factory()() as s:
        assert s.query(AuditLog).filter_by(action="user.examples_closed", target=str(me["id"])).one().detail == \
            {"by": "registration"}
