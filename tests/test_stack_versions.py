# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/stack_versions.py with a stand-in docker CLI: a QE worker left on its old image (the Windows stack, 10 Dec
2026: worker-qe / worker-qe-small on SKFitter 1.1.4 after the rebuild) is found, the fix command recreates it with
the qe profile, and differing versions fail the check."""
import importlib.util
import json
import os

import _paths

spec = importlib.util.spec_from_file_location("stack_versions", os.path.join(_paths.ROOT, "tools", "stack_versions.py"))
SV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SV)


def docker(images, containers):
    """containers: {id: (service, tag, running image id, versions or None)}; images: {tag: current id}."""
    def run(cmd):
        if cmd[-3:] == ["config", "--format", "json"]:
            return json.dumps({"name": "deploy"})
        if cmd[:2] == ["docker", "ps"]:
            return "\n".join(containers)
        if cmd[:2] == ["docker", "inspect"]:
            s, tag, img, _ = containers[cmd[2]]
            return json.dumps([{"Image": img, "Config": {"Image": tag, "Labels": {"com.docker.compose.service": s}}}])
        if cmd[:3] == ["docker", "image", "inspect"]:
            return json.dumps([{"Id": images[cmd[3]]}])
        if cmd[:2] == ["docker", "exec"]:
            v = containers[cmd[2]][3]
            if v is None:
                raise SV.subprocess.CalledProcessError(1, cmd)
            return json.dumps(v) + "\n"
        raise AssertionError(cmd)
    return run


NEW = {"prayoga": "1.0.0.dev0", "skfitter": "1.1.5"}
OLD = {"prayoga": "1.0.0.dev0", "skfitter": "1.1.4"}


def test_a_qe_worker_on_its_old_image_is_found(capsys):
    run = docker({"prayoga-server:local": "sha:new", "prayoga-qe-worker:local": "sha:qe-new", "postgres:16": "sha:pg"},
                 {"c1": ("api", "prayoga-server:local", "sha:new", NEW),
                  "c2": ("worker", "prayoga-server:local", "sha:new", NEW),
                  "c3": ("worker-qe", "prayoga-qe-worker:local", "sha:qe-old", OLD),
                  "c4": ("worker-qe-small", "prayoga-qe-worker:local", "sha:qe-old", OLD),
                  "c5": ("postgres", "postgres:16", "sha:pg", None)})
    assert SV.main([], run=run) == 1
    out = capsys.readouterr().out
    assert "worker-qe          prayoga-qe-worker:local" in out and "no - OLD IMAGE" in out
    assert "skfitter differs between services: 1.1.4: worker-qe, worker-qe-small; 1.1.5: api, worker" in out
    assert ("docker compose -f deploy/docker-compose.local.yml --profile qe up -d --force-recreate --no-deps "
            "worker-qe worker-qe-small") in out
    rows = SV.containers(SV.shlex.split(SV.LOCAL), run)
    assert SV.problems(rows)[0] == ["worker-qe", "worker-qe-small"]


def test_all_current_and_the_same():
    run = docker({"prayoga-server:local": "sha:new", "prayoga-qe-worker:local": "sha:qe"},
                 {"c1": ("api", "prayoga-server:local", "sha:new", NEW),
                  "c3": ("worker-qe", "prayoga-qe-worker:local", "sha:qe", NEW)})
    assert SV.main(["--compose", "docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe"],
                   run=run) == 0
    assert SV.fix_command(["docker", "compose", "--profile", "qe"], ["worker-qe"]) == [
        "docker", "compose", "--profile", "qe", "up", "-d", "--force-recreate", "--no-deps", "worker-qe"]
