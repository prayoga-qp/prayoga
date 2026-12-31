# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The pilot's Docker volume names (deploy/docker-compose.yml): PRAYOGA_VOLUME_PREFIX unset gives prayog_* (the names of
servers installed before the PRAYOGA rename, whose data must stay), "prayoga" (deploy/.env.example) gives prayoga_*.
The compose file is interpolated here as Docker Compose does (${VAR}, ${VAR:-default}, nested, $$)."""
import os
import re

import yaml

import _paths

COMPOSE = os.path.join(_paths.ROOT, "deploy", "docker-compose.yml")
ENV_EXAMPLE = os.path.join(_paths.ROOT, "deploy", ".env.example")
VOLUMES = ("pgdata", "valkeydata", "files", "caddy_data", "work")


def interpolate(text: str, env: dict) -> str:
    """Docker Compose's variable substitution: ${NAME}, ${NAME:-default} (default may hold ${...}), ${NAME-default}, $$."""
    out, i = [], 0
    while i < len(text):
        if text.startswith("$$", i):
            out.append("$")
            i += 2
        elif text.startswith("${", i):
            depth, j = 1, i + 2
            while depth:
                if text.startswith("${", j):
                    depth, j = depth + 1, j + 2
                    continue
                depth -= text[j] == "}"
                j += 1
            body = text[i + 2:j - 1]
            m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)(?:(:?-)(.*))?", body, re.S)
            assert m, body
            name, op, default = m.groups()
            value = env.get(name)
            if op == ":-" and not value or op == "-" and value is None:
                value = interpolate(default, env)
            out.append(value or "")
            i = j
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def volume_names(env: dict) -> dict:
    doc = yaml.safe_load(interpolate(open(COMPOSE, encoding="utf-8").read(), env))
    return {k: v["name"] for k, v in doc["volumes"].items()}


def env_example() -> dict:
    env = {}
    for line in open(ENV_EXAMPLE, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env


def test_existing_installs_keep_their_volumes():
    assert volume_names({}) == {v: f"prayog_{v}" for v in VOLUMES}
    assert volume_names({"PRAYOGA_VOLUME_PREFIX": ""}) == {v: f"prayog_{v}" for v in VOLUMES}
    assert volume_names({"PRAYOGA_VOLUME_PREFIX": "prayog"}) == {v: f"prayog_{v}" for v in VOLUMES}


def test_new_installs_get_prayoga_volumes():
    env = env_example()
    assert env["PRAYOGA_VOLUME_PREFIX"] == "prayoga"
    assert volume_names(env) == {v: f"prayoga_{v}" for v in VOLUMES}


def test_interpolation_like_compose():
    assert interpolate("${A:-${B:-c}}/$${X}", {"B": "b"}) == "b/${X}"
    assert interpolate("${A-x}|${A:-y}", {"A": ""}) == "|y"
