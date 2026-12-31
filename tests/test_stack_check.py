# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""tools/stack_check.py on the real compose files, parsed (no running Docker): a stand-in docker CLI builds each
container from the parsed service - its memory and CPU limits, environment and command - so the checks read what
the compose files and a .env give. Cases: the memory-profile rule (the 22 Nov Windows stack: 98 GB of limits on a
~55 GiB VM), the live server's 4g / 4g on 16 GB, a small queue no worker serves, natx against qe-limits.json, a missing
program or phonopy, threads over the CPUs, a worker left on an old limit, live_check appended, --json, and every
command a list (no shell pipe: PowerShell's quoting broke one)."""
import importlib.util
import json
import os
import subprocess

import pytest

import _paths

pytest.importorskip("yaml")
spec = importlib.util.spec_from_file_location("stack_check", os.path.join(_paths.ROOT, "tools", "stack_check.py"))
SC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SC)

LOCAL = os.path.join(_paths.ROOT, "deploy", "docker-compose.local.yml")
SERVER = os.path.join(_paths.ROOT, "deploy", "docker-compose.yml")
GiB = 1024 ** 3
NEW = {"prayoga": "1.0.0rc1", "skfitter": "1.1.5"}
IMAGE_ENV = {"OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}   # server/Dockerfile base
QE_IMAGE_ENV = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}  # qe-worker
PYTHON = {"api", "worker", "beat", "worker-qe", "worker-qe-small"}
GOOD_QE = {"programs": {p: True for p in SC.QE_PROGRAMS}, "modules": {"phonopy": "4.13.0", "symfc": "1.9.0"},
           "limits": {"natx": 256, "source": "QE 7.5 from source"}}
LIVE_OK = "OK    migration: 0027 (head)\nWARN  mail: not set\n2 checks: 0 failed, 1 warnings\n"


def config(files, env, profiles=("qe",)):
    return SC.parse_compose(files, None, profiles, environ=env, service_env_files=False)


def docker(cfg, *, mem=55 * GiB, ncpu=16, qe=None, live=(0, LIVE_OK), override=None, calls=None):
    """A docker CLI from the parsed compose configuration: one running container per service."""
    override = override or {}
    qe = qe if qe is not None else {}
    ids = {f"c{i}": s for i, s in enumerate(cfg["services"])}

    def inspect(cid):
        s = ids[cid]
        svc = cfg["services"][s]
        env = dict(QE_IMAGE_ENV if s in SC.QE_WORKERS else IMAGE_ENV if s in PYTHON else {})
        env.update(svc.get("environment") or {})
        info = {"Image": "sha:" + svc.get("image", s), "HostConfig": {"Memory": SC.to_bytes(svc.get("mem_limit")),
                                                     "NanoCpus": int(float(svc["cpus"]) * 1e9) if svc.get("cpus") else 0},
                "Config": {"Image": svc.get("image", s), "Env": [f"{k}={v}" for k, v in env.items()],
                           "Cmd": svc.get("command") or [], "Labels": {"com.docker.compose.service": s}}}
        for k, v in override.get(s, {}).items():
            info[k].update(v)
        return info

    def run(cmd):
        assert isinstance(cmd, list) and "sh" not in cmd and "|" not in cmd, cmd
        if calls is not None:
            calls.append(cmd)
        if cmd[-3:] == ["config", "--format", "json"]:
            return json.dumps(cfg)
        if cmd[:2] == ["docker", "ps"]:
            return "\n".join(ids)
        if cmd[:2] == ["docker", "inspect"]:
            return json.dumps([inspect(cmd[2])])
        if cmd[:3] == ["docker", "image", "inspect"]:
            return json.dumps([{"Id": "sha:" + cmd[3]}])
        if cmd[:2] == ["docker", "info"]:
            return json.dumps({"NCPU": ncpu, "MemTotal": mem})
        if cmd[:2] == ["docker", "exec"]:
            s = ids[cmd[2]]
            if s not in PYTHON:
                raise subprocess.CalledProcessError(1, cmd)
            if "prayoga_server.live_check" in cmd:
                if live[0]:
                    raise subprocess.CalledProcessError(live[0], cmd, output=live[1], stderr="")
                return live[1]
            if cmd[-1] == SC.PROBE_QE:
                return json.dumps(qe.get(s, GOOD_QE)) + "\n"
            return json.dumps(NEW) + "\n"
        raise AssertionError(cmd)
    return run


def lines(rows, level=None):
    return [f"{lvl} {sec}/{what}: {d}" for sec, lvl, what, d in rows if level in (None, lvl)]


def test_both_compose_files_have_what_the_check_reads():
    for files, workers in (([LOCAL], SC.JOB_WORKERS), ([SERVER], ("worker", "worker-qe"))):
        cfg = config(files, {"QE_AVAILABLE": "true"})
        for s in workers:
            assert s in cfg["services"] and cfg["services"][s].get("mem_limit"), (files, s)
        assert "--concurrency" in cfg["services"]["worker"]["command"]
        env = cfg["services"]["api"]["environment"]
        for k in ("PRAYOGA_QE_AVAILABLE", "PRAYOGA_QE_CPUS", "PRAYOGA_QE_NATX", "PRAYOGA_WB_THREADS"):
            assert k in env, (files, k)
        assert cfg["services"]["worker-qe"]["environment"]["PRAYOGA_QE_NATX"] == "256"
    assert "worker-qe" not in config([SERVER], {}, profiles=())["services"]           # the qe profile only


def test_interpolation_like_compose():
    env = {"A": "1", "E": ""}
    assert SC.interpolate("${A:-x}/${B:-y}/${E:-z}/${E-w}/${B-${A}}/$$A/${C:-${A:-q}}", env) == "1/y/z//1/$A/1"
    assert SC.to_bytes("8g") == 8 * GiB and SC.to_bytes("512m") == 512 * 1024 ** 2 and SC.to_bytes("4GB") == 4 * GiB
    assert SC.to_bytes("8589934592") == 8 * GiB and SC.to_bytes(None) == 0


def test_the_22_nov_windows_stack_is_over_the_vm(capsys):
    env = {"QE_AVAILABLE": "true", "QE_MEMORY": "44g", "WORKER_MEMORY": "50g", "QE_SMALL_MEMORY": "4g",
           "QE_CPUS": "24", "QE_NPROCS": "24"}
    cfg = config([LOCAL], env)
    rows = SC.checks(SC.collect(["docker", "compose", "-f", LOCAL], docker(cfg, mem=55 * GiB, ncpu=32)))
    warn = lines(rows, "WARN")
    assert any("job workers together: 98.0 GiB of limits" in w and "50.0 GiB" in w for w in warn), warn
    assert not lines(rows, "FAIL")


def test_everyday_profile_on_the_same_vm_is_ok():
    env = {"QE_AVAILABLE": "true", "QE_MEMORY": "24g", "QE_SMALL_MEMORY": "6g", "WORKER_MEMORY": "20g", "QE_CPUS": "16"}
    rows = SC.checks(SC.collect(["docker", "compose", "-f", LOCAL], docker(config([LOCAL], env), mem=55 * GiB)))
    assert not lines(rows, "WARN") and not lines(rows, "FAIL"), lines(rows)
    assert any("job workers together: 50.0 GiB" in x for x in lines(rows, "OK"))
    assert any("worker-qe natx: 256" in x for x in lines(rows, "OK"))
    assert any("worker-qe phonopy / symfc: phonopy 4.13.0, symfc 1.9.0" in x for x in lines(rows, "OK"))


def test_the_live_server_and_a_small_queue_nobody_serves(tmp_path, capsys):
    env = {"QE_AVAILABLE": "true", "WORKER_MEMORY": "4g", "QE_MEMORY": "4g"}
    cfg = config([SERVER], env)
    compose = ["docker", "compose", "-f", SERVER, "--env-file", str(tmp_path / ".env"), "--profile", "qe"]
    rows = SC.checks(SC.collect(compose, docker(cfg, mem=16 * GiB, ncpu=4)))
    assert not lines(rows, "WARN") and not lines(rows, "FAIL"), lines(rows)
    cfg["services"]["api"]["environment"]["PRAYOGA_QE_SMALL_MINUTES"] = "90"
    rows = SC.checks(SC.collect(compose, docker(cfg, mem=16 * GiB, ncpu=4)))
    assert any("QE_SMALL_MINUTES: 90" in w and "no worker-qe-small runs" in w for w in lines(rows, "WARN"))


def test_natx_programs_and_phonopy(capsys):
    cfg = config([SERVER], {"QE_AVAILABLE": "true", "WORKER_MEMORY": "4g", "QE_MEMORY": "4g"})
    bad = {"programs": dict(GOOD_QE["programs"], **{"ph.x": False}), "modules": {"phonopy": None, "symfc": "1.9.0"},
           "limits": {"natx": 50, "source": "conda-forge qe"}}
    run = docker(cfg, mem=16 * GiB, ncpu=4, qe={"worker-qe": bad})
    assert SC.main(["--compose", f"docker compose -f {SERVER} --profile qe"], run=run) == 1
    out = capsys.readouterr().out
    assert "FAIL  worker-qe natx: the image has natx 50, PRAYOGA_QE_NATX says 256" in out
    assert "FAIL  worker-qe programs: missing: ph.x" in out
    assert "FAIL  worker-qe phonopy / symfc: missing: phonopy" in out
    old = {"programs": GOOD_QE["programs"], "modules": GOOD_QE["modules"], "limits": None}
    rows = SC.checks(SC.collect(["docker", "compose", "-f", SERVER], docker(cfg, qe={"worker-qe": old})))
    assert any("worker-qe natx: no /opt/qe/share/doc/prayoga/qe-limits.json" in w for w in lines(rows, "WARN"))


def test_threads_over_the_cpus_and_qe_off():
    cfg = config([SERVER], {"WB_THREADS": "4", "WORKER_CONCURRENCY": "2", "WORKER_MEMORY": "4g"}, profiles=())
    rows = SC.checks(SC.collect(["docker", "compose", "-f", SERVER], docker(cfg, mem=16 * GiB, ncpu=4)))
    w = lines(rows, "WARN")
    assert any("worker/threads: WB_THREADS 4 x concurrency 2 on 4 CPUs; OMP_NUM_THREADS=2" in x for x in w), w
    assert any("QE: off" in x for x in lines(rows, "OK"))


def test_a_worker_without_a_limit_or_on_an_old_one(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("WORKER_MEMORY=4g\nQE_MEMORY=4g\n")
    cfg = config([SERVER], {"QE_AVAILABLE": "true", "WORKER_MEMORY": "4g", "QE_MEMORY": "4g"})
    run = docker(cfg, mem=16 * GiB, ncpu=4, override={"worker": {"HostConfig": {"Memory": 8 * GiB}},
                                                      "worker-qe": {"HostConfig": {"Memory": 0}}})
    rows = SC.checks(SC.collect(["docker", "compose", "-f", SERVER, "--env-file", str(env_file)], run))
    w = lines(rows, "WARN")
    assert any("limits/worker: memory 8.0 GiB" in x and "WORKER_MEMORY=4g in .env" in x and "recreate it" in x
               for x in w), w
    assert any("limits/worker-qe: memory no limit" in x and "without a memory limit" in x for x in w), w


def test_live_check_is_appended_and_its_failure_fails(tmp_path, capsys):
    cfg = config([SERVER], {"WORKER_MEMORY": "4g"}, profiles=())
    out_json = tmp_path / "r.json"
    calls = []
    run = docker(cfg, mem=16 * GiB, ncpu=4, live=(1, "FAIL  migration: 0026, head 0027\n1 checks: 1 failed\n"),
                 calls=calls)
    assert SC.main(["--compose", f"docker compose -f {SERVER}", "--json", str(out_json)], run=run) == 1
    out = capsys.readouterr().out
    assert "[live_check (api)]\nFAIL  migration: 0026, head 0027" in out
    data = json.loads(out_json.read_text())
    assert data["failed"] is True and data["live_check"]["returncode"] == 1
    assert {c["section"] for c in data["checks"]} >= {"versions", "docker", "limits", "worker", "qe"}
    assert data["docker"] == {"NCPU": 4, "MemTotal": 16 * GiB}
    assert all(isinstance(c, list) for c in calls)
    run = docker(cfg, mem=16 * GiB, ncpu=4)
    assert SC.main(["--compose", f"docker compose -f {SERVER}"], run=run) == 0
