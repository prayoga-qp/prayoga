# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Export the runs of the TMD defect illustrative projects (tools/dft_pilot/run_tmd_defects.py) for examples/dft/
(tools/dft_pilot/make_tmd_defect_examples.py builds the folders from the zip).

Runs inside the API container for the user who made the runs; writes /tmp/tmd-defect-examples.zip with, per case, a folder
per run (its files, its recipe, its summary) and the case's results file:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/export_tmd_defect_examples.py api:/tmp/export_tmd_defect_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_tmd_defect_examples.py --user you@example.org
    docker compose -f deploy/docker-compose.local.yml cp api:/tmp/tmd-defect-examples.zip build/tmd-defect-examples.zip

The sizes are listed at the end.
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

NAMES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_defect_states.json",
         "qe_relaxed.yaml", "provenance.json")
# example -> (project, seeds: the first is the run the project shows, results: the run script's saved levels)
CASES = {
    "mos2": ("TMD defects", ["td_mos2_vs", "td_mos2_host", "td_mos2_os", "td_mos2bi_vs", "td_mos2bi_host"],
             ["mos2_vs", "mos2_os", "mos2bi_vs"]),
    "family": ("TMD defects", ["td_ws2_vs", "td_ws2_host", "td_mose2_vse", "td_mose2_host", "td_wse2_vse",
                               "td_wse2_host"], ["ws2_vs", "mose2_vse", "wse2_vse"]),
}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="/tmp/tmd-defect-examples.zip")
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
        for case, (pname, seeds, results) in CASES.items():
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
            for key in results:
                res = s.query(StoredFile).filter(StoredFile.project_id == p.id, StoredFile.name ==
                                                 f"tmd_defects_{key}.json").order_by(StoredFile.created_at.desc()).first()
                if res is not None:
                    z.writestr(f"{case}/results_{key}.json", st.get_bytes(res.key))
    big = sorted(sizes.items(), key=lambda kv: -kv[1])[:8]
    print("largest: " + ", ".join(f"{k} {v / 1e6:.1f} MB" for k, v in big), file=sys.stderr)
    print(f"written {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
