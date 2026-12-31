# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""After an upgrade: does every running PRAYOGA container run the image just built, and do all of them report the same
PRAYOGA and SKFitter versions?

    python tools/stack_versions.py                                    # the local stack (deploy/docker-compose.local.yml)
    python tools/stack_versions.py --compose "docker compose -f deploy/docker-compose.yml --env-file deploy/.env"
    python tools/stack_versions.py --fix                              # recreate the containers on an old image, check again

It lists the compose project's running containers - also those of the `qe` profile (worker-qe, worker-qe-small),
which `up -d --build` without `--profile qe` neither rebuilds nor recreates - with the image each one runs against
the image its tag names now, and, in the Python services, prayoga_core's and SKFitter's versions. Exit 0 when every
container runs its current image and the versions agree; 1 otherwise, with the command that recreates the stale
containers (--fix runs it: `up -d --force-recreate --no-deps <services>`, the profile services with `--profile qe`).
Found on the Windows stack, 10 Dec 2026: worker-qe / worker-qe-small kept an 11-day-old image (SKFitter 1.1.4) after
the rebuild. Needs only the docker CLI; deploy/update.sh runs it after an update."""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys

LOCAL = "docker compose -f deploy/docker-compose.local.yml"
PROFILE_SERVICES = {"worker-qe", "worker-qe-small"}         # the "qe" profile of both compose files
PROBE = ("import json, importlib, importlib.metadata as m\n"
         "def mod(n):\n"
         "    try:\n"
         "        return getattr(importlib.import_module(n), '__version__', None)\n"
         "    except Exception:\n"
         "        return None\n"
         "def dist(d):\n"
         "    try:\n"
         "        return m.version(d)\n"
         "    except Exception:\n"
         "        return None\n"
         "print(json.dumps({'prayoga': mod('prayoga_server') or mod('prayoga_core') or dist('prayoga-core'),\n"
         "                  'skfitter': dist('skfitter') or mod('skfitter')}))")


def _run(cmd: list) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout


def containers(compose: list, run=_run) -> list:
    """[{service, id, image (tag), running (image id), current (image id of the tag now), versions}] of the compose
    project's running containers, profile services included."""
    project = json.loads(run(compose + ["config", "--format", "json"]))["name"]
    rows = []
    for line in run(["docker", "ps", "--filter", f"label=com.docker.compose.project={project}",
                     "--format", "{{.ID}}"]).split():
        info = json.loads(run(["docker", "inspect", line]))[0]
        service = (info.get("Config", {}).get("Labels") or {}).get("com.docker.compose.service", "?")
        tag = info.get("Config", {}).get("Image", "")
        try:
            current = json.loads(run(["docker", "image", "inspect", tag]))[0]["Id"]
        except (subprocess.CalledProcessError, IndexError, KeyError, ValueError):
            current = None
        try:
            versions = json.loads(run(["docker", "exec", line, "python", "-c", PROBE]).strip().splitlines()[-1])
        except (subprocess.CalledProcessError, IndexError, ValueError, FileNotFoundError):
            versions = None                                  # not a Python service (postgres, redis, web, caddy, ...)
        rows.append({"service": service, "id": line, "image": tag, "running": info.get("Image"), "current": current,
                     "versions": versions})
    return sorted(rows, key=lambda r: r["service"])


def problems(rows: list) -> tuple:
    """(stale services, version disagreements)."""
    stale = sorted({r["service"] for r in rows if r["current"] and r["running"] != r["current"]})
    seen: dict = {}
    for r in rows:
        for k, v in (r["versions"] or {}).items():
            seen.setdefault(k, {}).setdefault(v, []).append(r["service"])
    differ = {k: by for k, by in seen.items() if len(by) > 1}
    return stale, differ


def fix_command(compose: list, stale: list) -> list:
    profile = ["--profile", "qe"] if PROFILE_SERVICES & set(stale) and "--profile" not in compose else []
    return compose + profile + ["up", "-d", "--force-recreate", "--no-deps"] + stale


def report(rows: list) -> str:
    out = [f"{'service':<18} {'image':<32} {'on its current image':<20} {'PRAYOGA':<14} SKFitter"]
    for r in rows:
        cur = "yes" if r["current"] and r["running"] == r["current"] else ("no - OLD IMAGE" if r["current"] else "?")
        v = r["versions"] or {}
        out.append(f"{r['service']:<18} {r['image'][:32]:<32} {cur:<20} {str(v.get('prayoga', '-')):<14} "
                   f"{v.get('skfitter', '-') if r['versions'] else '-'}")
    return "\n".join(out)


def main(argv=None, run=_run) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--compose", default=LOCAL, help=f"the docker compose command of the stack (default: {LOCAL})")
    ap.add_argument("--fix", action="store_true", help="recreate the containers on an old image, then check again")
    a = ap.parse_args(argv)
    compose = shlex.split(a.compose)
    rows = containers(compose, run)
    if not rows:
        print("no running containers of this compose project")
        return 1
    print(report(rows))
    stale, differ = problems(rows)
    if stale and a.fix:
        cmd = fix_command(compose, stale)
        print("\nrecreating: " + " ".join(cmd))
        subprocess.run(cmd, check=True)
        rows = containers(compose, run)
        print(report(rows))
        stale, differ = problems(rows)
    for k, by in differ.items():
        print(f"\n{k} differs between services: " + "; ".join(f"{v}: {', '.join(s)}" for v, s in sorted(
            by.items(), key=lambda kv: str(kv[0]))))
    if stale:
        print(f"\non an old image: {', '.join(stale)}. Recreate them:\n  " + " ".join(fix_command(compose, stale))
              + "\n(or run this check with --fix)")
    if not stale and not differ:
        print("\nevery container runs its current image; PRAYOGA and SKFitter versions agree")
    return 1 if stale or differ else 0


if __name__ == "__main__":
    sys.exit(main())
