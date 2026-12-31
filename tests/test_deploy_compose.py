# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Every deploy/docker-compose*.yml parses as YAML before and after Docker Compose's variable substitution (a ${...}
inside a YAML flow mapping does not: the local file's postgres block once failed so), and the local stack resolves
its names: project prayog-local, volumes scoped to the project, database prayog (prayoga with PRAYOGA_DB_NAME), the
port from PRAYOGA_LOCAL_PORT or the old PRAYOG_LOCAL_PORT. With Docker on the machine, `docker compose config --quiet`
checks each file as well."""
import glob
import os
import shutil
import subprocess

import pytest
import yaml

import _paths
from test_deploy_volumes import interpolate

DEPLOY = os.path.join(_paths.ROOT, "deploy")
FILES = sorted(glob.glob(os.path.join(DEPLOY, "docker-compose*.yml")))
LOCAL = os.path.join(DEPLOY, "docker-compose.local.yml")


def text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


@pytest.mark.parametrize("path", FILES, ids=os.path.basename)
def test_parses_before_and_after_substitution(path):
    raw = yaml.safe_load(text(path))
    assert isinstance(raw.get("services"), dict) and raw["services"]
    for env in ({}, {"PRAYOGA_DB_NAME": "prayoga", "PRAYOGA_VOLUME_PREFIX": "prayoga", "PRAYOGA_DOMAIN": "x.example"}):
        doc = yaml.safe_load(interpolate(text(path), env))
        assert isinstance(doc["services"], dict)


def test_local_stack_names():
    doc = yaml.safe_load(interpolate(text(LOCAL), {}))
    assert doc["name"] == "prayog-local"
    assert set(doc["volumes"]) >= {"pgdata", "files", "work"}
    assert all(not (v or {}).get("name") for v in doc["volumes"].values())    # scoped to the project (-p <name>)
    pg = doc["services"]["postgres"]["environment"]
    assert pg == {"POSTGRES_USER": "prayog", "POSTGRES_PASSWORD": "prayog", "POSTGRES_DB": "prayog"}
    api = doc["services"]["api"]["environment"]
    assert api["PRAYOGA_DATABASE_URL"] == "postgresql+psycopg://prayog:prayog@postgres:5432/prayog"
    assert api["PRAYOGA_PUBLIC_URL"] == "http://localhost:8080"
    new = yaml.safe_load(interpolate(text(LOCAL), {"PRAYOGA_DB_NAME": "prayoga", "PRAYOG_LOCAL_PORT": "8090"}))
    assert new["services"]["postgres"]["environment"]["POSTGRES_DB"] == "prayoga"
    assert new["services"]["api"]["environment"]["PRAYOGA_PUBLIC_URL"] == "http://localhost:8090"


@pytest.mark.parametrize("path", [p for p in FILES if os.path.basename(p) in ("docker-compose.yml",
                                                                             "docker-compose.local.yml")],
                         ids=os.path.basename)
def test_wannierberri_threads_reach_the_worker(path):
    """Both stacks pass PRAYOGA_WB_THREADS from WB_THREADS, default 2 (the image's thread setting, with which the
    WannierBerri references were computed); decided 26 Nov 2026."""
    for env, want in (({}, "2"), ({"WB_THREADS": "3"}, "3")):
        doc = yaml.safe_load(interpolate(text(path), env))
        assert str(doc["services"]["worker"]["environment"]["PRAYOGA_WB_THREADS"]) == want


def _docker_compose() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "compose", "version"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@pytest.mark.skipif(not _docker_compose(), reason="needs Docker with the compose plugin")
@pytest.mark.parametrize("path", FILES, ids=os.path.basename)
def test_docker_compose_config(path, tmp_path):
    env_file = os.path.join(DEPLOY, ".env")
    args = ["docker", "compose", "-f", path]
    if "env_file: .env" in text(path) and not os.path.isfile(env_file):
        pytest.skip("deploy/.env is not here (the server file reads it): checked by the YAML tests")
    r = subprocess.run(args + ["config", "--quiet"], capture_output=True, text=True, timeout=120, cwd=DEPLOY)
    assert r.returncode == 0, r.stderr


SERVER_SERVICES = ("api", "worker", "beat")
# PRAYOGA_* read outside config.Settings: the WannierBerri driver's threads and einsum path (wbdriver)
READ_ELSEWHERE = {"PRAYOGA_WB_THREADS", "PRAYOGA_WB_EINSUM"}


CONFIG = os.path.join(_paths.ROOT, "server", "prayoga_server", "config.py")


def settings_fields(path: str = CONFIG) -> list:
    """The fields of config.Settings, read from the source (ast) - the root tests run without the server's packages
    (pydantic-settings, fastapi, ...: CI's root job installs only the root ones). server/tests/test_settings_fields.py
    checks this list against the imported class."""
    import ast
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    return [n.target.id for n in cls.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]


def _settings_env() -> list:
    """PRAYOGA_<FIELD> of every setting the server reads (config.Settings)."""
    return sorted("PRAYOGA_" + f.upper() for f in settings_fields())


@pytest.mark.parametrize("path", [p for p in FILES if os.path.basename(p) in ("docker-compose.yml",
                                                                             "docker-compose.local.yml")],
                         ids=os.path.basename)
def test_every_setting_reaches_the_server(path):
    """Sundeep, 18 Dec 2026: PRAYOGA_SITE in deploy/.env did nothing with the local stack. Every setting the server
    reads (config.Settings) reaches the api, worker and beat containers: the services read deploy/.env (env_file;
    optional for the local stack) - values set in the compose file's environment win - and PRAYOGA_SITE is passed
    explicitly, both by default."""
    names = _settings_env()
    assert "PRAYOGA_SITE" in names and len(names) > 30
    for env, want in (({}, "both"), ({"PRAYOGA_SITE": "edu"}, "edu")):
        doc = yaml.safe_load(interpolate(text(path), env))
        for name in SERVER_SERVICES:
            svc = doc["services"][name]
            files = svc.get("env_file")
            paths = [e["path"] if isinstance(e, dict) else e for e in (files if isinstance(files, list) else [files])]
            assert ".env" in paths, (name, files)                        # every PRAYOGA_* (and old PRAYOG_*) in .env
            assert svc["environment"]["PRAYOGA_SITE"] == want, name
            if path == LOCAL:                                            # a test stack sends no mail
                assert svc["environment"]["PRAYOGA_SMTP_HOST"] == "", name
            unknown = [k for k in svc["environment"] if k.startswith("PRAYOGA_") and k not in names
                       and k not in READ_ELSEWHERE]
            assert not unknown, (name, unknown)                          # no setting the server does not read


def test_old_prayog_names_are_still_read():
    """deploy/.env files from before the rename use PRAYOG_*: each is read as PRAYOGA_* (prayoga_legacy.promote_env,
    run when the server is imported), the new name winning when both are set; the compose files' own substitutions
    fall back to the old names where an old name existed."""
    import sys
    sys.path.insert(0, os.path.join(_paths.ROOT, "compat"))
    import warnings
    from prayoga_legacy import promote_env
    names = _settings_env()
    env = {"PRAYOG_" + n[len("PRAYOGA_"):]: "x" for n in names}
    env["PRAYOGA_SITE"] = "edu"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        promote_env(env)
    assert all(n in env for n in names) and env["PRAYOGA_SITE"] == "edu"
    for path in FILES:
        for old in ("DOMAIN", "LOCAL_PORT", "REDIRECT_DOMAINS", "STORAGE_BACKEND", "IMPORT_HOST_DIR"):
            for m in __import__("re").findall(r"\$\{PRAYOGA_" + old + r":-([^}]*)", text(path)):
                assert m.startswith("${PRAYOG_" + old), (path, old, m)
