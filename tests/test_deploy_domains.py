# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Serving the site under more than one name (PRAYOGA_DOMAIN + PRAYOGA_ALSO_DOMAINS): the web server, the compose
file and the Keycloak client addresses (deploy/keycloak/client_domains.py, used by deploy/keycloak-domains.sh)."""
import importlib.util
import os

import _paths

DEPLOY = os.path.join(_paths.ROOT, "deploy")
spec = importlib.util.spec_from_file_location("client_domains", os.path.join(DEPLOY, "keycloak", "client_domains.py"))
CD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CD)


def test_client_addresses_for_every_name():
    client = {"clientId": "prayog-web", "rootUrl": "https://www.prayog-qp.in", "redirectUris": ["https://www.prayog-qp.in/*"],
              "webOrigins": ["https://www.prayog-qp.in"], "attributes": {"pkce.code.challenge.method": "S256",
              "post.logout.redirect.uris": "https://www.prayog-qp.in/*"}, "protocolMappers": [{"name": "x"}]}
    c = CD.with_domains(client, "prayoga-qp.in", "prayog-qp.in https://www.prayog-qp.in/ prayoga-qp.in")
    assert c["rootUrl"] == "https://prayoga-qp.in"
    assert c["redirectUris"] == ["https://prayoga-qp.in/*", "https://prayog-qp.in/*", "https://www.prayog-qp.in/*"]
    assert c["webOrigins"] == ["https://prayoga-qp.in", "https://prayog-qp.in", "https://www.prayog-qp.in"]
    assert c["attributes"]["post.logout.redirect.uris"] == "https://prayoga-qp.in/*##https://prayog-qp.in/*##https://www.prayog-qp.in/*"
    assert c["attributes"]["pkce.code.challenge.method"] == "S256" and c["protocolMappers"] == [{"name": "x"}]
    assert client["redirectUris"] == ["https://www.prayog-qp.in/*"]          # the input is not changed


def test_web_server_and_compose_serve_the_other_names():
    caddy = open(os.path.join(DEPLOY, "Caddyfile"), encoding="utf-8").read()
    assert "{$PRAYOGA_DOMAIN} {$PRAYOGA_ALSO_DOMAINS} {" in caddy
    compose = open(os.path.join(DEPLOY, "docker-compose.yml"), encoding="utf-8").read()
    assert compose.count("PRAYOGA_ALSO_DOMAINS: ${PRAYOGA_ALSO_DOMAINS:-}") == 2      # web server and API
    assert "KC_HOSTNAME: https://${PRAYOGA_DOMAIN:-${PRAYOG_DOMAIN}}/auth" in compose
