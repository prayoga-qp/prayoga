# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa



def test_health_and_unauthenticated(client):
    assert client.get("/api/health").json()["ok"] is True
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_first_login_creates_user_on_base_plan(client, alice):
    me = client.get("/api/me", headers=alice).json()
    assert me["email"] == "alice@example.org" and me["plan"] == "base" and me["role"] == "user"
    assert me["status"] == "active"
    assert me["limits"]["skfitter.differential_evolution"] is False
    assert me["usage"] == {"projects": 0, "projects_owned": 0, "files": 0, "storage_mb": 0.0, "jobs_active": 0, "jobs_today": 0,
                           "cpu_hours_month": 0.0}
    again = client.get("/api/me", headers=alice).json()
    assert again["id"] == me["id"]


def test_bootstrap_admin(client, admin):
    assert client.get("/api/me", headers=admin).json()["role"] == "admin"


def test_dev_admin_flag_gives_admin_role(client, login):
    h = login("boss@example.org", admin=True)
    assert client.get("/api/me", headers=h).json()["role"] == "admin"


def test_require_approval_blocks_compute_until_activated(env, login):
    env(PRAYOGA_REQUIRE_APPROVAL="true")
    from fastapi.testclient import TestClient
    from prayoga_server.main import create_app
    with TestClient(create_app()) as c:
        r = c.post("/api/auth/dev-login", json={"email": "new@example.org"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        assert c.get("/api/me", headers=h).json()["status"] == "pending"
        r = c.post("/api/projects", headers=h, json={"product": "demo", "name": "p"})
        assert r.status_code == 403 and "approval" in r.json()["detail"]
        r = c.post("/api/auth/dev-login", json={"email": "admin@example.org"})
        ah = {"Authorization": f"Bearer {r.json()['access_token']}"}
        uid = c.get("/api/me", headers=h).json()["id"]
        assert c.patch(f"/api/admin/users/{uid}", headers=ah, json={"status": "active"}).status_code == 200
        assert c.post("/api/projects", headers=h, json={"product": "demo", "name": "p"}).status_code == 201


def test_disabled_user_is_refused(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"status": "disabled"})
    assert client.get("/api/me", headers=alice).status_code == 403


def test_dev_login_refused_in_oidc_mode(env):
    env(PRAYOGA_AUTH_MODE="oidc", PRAYOGA_OIDC_ISSUER="https://login.example.org/realms/prayoga")
    from fastapi.testclient import TestClient
    from prayoga_server.main import create_app
    with TestClient(create_app()) as c:
        assert c.post("/api/auth/dev-login", json={"email": "x@example.org"}).status_code == 404


def test_production_settings_are_checked(env):
    with pytest.raises(RuntimeError, match="AUTH_MODE"):
        env(PRAYOGA_ENV="prod")
    with pytest.raises(RuntimeError):
        env(PRAYOGA_ENV="prod", PRAYOGA_AUTH_MODE="oidc", PRAYOGA_OIDC_ISSUER="https://x", PRAYOGA_SECRET_KEY="short")


# -- OpenID Connect (Keycloak) tokens, with a local key pair standing in for Keycloak --------------------------
ISSUER = "https://login.example.org/realms/prayoga"


class FakeJWKS:
    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": self.public_key})()


@pytest.fixture
def oidc(env):
    env(PRAYOGA_AUTH_MODE="oidc", PRAYOGA_OIDC_ISSUER=ISSUER)
    from fastapi.testclient import TestClient
    from prayoga_server import auth
    from prayoga_server.main import create_app
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    auth.set_jwks_client(FakeJWKS(key.public_key()))

    def token(**claims):
        now = int(time.time())
        c = {"iss": ISSUER, "sub": "kc-123", "azp": "prayoga-web", "exp": now + 300, "iat": now,
             "email": "Carol@Example.org", "name": "Carol", **claims}
        return {"Authorization": "Bearer " + jwt.encode(c, key, algorithm="RS256")}

    with TestClient(create_app()) as c:
        yield c, token
    auth.set_jwks_client(None)


def test_oidc_valid_token(oidc):
    c, token = oidc
    me = c.get("/api/me", headers=token()).json()
    assert me["email"] == "carol@example.org" and me["role"] == "user" and me["plan"] == "base"


def test_oidc_admin_role_from_keycloak(oidc):
    c, token = oidc
    h = token(sub="kc-9", realm_access={"roles": ["offline_access", "prayoga-admin"]})
    assert c.get("/api/me", headers=h).json()["role"] == "admin"
    h = token(sub="kc-10", resource_access={"prayoga-web": {"roles": ["prayoga-admin"]}})
    assert c.get("/api/me", headers=h).json()["role"] == "admin"


@pytest.mark.parametrize("claims", [
    {"iss": "https://evil.example.org/realms/prayoga"},
    {"azp": "another-app"},
    {"exp": int(time.time()) - 3600},
])
def test_oidc_rejects_bad_tokens(oidc, claims):
    c, token = oidc
    assert c.get("/api/me", headers=token(**claims)).status_code == 401


def test_oidc_audience_accepted_instead_of_azp(oidc):
    c, token = oidc
    assert c.get("/api/me", headers=token(azp="account", aud=["prayoga-web", "account"])).status_code == 200


def test_oidc_rejects_dev_token(oidc):
    c, _ = oidc
    fake = jwt.encode({"iss": "prayoga-dev", "sub": "dev:x", "exp": int(time.time()) + 60}, "test-secret-that-is-at-least-32-bytes-long",
                      algorithm="HS256")
    assert c.get("/api/me", headers={"Authorization": f"Bearer {fake}"}).status_code == 401


def test_first_requests_arriving_together_create_one_user(env):
    """The browser sends several requests at once right after the first login (a real bug found in the UI test)."""
    from prayoga_server import db
    from prayoga_server.auth import Identity, user_for_identity
    from prayoga_server.config import get_settings
    from prayoga_server.entitlements import seed_plans
    from prayoga_server.models import User
    from prayoga_server.products import load_products
    load_products()
    db.create_all()
    with db.session_factory()() as s:
        seed_plans(s)
    ident = Identity("kc-race", "race@example.org", "Race")
    a, b = db.session_factory()(), db.session_factory()()
    try:
        assert a.query(User).filter(User.sub == "kc-race").one_or_none() is None     # both see "no user yet"
        first = user_for_identity(b, ident, get_settings())                         # the other request wins
        original = a.query
        calls = {"n": 0}

        def query(*args, **kw):                   # make session a miss the new row once, as in the race
            q = original(*args, **kw)
            calls["n"] += 1
            if calls["n"] == 1:
                return type("Q", (), {"filter": lambda self, *x: type("R", (), {"one_or_none": lambda self: None})()})()
            return q

        a.query = query
        second = user_for_identity(a, ident, get_settings())
        assert second.id == first.id
    finally:
        a.close()
        b.close()
    with db.session_factory()() as s:
        assert s.query(User).filter(User.sub == "kc-race").count() == 1


def test_oidc_registration_fields(oidc):
    """"Organization(s) affiliated with" and "Country" of the registration form arrive as token claims (Keycloak
    user profile + mappers, deploy/keycloak/user_profile.py) and are kept with the user; a later change follows."""
    c, token = oidc
    me = c.get("/api/me", headers=token(sub="kc-20", organization=" IIT Bombay; QMD Hub ", country="India")).json()
    assert (me["organization"], me["country"]) == ("IIT Bombay; QMD Hub", "India")
    me = c.get("/api/me", headers=token(sub="kc-20", organization=["IIT Bombay", "TU Delft"], country="Netherlands")).json()
    assert (me["organization"], me["country"]) == ("IIT Bombay; TU Delft", "Netherlands")
    me = c.get("/api/me", headers=token(sub="kc-20")).json()             # a token without them keeps what is known
    assert (me["organization"], me["country"]) == ("IIT Bombay; TU Delft", "Netherlands")


def test_dev_login_registration_fields(client):
    t = client.post("/api/auth/dev-login", json={"email": "dev@example.org", "organization": "QMD Hub",
                                                 "country": "India"}).json()["access_token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {t}"}).json()
    assert (me["organization"], me["country"]) == ("QMD Hub", "India")
