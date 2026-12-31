# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""One report on a running PRAYOGA stack, from the host: versions, memory and CPU limits, the worker's and the QE
workers' settings, Docker's VM, then the api's own live_check. Run it before and after an upgrade.

    python tools/stack_check.py                                       # the local stack (deploy/docker-compose.local.yml)
    python tools/stack_check.py --compose "docker compose -f deploy/docker-compose.yml --env-file deploy/.env"
    python tools/stack_check.py --json stack_check.json               # also the report as JSON in that file

Each line is OK, WARN or FAIL, as in live_check:
1. versions - tools/stack_versions.py: every container on the image its tag names now; PRAYOGA and SKFitter the same
   in every Python service (FAIL otherwise);
2. limits - each container's memory and CPUs from `docker inspect`, against the compose file and its .env
   (WORKER_MEMORY, QE_MEMORY, QE_SMALL_MEMORY, QE_CPUS): WARN when a job worker (worker, worker-qe, worker-qe-small)
   has no memory limit, when a container's limit is not the one the .env gives now (recreate it), or when the job
   workers' limits together exceed Docker's memory minus 5 GiB (the memory profiles of docs/guide/INSTALL.md);
3. worker - PRAYOGA_WB_THREADS, the celery concurrency (WORKER_CONCURRENCY) and OMP / OPENBLAS / MKL threads:
   WARN when WB_THREADS x concurrency exceeds the worker's CPUs;
4. QE - PRAYOGA_QE_NPROCS, QE_SMALL_NPROCS, QE_SMALL_MINUTES and QE_NATX against the image's
   /opt/qe/share/doc/prayoga/qe-limits.json (FAIL when natx differs), the programs pw.x, ph.x, q2r.x, matdyn.x,
   wannier90.x and postw90.x, phonopy and symfc (FAIL when missing); WARN when QE_SMALL_MINUTES sends runs to a
   small queue that no running worker serves;
5. Docker's VM - `docker info`: CPUs and memory;
6. live_check - `python -m prayoga_server.live_check` in the api container, appended as it prints.
Exit 1 when any line is FAIL (live_check's included), else 0. Needs only the docker CLI and Python; no shell pipes
(PowerShell's quoting broke a `celery inspect | grep -E` pipe): every command is run as a list and parsed here."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("stack_versions", os.path.join(HERE, "stack_versions.py"))
SV = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SV)

LOCAL = SV.LOCAL
GiB = 1024 ** 3
HEADROOM = 5 * GiB                                  # Docker's memory minus this: the job workers' limits together
JOB_WORKERS = ("worker", "worker-qe", "worker-qe-small")
QE_WORKERS = ("worker-qe", "worker-qe-small")
ENV_MEMORY = {"worker": "WORKER_MEMORY", "worker-qe": "QE_MEMORY", "worker-qe-small": "QE_SMALL_MEMORY"}
QE_PROGRAMS = ("pw.x", "ph.x", "q2r.x", "matdyn.x", "wannier90.x", "postw90.x")
QE_LIMITS_FILE = "/opt/qe/share/doc/prayoga/qe-limits.json"
PROBE_QE = ("import json, shutil, importlib\n"
            "out = {'programs': {p: bool(shutil.which(p)) for p in %r}, 'modules': {}}\n"
            "for m in ('phonopy', 'symfc'):\n"
            "    try:\n"
            "        out['modules'][m] = getattr(importlib.import_module(m), '__version__', '?')\n"
            "    except Exception:\n"
            "        out['modules'][m] = None\n"
            "try:\n"
            "    out['limits'] = json.load(open(%r))\n"
            "except Exception:\n"
            "    out['limits'] = None\n"
            "print(json.dumps(out))") % (QE_PROGRAMS, QE_LIMITS_FILE)


# ---------------------------------------------------------------- sizes, .env, compose files


def to_bytes(v) -> int:
    """Docker's sizes: 8g, 512m, 6G, 4gb, 8589934592 (bytes) -> bytes; '' / None / 0 -> 0 (no limit)."""
    if v in (None, "", 0, "0"):
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    m = re.fullmatch(r"\s*([0-9.]+)\s*([bkmgt]?)b?\s*", str(v).lower())
    if not m:
        raise ValueError(f"not a size: {v!r}")
    return int(float(m.group(1)) * 1024 ** "bkmgt".index(m.group(2) or "b"))


def gib(n: int) -> str:
    return f"{n / GiB:.1f} GiB"


def read_env(path: str) -> dict:
    """KEY=VALUE lines of a .env file (comments, blank lines and `export` ignored, quotes removed)."""
    out = {}
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip().removeprefix("export ").strip()
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                elif " #" in v:
                    v = v.split(" #", 1)[0].rstrip()
                out[k] = v
    except FileNotFoundError:
        pass
    return out


def compose_files(compose: list) -> tuple:
    """([compose files], the .env file compose reads, [profiles]) from a docker compose command."""
    files, env_file, profiles = [], None, []
    i = 0
    while i < len(compose):
        a = compose[i]
        if a in ("-f", "--file") and i + 1 < len(compose):
            files.append(compose[i + 1]); i += 1
        elif a == "--env-file" and i + 1 < len(compose):
            env_file = compose[i + 1]; i += 1
        elif a == "--profile" and i + 1 < len(compose):
            profiles.append(compose[i + 1]); i += 1
        i += 1
    if env_file is None and files:
        env_file = os.path.join(os.path.dirname(files[0]) or ".", ".env")     # compose's project folder
    return files, env_file, profiles


def interpolate(s: str, env: dict) -> str:
    """Compose's ${VAR}, ${VAR:-default}, ${VAR-default}, ${VAR:?msg}, nested defaults, $$ -> $."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "$" and s[i + 1:i + 2] == "$":
            out.append("$"); i += 2; continue
        if c == "$" and s[i + 1:i + 2] == "{":
            depth, j = 1, i + 2
            while j < len(s) and depth:
                depth += {"{": 1, "}": -1}.get(s[j], 0); j += 1
            body = s[i + 2:j - 1]
            m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)(?:(:?[-?])(.*))?$", body, re.S)
            name, op, rest = m.group(1), m.group(2), m.group(3) or ""
            val = env.get(name)
            if op in (":-", ":?") and not val or op in ("-", "?") and val is None:
                val = interpolate(rest, env) if op.endswith("-") else ""
            out.append(val or ""); i = j; continue
        if c == "$":
            m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)", s[i:])
            if m:
                out.append(env.get(m.group(1), "")); i += m.end(); continue
        out.append(c); i += 1
    return "".join(out)


def _interp_all(x, env):
    if isinstance(x, str):
        return interpolate(x, env)
    if isinstance(x, list):
        return [_interp_all(v, env) for v in x]
    if isinstance(x, dict):
        return {k: _interp_all(v, env) for k, v in x.items()}
    return x


def parse_compose(files: list, env_file: str | None, profiles=(), environ=None, service_env_files=True) -> dict:
    """The compose files as `docker compose config --format json` gives them, for what this check reads: name,
    services (only those of no profile or of an active one) with environment (env_file merged), mem_limit, cpus,
    command, profiles. Values from the shell's environment win over the .env file, as in compose (``environ``: instead
of os.environ; ``service_env_files=False``: leave out the services' env_file, e.g. in tests). Needs PyYAML."""
    import yaml
    env = dict(read_env(env_file) if env_file else {})
    env.update(environ if environ is not None else os.environ)
    merged: dict = {"services": {}}
    for path in files:
        with open(path, encoding="utf-8") as f:
            doc = yaml.safe_load(f) or {}
        if doc.get("name"):
            merged["name"] = doc["name"]
        for name, svc in (doc.get("services") or {}).items():
            merged["services"].setdefault(name, {}).update(svc or {})
    base = os.path.dirname(files[0]) if files else "."
    merged["name"] = interpolate(str(env.get("COMPOSE_PROJECT_NAME") or merged.get("name")
                                     or os.path.basename(os.path.abspath(base))), env)
    services = {}
    for name, svc in merged["services"].items():
        svc = _interp_all(svc, env)
        if svc.get("profiles") and not set(svc["profiles"]) & set(profiles):
            continue
        environment = {}
        efs = svc.get("env_file") or []
        for ef in (efs if isinstance(efs, list) else [efs]) if service_env_files else []:
            p = ef["path"] if isinstance(ef, dict) else ef
            environment.update(read_env(os.path.join(base, p)))
        e = svc.get("environment") or {}
        if isinstance(e, list):
            e = dict(x.split("=", 1) if "=" in x else (x, env.get(x, "")) for x in e)
        environment.update({k: "" if v is None else str(v) for k, v in e.items()})
        svc["environment"] = environment
        if isinstance(svc.get("command"), str):
            svc["command"] = shlex.split(svc["command"])
        services[name] = svc
    return {"name": merged["name"], "services": services}


def compose_config(compose: list, run) -> dict:
    """The effective compose configuration with the qe profile's services: `docker compose config --format json`,
    else the files parsed here."""
    qe = [] if "--profile" in compose else ["--profile", "qe"]
    try:
        return json.loads(run(compose + qe + ["config", "--format", "json"]))
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        files, env_file, profiles = compose_files(compose)
        return parse_compose(files, env_file, profiles or ["qe"])


# ---------------------------------------------------------------- the checks


def _env(info: dict) -> dict:
    return dict(x.split("=", 1) for x in (info.get("Config") or {}).get("Env") or [] if "=" in x)


def _cmd_option(cmd: list, name: str):
    for i, a in enumerate(cmd or []):
        if a == name and i + 1 < len(cmd):
            return cmd[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def _cpus(info: dict):
    hc = info.get("HostConfig") or {}
    if hc.get("NanoCpus"):
        return hc["NanoCpus"] / 1e9
    if hc.get("CpuQuota", 0) > 0 and hc.get("CpuPeriod"):
        return hc["CpuQuota"] / hc["CpuPeriod"]
    return None


def _int(v, default=None):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def collect(compose: list, run=SV._run) -> dict:
    """Everything the checks need, read from Docker (no change to anything)."""
    rows = SV.containers(compose, run)
    config = compose_config(compose, run)
    files, env_file, profiles = compose_files(compose)
    info = {}
    for r in rows:
        try:
            info[r["service"]] = json.loads(run(["docker", "inspect", r["id"]]))[0]
        except (subprocess.CalledProcessError, ValueError, IndexError):
            info[r["service"]] = {}
    try:
        docker_info = json.loads(run(["docker", "info", "--format", "{{json .}}"]))
    except (subprocess.CalledProcessError, ValueError):
        docker_info = {}
    probes = {}
    for r in rows:
        if r["service"] in QE_WORKERS + ("api",):
            try:
                probes[r["service"]] = json.loads(run(["docker", "exec", r["id"], "python", "-c", PROBE_QE])
                                                  .strip().splitlines()[-1])
            except (subprocess.CalledProcessError, ValueError, IndexError, FileNotFoundError):
                probes[r["service"]] = None
    live = None
    api = next((r for r in rows if r["service"] == "api"), None)
    if api:
        cmd = ["docker", "exec", api["id"], "python", "-m", "prayoga_server.live_check"]
        try:
            live = {"returncode": 0, "output": run(cmd)}
        except subprocess.CalledProcessError as e:
            live = {"returncode": e.returncode, "output": (e.stdout or e.output or "") + (e.stderr or "")}
    return {"compose": compose, "env_file": env_file, "env": read_env(env_file) if env_file else {},
            "rows": rows, "config": config, "inspect": info, "docker": docker_info, "probes": probes, "live": live}


def checks(d: dict) -> list:
    """[(section, OK / WARN / FAIL, what, detail)] from collect()'s data."""
    out = []
    add = lambda sec, lvl, what, detail: out.append((sec, lvl, what, detail))  # noqa: E731
    rows, info, env, cfg = d["rows"], d["inspect"], d["env"], d["config"].get("services", {})
    running = {r["service"] for r in rows}

    # 1 versions
    if not rows:
        add("versions", "FAIL", "containers", "no running containers of this compose project")
    stale, differ = SV.problems(rows)
    for r in rows:
        v = r["versions"] or {}
        cur = r["current"] and r["running"] == r["current"]
        ver = f", PRAYOGA {v.get('prayoga')}, SKFitter {v.get('skfitter')}" if r["versions"] else ""
        add("versions", "FAIL" if r["service"] in stale else "OK", r["service"],
            f"{r['image']} - " + ("its current image" if cur else "OLD IMAGE" if r["current"] else "image unknown") + ver)
    for k, by in differ.items():
        add("versions", "FAIL", k, "differs between services: " + "; ".join(
            f"{v}: {', '.join(s)}" for v, s in sorted(by.items(), key=lambda kv: str(kv[0]))))
    if stale:
        add("versions", "FAIL", "recreate", " ".join(SV.fix_command(d["compose"], stale)))

    # 5 Docker's VM (first: the limits are judged against it)
    ncpu, mem = d["docker"].get("NCPU"), d["docker"].get("MemTotal")
    if ncpu and mem:
        add("docker", "OK", "Docker's VM", f"{ncpu} CPUs, {gib(mem)}")
    else:
        add("docker", "WARN", "Docker's VM", "docker info gave no CPUs / memory")

    # 2 limits
    total, unknown = 0, []
    for s in sorted(running):
        hc = info.get(s, {}).get("HostConfig") or {}
        have, cpus = hc.get("Memory") or 0, _cpus(info.get(s, {}))
        want = to_bytes((cfg.get(s) or {}).get("mem_limit"))
        key = ENV_MEMORY.get(s)
        src = (f"; {key}={env[key]} in .env" if key and key in env else f"; {key} not in .env (default)" if key else "")
        detail = f"memory {gib(have) if have else 'no limit'}, CPUs {cpus if cpus else 'all'}{src}"
        if s in JOB_WORKERS:
            if not have:
                add("limits", "WARN", s, detail + " - a job worker without a memory limit can fill Docker's VM")
                unknown.append(s)
            elif want and want != have:
                add("limits", "WARN", s, detail + f" - the compose file / .env give {gib(want)} now: recreate it "
                    f"(up -d --force-recreate --no-deps {s})")
            else:
                add("limits", "OK", s, detail)
            total += have
        else:
            add("limits", "OK", s, detail)
    if mem and not unknown and total:
        budget = mem - HEADROOM
        add("limits", "WARN" if total > budget else "OK", "job workers together",
            f"{gib(total)} of limits ({' + '.join(s for s in JOB_WORKERS if s in running)}) against "
            f"{gib(budget)} (Docker's {gib(mem)} minus 5 GiB)"
            + (" - lower WORKER_MEMORY / QE_MEMORY / QE_SMALL_MEMORY (docs/guide/INSTALL.md, memory profiles)"
               if total > budget else ""))
    qe_cpus_set = _int(_env(info.get("api", {})).get("PRAYOGA_QE_CPUS"))
    qe_cpus = _cpus(info.get("worker-qe", {}))
    if "worker-qe" in running and qe_cpus_set and qe_cpus and abs(qe_cpus - qe_cpus_set) > 0.01:
        add("limits", "WARN", "QE_CPUS", f"the api's Check assumes {qe_cpus_set} CPUs, worker-qe has {qe_cpus:g}")

    # 3 worker
    if "worker" in running:
        w = info.get("worker", {})
        e = _env(w)
        conc = _int(_cmd_option((w.get("Config") or {}).get("Cmd") or [], "--concurrency"))
        wb = _int(e.get("PRAYOGA_WB_THREADS"), 1)
        cpus = _cpus(w) or ncpu
        blas = ", ".join(f"{k}={e[k]}" for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS") if k in e)
        detail = (f"WB_THREADS {wb} x concurrency {conc if conc else '?'} on {cpus if cpus else '?'} CPUs"
                  + (f"; {blas}" if blas else "; BLAS threads not set"))
        over = conc and cpus and wb * conc > cpus
        add("worker", "WARN" if over else "OK", "threads", detail + (
            " - more threads than CPUs: lower WB_THREADS or WORKER_CONCURRENCY" if over else ""))

    # 4 QE
    api_env = _env(info.get("api", {}))
    qe_on = api_env.get("PRAYOGA_QE_AVAILABLE", "").lower() == "true"
    small_min = _int(api_env.get("PRAYOGA_QE_SMALL_MINUTES"), 0)
    if qe_on and "worker-qe" not in running:
        add("qe", "FAIL", "worker-qe", "QE_AVAILABLE=true but no worker-qe runs (start with --profile qe)")
    if not qe_on and "worker-qe" not in running:
        add("qe", "OK", "QE", "off (QE_AVAILABLE not true, no QE worker)")
    if small_min > 0 and "worker-qe-small" not in running:
        add("qe", "WARN", "QE_SMALL_MINUTES", f"{small_min}: runs up to {small_min} min go to the small queue, but no "
            "worker-qe-small runs - set PRAYOGA_QE_SMALL_MINUTES=0 (a server) or start it")
    for s in QE_WORKERS:
        if s not in running:
            continue
        e = _env(info.get(s, {}))
        nprocs = _int(e.get("PRAYOGA_QE_NPROCS"))
        cpus = _cpus(info.get(s, {})) or ncpu
        extra = (f", small queue {e.get('PRAYOGA_QE_SMALL_NPROCS', '?')} processes, up to "
                 f"{e.get('PRAYOGA_QE_SMALL_MINUTES', '?')} min") if s == "worker-qe" else ""
        over = nprocs and cpus and nprocs > cpus
        add("qe", "WARN" if over else "OK", f"{s} processes", f"QE_NPROCS {nprocs} on {cpus} CPUs{extra}"
            + (" - more MPI processes than CPUs" if over else ""))
        p = d["probes"].get(s)
        if p is None:
            add("qe", "FAIL", f"{s} image", "could not look inside (docker exec python failed)")
            continue
        missing = [x for x, ok in p["programs"].items() if not ok]
        add("qe", "FAIL" if missing else "OK", f"{s} programs",
            ("missing: " + ", ".join(missing)) if missing else ", ".join(QE_PROGRAMS))
        want = _int(e.get("PRAYOGA_QE_NATX"))
        lim = p.get("limits")
        if lim is None:
            add("qe", "WARN", f"{s} natx", f"no {QE_LIMITS_FILE} (an image from before 22 Dec 2026: rebuild it)")
        elif want is not None and _int(lim.get("natx")) != want:
            add("qe", "FAIL", f"{s} natx", f"the image has natx {lim.get('natx')}, PRAYOGA_QE_NATX says {want} - "
                "rebuild with QE_NATX (build argument) or set PRAYOGA_QE_NATX to the image's value")
        else:
            add("qe", "OK", f"{s} natx", f"{lim.get('natx')} ({lim.get('source', '')})".strip())
    for s in QE_WORKERS + ("api",):
        if s not in running or not d["probes"].get(s):
            continue
        mods = d["probes"][s]["modules"]
        missing = [m for m, v in mods.items() if not v]
        add("qe", "FAIL" if missing else "OK", f"{s} phonopy / symfc",
            ("missing: " + ", ".join(missing)) if missing else ", ".join(f"{m} {v}" for m, v in mods.items()))
    return out


def report(rows: list, live) -> str:
    out, last = [], None
    for sec, lvl, what, detail in rows:
        if sec != last:
            out.append(f"\n[{sec}]"); last = sec
        out.append(f"{lvl:4}  {what}: {detail}")
    fails = sum(1 for r in rows if r[1] == "FAIL")
    out.append(f"\n{len(rows)} checks: {fails} failed, {sum(1 for r in rows if r[1] == 'WARN')} warnings")
    out.append("\n[live_check (api)]")
    if live is None:
        out.append("FAIL  live_check: no api container")
    else:
        out.append(live["output"].rstrip() or f"(no output, exit {live['returncode']})")
    return "\n".join(out).lstrip("\n")


def main(argv=None, run=SV._run) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--compose", default=LOCAL, help=f"the docker compose command of the stack (default: {LOCAL}); "
                    "add --profile qe when the QE workers run")
    ap.add_argument("--json", metavar="FILE", help="also write the report as JSON to this file")
    a = ap.parse_args(argv)
    compose = shlex.split(a.compose)
    d = collect(compose, run)
    rows = checks(d)
    print(report(rows, d["live"]))
    failed = any(r[1] == "FAIL" for r in rows) or d["live"] is None or d["live"]["returncode"] != 0
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"compose": " ".join(compose),
                       "checks": [{"section": s, "level": l, "what": w, "detail": t} for s, l, w, t in rows],
                       "docker": {"NCPU": d["docker"].get("NCPU"), "MemTotal": d["docker"].get("MemTotal")},
                       "live_check": d["live"], "failed": bool(failed)}, f, indent=1, ensure_ascii=False)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
