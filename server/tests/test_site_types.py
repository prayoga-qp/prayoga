# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Site types (groups G1): PRAYOGA_SITE = research | edu | both.

- research: no classes, assignments, marks or studies - every such route answers 404 (also for an admin); no student
  or teacher tick boxes at sign-up and no teacher request; no Teacher or Study coordinator permission.
- edu: new accounts are students; the teacher tick box files a request.
- both: as before.
- Switching: research -> both / edu always; both / edu -> research refused while classes or studies exist (the server
  does not start).
- GET /api/site (open before signing in) and /api/auth/config say the type.
"""
import re

import pytest
from fastapi.testclient import TestClient

CLASS_MODULES = {"classes", "answers", "marks", "study", "packages", "similarity"}
# routes of those modules that stay on a research site: withdrawing an illustrative-project grant (admins grant too)
KEPT = {"/api/grants/{grant_id}"}


def _client(env, site):
    from prayoga_server.main import create_app
    env(PRAYOGA_SITE=site)
    return TestClient(create_app())


def _login(c, email, admin=False, **ticks):
    r = c.post("/api/auth/dev-login", json={"email": email, "name": email.split("@")[0].title(), "admin": admin, **ticks})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    c.get("/api/me", headers=h)                                         # the account is made at the first request
    return h


def _routes(app):
    from fastapi.routing import APIRoute

    def walk(routes, prefix=""):
        for r in routes:
            if isinstance(r, APIRoute):
                yield prefix + r.path, r
            else:
                sub = getattr(r, "router", None) or getattr(r, "original_router", None)
                if sub is not None:
                    yield from walk(sub.routes, prefix + (getattr(r, "prefix", "") or ""))
    for path, r in walk(app.routes):
        path = path if path.startswith("/api") else "/api" + path          # the routers' prefix
        for m in sorted(r.methods):
            yield m, path, r


@pytest.mark.parametrize("site", ["research", "edu", "both"])
def test_site_info(env, site):
    with _client(env, site) as c:
        info = c.get("/api/site").json()                                   # no login needed
        assert info["type"] == site and info["classes"] == (site != "research")
        assert info["students_by_default"] == (site == "edu")
        assert c.get("/api/auth/config").json()["site"] == site


def test_every_class_route_is_a_class_path(app):
    """The routes of classes, assignments, answers, marks and the study (and their admin pages) all fall under
    site.CLASS_PATHS - a new one elsewhere fails here - and no other route does."""
    from prayoga_server import site
    found = [(m, p, r.endpoint.__module__.rsplit(".", 1)[-1]) for m, p, r in _routes(app)]
    for m, p, mod in found:
        if p in KEPT:
            assert not site.is_class_path(p)
        elif mod in CLASS_MODULES or p.startswith(("/api/admin/classes", "/api/admin/study-coordinators")):
            assert site.is_class_path(p), f"{m} {p} ({mod}) is not under site.CLASS_PATHS"
        elif p != "/api/me/due":
            assert not site.is_class_path(p), f"{m} {p} ({mod}) would be hidden on a research site"


def test_research_site(env):
    with _client(env, "research") as c:
        admin = _login(c, "admin@example.org", admin=True)
        # every class route: 404, as if it did not exist - also for an administrator
        walked = 0
        for m, p, _r in _routes(c.app):
            from prayoga_server import site
            if not site.is_class_path(p):
                continue
            url = re.sub(r"\{[^}]+\}", "x1", p)
            r = c.request(m, url, headers=admin, json={} if m in ("POST", "PUT", "PATCH") else None)
            assert r.status_code == 404, (m, p, url, r.status_code, r.text[:200])
            walked += 1
        assert walked > 60
        assert c.get("/api/me", headers=admin).status_code == 200           # the rest is there
        # sign-up: the tick boxes do nothing
        sam = _login(c, "sam@example.org", student=True, teach=True)
        me = c.get("/api/me", headers=sam).json()
        assert me.get("student_signup") in (False, None) and not me.get("examples_closed")
        assert c.get("/api/admin/access-requests", headers=admin).json() == []
        r = c.post("/api/me/access-requests", headers=sam, json={"limit_key": "role.teacher", "message": "Quantum devices"})
        assert r.status_code == 404
        uid = me["id"]
        for flag in ("teacher", "study_coordinator"):
            r = c.patch(f"/api/admin/users/{uid}", headers=admin, json={flag: True})
            assert r.status_code == 422 and "research site" in r.json()["detail"]


def test_edu_site(env):
    from prayoga_server.db import session_factory
    from prayoga_server.models import User
    with _client(env, "edu") as c:
        admin = _login(c, "admin@example.org", admin=True)
        _login(c, "sue@example.org")                                         # no tick box: a student all the same
        _login(c, "tina@example.org", teach=True)                            # teacher on request
        with session_factory()() as s:
            by = {u.email: u for u in s.query(User)}
            assert by["sue@example.org"].student_signup and by["tina@example.org"].student_signup
            assert not by["admin@example.org"].student_signup
        reqs = c.get("/api/admin/access-requests", headers=admin).json()
        assert [r_["limit_key"] for r_ in reqs] == ["role.teacher"]
        assert c.get("/api/classes", headers=admin).status_code == 200


def test_both_site_as_before(env):
    from prayoga_server.db import session_factory
    from prayoga_server.models import User
    with _client(env, "both") as c:
        _login(c, "admin@example.org", admin=True)
        _login(c, "rita@example.org")
        _login(c, "sam@example.org", student=True)
        with session_factory()() as s:
            by = {u.email: u for u in s.query(User)}
            assert not by["rita@example.org"].student_signup
            assert by["sam@example.org"].student_signup and by["sam@example.org"].examples_closed


def test_switching(env):
    """research -> both: allowed; both -> research: refused while a class or a study exists; allowed again once
    there are none."""
    from prayoga_server.db import session_factory
    from prayoga_server.main import create_app
    from prayoga_server.models import SchoolClass, Study, User
    with _client(env, "research"):
        pass
    with _client(env, "both") as c:
        _login(c, "tina@example.org")
        with session_factory()() as s:
            tina = s.query(User).filter(User.email == "tina@example.org").one()
            s.add(SchoolClass(id="k1", owner_id=tina.id, title="Nano"))
            s.commit()
    env(PRAYOGA_SITE="research")
    with pytest.raises(RuntimeError, match=r"1 class\(es\) and 0 research study\(ies\)"):
        create_app()
    with session_factory()() as s:
        s.query(SchoolClass).delete()
        s.add(Study(id="st1", title="Learning with PRAYOGA"))
        s.commit()
    with pytest.raises(RuntimeError, match=r"0 class\(es\) and 1 research study"):
        create_app()
    with session_factory()() as s:
        s.query(Study).delete()
        s.commit()
    create_app()                                                             # nothing left: allowed
    for site in ("edu", "both"):
        env(PRAYOGA_SITE=site)
        create_app()


def test_unknown_site_type(env):
    with pytest.raises(RuntimeError, match="PRAYOGA_SITE must be"):
        env(PRAYOGA_SITE="school")
