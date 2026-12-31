# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Export the runs of the defect illustrative projects (tools/dft_pilot/run_defect_examples.py, and MoS2 V_S from the
D-2 / D-3 pilots) for examples/dft/ (tools/dft_pilot/make_defect_examples.py builds the folders from the zip).

Runs inside the API container for the user who made the runs; writes /tmp/defect-examples.zip with, per case, a folder
per run (its files, its recipe - the relaxed one when it was relaxed -, its summary) and the case's results file:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/export_defect_examples.py api:/tmp/export_defect_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_defect_examples.py --user you@example.org
    docker compose -f deploy/docker-compose.local.yml cp api:/tmp/defect-examples.zip build/defect-examples.zip

The sizes are listed at the end (the band-path projections of a 127-atom cell are the largest file).
"""
import argparse
import json
import os
import sys
import zipfile

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

NAMES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_dos.json",
         "qe_defect_states.json", "qe_relaxed.yaml", "provenance.json")
# case -> (project, {seed prefix or seed: role}); the first run is the one the illustrative project shows
CASES = {
    "al_v": ("Defect illustrative projects", ["ex_al_v_q0", "ex_al_v_host"]),
    "si_v": ("Defect illustrative projects", ["ex_si_v_q0", "ex_si_v_qp1", "ex_si_v_host"]),
    "si_v216": ("Defect illustrative projects", ["ex_si_v216_q0", "ex_si_v216_qp1", "ex_si_v216_host",
                                                 "ex_si_v216_q0_m0", "ex_si_v216_qp1_m1"]),
    "nv": ("Defect illustrative projects", ["ex_nv_qm1", "ex_nv_host", "ex_nv_ref_n"]),
    "cu_v": ("Defect illustrative projects", ["ex_cu_v_q0", "ex_cu_v_host"]),
    "mos2_vs": ("D-2 defect states", ["d2_mos2_vs", "d2_host_mos2", "d3_ref_mo", "d3_ref_s"]),
}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="/tmp/defect-examples.zip")
    args = ap.parse_args(argv)
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project, StoredFile, User
    from prayoga_server.storage import get_storage
    st = get_storage()
    wanted = [x for x in args.only.split(",") if x]
    sizes = {}
    with session_factory()() as s, zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as z:
        u = s.query(User).filter(User.email == args.user).first()
        if u is None:
            raise SystemExit(f"no user {args.user}")
        for case, (pname, seeds) in CASES.items():
            if wanted and case not in wanted:
                continue
            p = s.query(Project).filter(Project.owner_id == u.id, Project.product == "dft", Project.name == pname).first()
            if p is None:
                print(f"{case}: no project {pname!r} - skipped", file=sys.stderr)
                continue
            jobs = s.query(Job).filter(Job.project_id == p.id, Job.status == "succeeded").order_by(Job.created_at).all()
            newest = {}
            for j in jobs:
                seed = (j.result or {}).get("seed") or (j.params or {}).get("seed") or ""
                newest[seed] = j
            missing = [x for x in seeds if x not in newest]
            if missing:
                print(f"{case}: no finished run {', '.join(missing)} - skipped", file=sys.stderr)
                continue
            for seed in seeds:
                j = newest[seed]
                files = (j.result or {}).get("qe_files") or {}
                for name in NAMES:
                    f = s.get(StoredFile, files.get(name) or "")
                    if f is None or f.status != "ready":
                        continue
                    data = st.get_bytes(f.key)
                    z.writestr(f"{case}/{seed}/{name}", data)
                    sizes[f"{case}/{seed}/{name}"] = len(data)
                recipe = (j.result or {}).get("relaxed_recipe") or (j.params or {}).get("recipe")
                z.writestr(f"{case}/{seed}/recipe.json", json.dumps(recipe, indent=1))
                z.writestr(f"{case}/{seed}/summary.json", json.dumps({"job_id": j.id, "seed": seed,
                                                                      "qe": (j.result or {}).get("qe"),
                                                                      "meta": (j.result or {}).get("meta"),
                                                                      "warnings": (j.result or {}).get("warnings")},
                                                                     indent=1))
                print(f"{case}/{seed}: {j.id} ({len(files)} files)", file=sys.stderr)
            res = s.query(StoredFile).filter(StoredFile.project_id == p.id, StoredFile.name ==
                                             f"defect_examples_{case}.json").order_by(StoredFile.created_at.desc()).first()
            if res is not None:
                z.writestr(f"{case}/results.json", st.get_bytes(res.key))
    big = sorted(sizes.items(), key=lambda kv: -kv[1])[:8]
    print("largest: " + ", ".join(f"{k} {v / 1e6:.1f} MB" for k, v in big), file=sys.stderr)
    print(f"written {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
