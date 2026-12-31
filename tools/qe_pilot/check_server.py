# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""QE-5 pilot: is this server ready to run Quantum ESPRESSO? Run it inside the api and the QE worker containers
(it needs nothing but the image; copy it in first, as the image has no tools/):

    docker compose -f deploy/docker-compose.local.yml cp tools/qe_pilot/check_server.py api:/tmp/check_server.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/check_server.py
    docker compose -f deploy/docker-compose.local.yml --profile qe cp tools/qe_pilot/check_server.py worker-qe:/tmp/check_server.py
    docker compose -f deploy/docker-compose.local.yml --profile qe exec -T worker-qe python -u /tmp/check_server.py

(on the pilot server: -f deploy/docker-compose.yml --env-file deploy/.env). Or directly, outside Docker:
python3 tools/qe_pilot/check_server.py --library deploy/pseudo

Prints the QE settings, the pseudopotential library, every ready-made recipe's checks with its size and rough run time,
and - where pw.x is installed (the QE worker) - Quantum ESPRESSO's version, whether it links libxc and whether MPI
starts the processes.
Ends with READY or NOT READY and what to fix.
"""
import json
import os
import shutil
import subprocess
import sys

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

problems = []


def say(msg=""):
    print(msg, flush=True)


def main(argv):
    for d in (os.path.join(os.getcwd(), "dft"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "dft")
              if "__file__" in globals() else ""):
        if d and os.path.isdir(d) and d not in sys.path:
            sys.path.insert(0, d)
    import prayoga_dft.qe as Q
    from prayoga_dft.qe_library import PseudoLibrary

    # settings: the server's when it is installed, else the command line
    folders, nprocs, available = None, 1, None
    try:
        from prayoga_server.config import get_settings
        s = get_settings()
        folders, nprocs, available = list(s.qe_pseudo_dirs), int(s.qe_nprocs), bool(s.qe_available)
        say(f"server settings: QE_AVAILABLE={available}  QE_NPROCS={nprocs}  pseudo folders={folders}")
        if not available:
            problems.append("QE_AVAILABLE is false: set it to true (deploy/.env, or QE_AVAILABLE=true before "
                            "docker compose) and start with --profile qe")
    except Exception as exc:  # noqa: BLE001 - outside the server image
        say(f"(no server settings here: {type(exc).__name__})")
    if "--library" in argv:
        folders = argv[argv.index("--library") + 1:]
    if "--np" in argv:
        nprocs = int(argv[argv.index("--np") + 1])
    folders = folders or ["/srv/pseudo"]

    lib = PseudoLibrary(folders)
    say(f"\npseudopotential library: {len(lib)} file(s) in {folders}")
    for w in lib.warnings:
        say(f"  library warning: {w}")
    if len(lib) == 0:
        problems.append("the pseudopotential library is empty: python3 tools/qe_pseudo/collect_pseudos.py "
                        "--from <your UPF folders> (or --download); the server picks the files up by itself")

    say(f"\nready-made recipes (without plan limits), rough time at {nprocs} process(es):")
    for t in Q.list_templates():
        r = Q.load_template(t["id"])
        issues = Q.check_recipe(r, pseudos=lib)
        errs = [i for i in issues if i.level == "error"]
        warns = [i for i in issues if i.level == "warning"]
        est = Q.estimate_size(r, lib)
        rough = Q.rough_seconds(est, nprocs)
        state = "READY" if not errs else "ERRORS"
        say(f"  {t['id']:15s} {state:6s} {len(warns)} warning(s)  ~{est.get('memory_mb') or 0:.0f} MB  "
            f"k {est.get('kpoints_scf_irr') or est.get('kpoints_scf')}+{est.get('kpoints_bands')}  "
            + (f"rough time {rough / 60:.1f} min" if rough else "no estimate"))
        for i in errs + warns:
            say(f"      {i.level}: {i.where}: {i.message}")
        if errs and t["id"] == "graphene_quick":
            problems.append("the quick test recipe (graphene_quick) cannot run: see its errors above")

    pw = shutil.which("pw.x")
    if pw:
        say(f"\nQuantum ESPRESSO: {pw}")
        try:  # libxc (the worker image compiles QE with it; QE_LIBXC=0 builds keep conda-forge's QE without it)
            libs = subprocess.run(["ldd", pw], capture_output=True, text=True, timeout=30).stdout
            xc = [ln.split()[0] for ln in libs.splitlines() if "libxc" in ln]
            say("  libxc: " + (", ".join(xc) if xc else "not linked (functionals of libxc are not available)"))
        except (OSError, subprocess.SubprocessError) as exc:
            say(f"  libxc: could not check ({type(exc).__name__})")
        mpirun = shutil.which("mpirun")
        if mpirun:
            v = subprocess.run([mpirun, "--version"], capture_output=True, text=True, timeout=30)
            say("  " + ((v.stdout or v.stderr).strip().splitlines() or ["?"])[0])
            n = max(2, nprocs)
            env = dict(os.environ)
            for k, val in {"OMPI_MCA_rmaps_base_oversubscribe": "true",
                           "PRTE_MCA_rmaps_default_mapping_policy": ":oversubscribe"}.items():
                env.setdefault(k, val)
            t = subprocess.run([mpirun, "-np", str(n), "hostname"], capture_output=True, text=True, timeout=60, env=env)
            if t.returncode == 0:
                say(f"  mpirun -np {n} hostname: ok")
            else:
                say(f"  mpirun -np {n} hostname FAILED (exit {t.returncode}):")
                for line in (t.stderr or t.stdout).strip().splitlines()[:12]:
                    say("    " + line)
                problems.append(f"MPI cannot start {n} processes in this container: QE jobs will run on one process "
                                "(slower). Send this output to Claude.")
        else:
            say("  no mpirun: QE runs on one process")
        say(f"  cores this container sees: {os.cpu_count()}"
            + (f", allowed: {len(os.sched_getaffinity(0))}" if hasattr(os, "sched_getaffinity") else ""))
    else:
        say("\n(pw.x not in this container: run this script in worker-qe too)")

    say("\n" + ("READY" if not problems else "NOT READY:"))
    for p in problems:
        say(f"  - {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
