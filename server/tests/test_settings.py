# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Production settings: unsafe combinations are refused at start-up."""
import pytest

from prayoga_server.config import Settings

GOOD = dict(env="prod", auth_mode="oidc", oidc_issuer="https://prayoga.example.org/auth/realms/prayoga",
            secret_key="x" * 40, database_url="postgresql+psycopg://u:p@db/prayoga",
            public_url="https://prayoga.example.org", cors_origins=["https://prayoga.example.org"])


def test_good_production_settings():
    Settings(**GOOD).check()


@pytest.mark.parametrize("change,message", [
    ({"auth_mode": "dev"}, "PRAYOGA_AUTH_MODE"),
    ({"secret_key": "short"}, "PRAYOGA_SECRET_KEY"),
    ({"database_url": "sqlite:///x.db"}, "PostgreSQL"),
    ({"public_url": "http://prayoga.example.org"}, "https://"),
    ({"cors_origins": ["*"]}, "PRAYOGA_CORS_ORIGINS"),
])
def test_unsafe_production_settings(change, message):
    with pytest.raises(RuntimeError, match=message):
        Settings(**{**GOOD, **change}).check()


def test_support_address_is_shown(client, alice, admin):
    assert client.get("/api/auth/config").json()["support_email"] == "support@prayoga-qp.in"
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"status": "disabled"})
    r = client.get("/api/me", headers=alice)
    assert r.status_code == 403 and "support@prayoga-qp.in" in r.json()["detail"]


def test_also_domains_are_allowed_origins(env):
    s = env(PRAYOGA_CORS_ORIGINS='["https://new.example.org"]',
            PRAYOGA_ALSO_DOMAINS="old.example.org  https://www.old.example.org/ new.example.org")
    assert s.cors_origins == ["https://new.example.org", "https://old.example.org", "https://www.old.example.org"]
