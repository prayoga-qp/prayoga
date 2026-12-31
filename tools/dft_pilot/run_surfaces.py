# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The D-4 pilot: surfaces and adsorbates made with the surface builder and run through the server the way a user's
runs go, compared with experiment. The runs go into the user's DFT project "D-4 surfaces" (made if missing); a run
that already succeeded there is not run again (--rerun [seeds]). The runs of the chosen cases are submitted as the
plan's limit on jobs running or queued at once allows (the server runs QE_CONCURRENCY of them at a time).

Cases (--only):
- al111: Al(111), 1 x 1, 9 layers, both faces relaxed alike (the middle layer fixed; no dipole correction), the
  oriented bulk reference. Experiment: work function 4.24 - 4.26 eV (photoemission, Grepstad 1976); surface energy
  1.14 J/m^2 (liquid-metal surface tension, averaged over faces; Tyson and Miller). PBE: about 4.0 - 4.2 eV and
  0.7 - 0.8 J/m^2 for (111).
- cu111: Cu(111), 1 x 1, 9 layers, the same. Experiment: work function 4.94 eV (Gartland 1972); surface energy 1.79
  J/m^2 (averaged). PBE: about 4.7 - 4.9 eV and 1.2 - 1.3 J/m^2.
- pt111_o: O on Pt(111) p(2 x 2) (0.25 ML), 4 layers with the bottom two fixed (dipole correction), at the fcc and
  the hcp hollow; the clean slab and 1/2 O2. Experiment (LEED, STM): O sits in the fcc hollow. PBE: fcc below hcp by
  about 0.4 eV; E_ads(fcc) about -1.0 to -1.2 eV per O against 1/2 O2.
- pt111_co: CO on Pt(111) p(2 x 2), on top and in the fcc hollow; the clean slab and the CO molecule. Experiment:
  on top at low coverage (IR, LEED), E_ads about -1.4 to -1.5 eV (TPD). PBE puts it in the hollow - the "CO/Pt(111)
  puzzle" (Feibelman et al. 2001), a known error of semi-local functionals.

The bulk lattice constants are the experimental ones (PBE's are about 1 % larger). Runs inside the API container:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_surfaces.py api:/tmp/run_surfaces.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_surfaces.py --user you@example.org --dry-run

Options: --only al111,cu111, --dry-run (build and check: sizes and estimated times), --rerun [seeds], --protocol
(default balanced), --project NAME, --poll. The report goes to standard output and is saved in the project as
surfaces_report_<time>.md, the results per case as surfaces_<case>.json.
"""
import argparse
import datetime
import json
import sys
import time
import os

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

H = "0.0 0.0 0.0"


def fcc(a, el):
    h = a / 2
    return f"{el}\n1.0\n0.0 {h} {h}\n{h} 0.0 {h}\n{h} {h} 0.0\n{el}\n1\nDirect\n{H}\n"


CASES = {
    "al111": {"name": "Al(111): work function and surface energy", "bulk": fcc(4.0495, "Al"), "miller": [1, 1, 1],
              "layers": 9, "supercell": [1, 1], "fix": "middle", "fixed_layers": 1,
              "checks": {"work_function": [3.9, 4.5], "surface_energy": [0.5, 1.3]},
              "experiment": "work function 4.24 - 4.26 eV; surface energy 1.14 J/m^2 (face-averaged)"},
    "cu111": {"name": "Cu(111): work function and surface energy", "bulk": fcc(3.6149, "Cu"), "miller": [1, 1, 1],
              "layers": 9, "supercell": [1, 1], "fix": "middle", "fixed_layers": 1,
              "checks": {"work_function": [4.5, 5.2], "surface_energy": [1.0, 2.0]},
              "experiment": "work function 4.94 eV; surface energy 1.79 J/m^2 (face-averaged)"},
    "pt111_o": {"name": "O on Pt(111) p(2x2): the site", "bulk": fcc(3.9242, "Pt"), "miller": [1, 1, 1], "layers": 4,
                "supercell": [2, 2], "fix": "bottom", "fixed_layers": 2,
                "adsorbates": {"o_fcc": [{"species": "O", "site": "fcc-1"}], "o_hcp": [{"species": "O", "site": "hcp-1"}]},
                "refs": ["O"], "checks": {"lowest": "o_fcc"},
                "experiment": "O in the fcc hollow (LEED, STM); PBE: fcc below hcp by about 0.4 eV"},
    "pt111_co": {"name": "CO on Pt(111) p(2x2): the CO/Pt(111) puzzle", "bulk": fcc(3.9242, "Pt"), "miller": [1, 1, 1],
                 "layers": 4, "supercell": [2, 2], "fix": "bottom", "fixed_layers": 2,
                 "adsorbates": {"co_top": [{"species": "CO", "site": "ontop-1"}],
                                "co_fcc": [{"species": "CO", "site": "fcc-1"}]},
                 "refs": ["CO"], "checks": {"report_lowest": True},
                 "experiment": "CO on top, E_ads about -1.4 to -1.5 eV (TPD); PBE prefers the hollow (a known error)"},
}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class Api:
    def __init__(self, client):
        self.c = client

    def call(self, method, path, body=None):
        r = self.c.request(method, "/api" + path, json=body)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text
            raise RuntimeError(f"{method} {path}: {r.status_code} {detail}")
        return r.json() if r.content else None


def client_for(email, app=None):
    from fastapi import Depends
    from fastapi.testclient import TestClient
    from prayoga_server.auth import current_user
    from prayoga_server.db import get_db, session_factory
    from prayoga_server.models import User
    if app is None:
        from prayoga_server.main import app
    with session_factory()() as s:
        if s.query(User).filter(User.email == email).first() is None:
            raise SystemExit(f"no user {email} on this site: log in once on the web page first")

    def me(db=Depends(get_db)):
        return db.query(User).filter(User.email == email).first()
    app.dependency_overrides[current_user] = me
    return TestClient(app)


def project_id(api, name):
    for p in api.call("GET", "/projects"):
        if p.get("product") == "dft" and p.get("name") == name:
            return p["id"]
    return api.call("POST", "/projects", {"product": "dft", "name": name})["id"]


def plan(api, key, c, args, pid):
    """[(seed, kind, recipe)] of a case: the slab (and its bulk reference), or the clean slab with the case's
    adsorbates, the clean reference and the gas references - all with the same cutoffs."""
    bulk = api.call("POST", "/dft/structure/read", {"text": c["bulk"], "filename": "POSCAR", "cell": "primitive",
                                                   "spin": "none", "source": "D-4 pilot", "protocol": args.protocol})["recipe"]
    b = api.call("POST", "/dft/surfaces/build", {
        "recipe": bulk, "miller": c["miller"], "layers": c["layers"], "vacuum": 20.0, "supercell": c["supercell"],
        "fix": c["fix"], "fixed_layers": c["fixed_layers"], "relax": {}, "project_id": pid})
    slab, notes = b["recipe"], list(b["notes"])
    out = []
    if not c.get("adsorbates"):
        slab["name"] = c["name"].split(":")[0] + " slab"
        ref = api.call("POST", "/dft/surfaces/reference", {"recipe": slab, "kind": "bulk", "project_id": pid})["recipe"]
        out += [(f"s_{key}_slab", "slab", slab), (f"s_{key}_bulk", "oriented bulk", ref)]
        return out, notes
    ads = {}
    for name, items in c["adsorbates"].items():
        r = api.call("POST", "/dft/surfaces/adsorbate", {"recipe": slab, "adsorbates": items, "relax": {},
                                                         "project_id": pid})
        ads[name] = r["recipe"]
        notes.append(f"{name}: " + r["notes"][0])
    first = next(iter(ads.values()))
    clean = api.call("POST", "/dft/surfaces/reference", {"recipe": first, "kind": "clean", "project_id": pid})["recipe"]
    refs = {sp: api.call("POST", "/dft/surfaces/reference", {"recipe": first, "kind": "molecule", "species": sp,
                                                             "project_id": pid})["recipe"] for sp in c["refs"]}
    # one cutoff for all (the adsorbates' elements may raise it): the energies must be comparable
    every = list(ads.values()) + [clean] + list(refs.values())
    ew = max(float(r["cutoffs"]["ecutwfc"]) for r in every)
    er = max(float(r["cutoffs"].get("ecutrho") or 4 * r["cutoffs"]["ecutwfc"]) for r in every)
    for r in every:
        r["cutoffs"] = {"ecutwfc": ew, "ecutrho": er}
    notes.append(f"cutoffs {ew:g} / {er:g} Ry for every run of the case")
    for name, r in ads.items():
        out.append((f"s_{key}_{name}", name, r))
    out.append((f"s_{key}_clean", "clean slab", clean))
    for sp, r in refs.items():
        out.append((f"s_{key}_ref_{sp.lower()}", f"{sp} reference", r))
    return out, notes


def wait_all(api, ids, poll, pending=(), pid=None):
    """Wait for the jobs ``ids`` {seed: job id}; ``pending`` [(seed, recipe)] are submitted as the plan's limit on
    jobs running or queued at once allows (a refused submission waits for a job to finish)."""
    last = {}
    pending = list(pending)
    while True:
        while pending:
            seed, rec = pending[0]
            try:
                ids[seed] = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                                       "params": {"recipe": rec, "seed": seed}})["id"]
            except RuntimeError as exc:
                if " 403 " not in str(exc) and " 429 " not in str(exc):
                    raise
                if seed not in last:
                    log(f"  {seed}: waiting for a free job slot ({str(exc)[:120]})")
                    last[seed] = "waiting"
                break
            log(f"  {seed}: job {ids[seed]}")
            pending.pop(0)
        alive = 0
        for seed, jid in ids.items():
            j = api.call("GET", f"/jobs/{jid}")
            msg = f"{j['status']} {round(100 * (j.get('progress') or 0))} % {j.get('message') or ''}"
            if msg != last.get(seed):
                log(f"  {seed}: {msg}")
                last[seed] = msg
            if j["status"] not in ("succeeded", "failed", "cancelled"):
                alive += 1
        if not alive and not pending:
            return {seed: api.call("GET", f"/jobs/{jid}") for seed, jid in ids.items()}
        time.sleep(poll)


def judge(api, key, c, jobs):
    ch, out, ok, res = c["checks"], [], True, {}
    if not c.get("adsorbates"):
        slab = jobs[f"s_{key}_slab"]
        w = api.call("GET", f"/dft/runs/{slab['id']}/work_function")
        wf = w["work_function"]
        res["work_function"] = wf
        out.append(f"work function {wf['work_function_top_eV']:.3f} eV (top) / {wf['work_function_bottom_eV']:.3f} eV "
                   f"(bottom); vacuum flat to {max(wf['plateaus']['top']['spread_eV'], wf['plateaus']['bottom']['spread_eV']):.3f} eV")
        lo, hi = ch["work_function"]
        ok &= lo <= wf["work_function_eV"] <= hi
        g = api.call("POST", "/dft/surfaces/energy", {"slab_job": slab["id"], "bulk_job": jobs[f"s_{key}_bulk"]["id"]})
        res["surface_energy"] = g
        out.append(f"surface energy {g['relaxed_J_m2']:.3f} J/m^2 ({g['faces']}; unrelaxed {g['unrelaxed_J_m2']:.3f}), "
                   f"relaxation {g['relaxation_eV']:+.4f} eV")
        lo, hi = ch["surface_energy"]
        ok &= lo <= g["relaxed_J_m2"] <= hi
        rel = ((slab.get("result") or {}).get("qe") or {}).get("relax") or {}
        out.append(f"relaxation: {rel.get('bfgs_steps')} BFGS steps, largest move {rel.get('max_displacement_A', 0):.3f} A")
        return bool(ok), out, res
    e = {}
    for name in c["adsorbates"]:
        a = api.call("POST", "/dft/surfaces/adsorption", {"job_id": jobs[f"s_{key}_{name}"]["id"],
                                                          "clean_job": jobs[f"s_{key}_clean"]["id"],
                                                          "references": {sp: jobs[f"s_{key}_ref_{sp.lower()}"]["id"]
                                                                         for sp in c["refs"]}})
        e[name] = a
        out.append(f"{name}: E_ads {a['adsorption_eV']:+.3f} eV" + (f", work function change "
                                                                   f"{a['work_function_change_eV']:+.3f} eV"
                                                                   if a.get("work_function_change_eV") is not None else "")
                   + ("; " + "; ".join(a["warnings"]) if a["warnings"] else ""))
    res["adsorption"] = e
    lowest = min(e, key=lambda k: e[k]["adsorption_eV"])
    names = sorted(e, key=lambda k: e[k]["adsorption_eV"])
    out.append(f"lowest: {lowest}" + (f" by {e[names[1]]['adsorption_eV'] - e[lowest]['adsorption_eV']:.3f} eV"
                                     if len(names) > 1 else ""))
    if ch.get("lowest"):
        ok &= lowest == ch["lowest"]
    return bool(ok), out, res


def main(argv=None, app=None):
    ap = argparse.ArgumentParser(description="the D-4 pilot: surfaces and adsorbates")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="cases, comma separated: " + ",".join(CASES))
    ap.add_argument("--project", default="D-4 surfaces")
    ap.add_argument("--protocol", default="balanced", choices=("fast", "balanced", "precise"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", nargs="?", const="all", default="")
    ap.add_argument("--poll", type=float, default=30.0)
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    import prayoga_dft.qe as Q
    from prayoga_server.config import get_settings
    api = Api(client_for(args.user, app))
    status = api.call("GET", "/dft")
    if not status["allowed"]:
        raise SystemExit(f"{args.user} may not run Quantum ESPRESSO here")
    if not status["available"] and not args.dry_run:
        raise SystemExit("Quantum ESPRESSO is not available on this server")
    wanted = [x for x in args.only.split(",") if x]
    unknown = set(wanted) - set(CASES)
    if unknown:
        raise SystemExit(f"unknown case(s): {', '.join(sorted(unknown))}")
    pid = project_id(api, args.project)
    done = {}
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):
        if r["status"] == "succeeded" and r["seed"] not in done:
            done[r["seed"]] = r["job_id"]
    rows, total, todo = [], 0.0, []
    for key, c in CASES.items():
        if wanted and key not in wanted:
            continue
        row = {"id": key, "name": c["name"], "experiment": c["experiment"], "runs": []}
        rows.append(row)
        log(f"\n== {c['name']}")
        try:
            runs, notes = plan(api, key, c, args, pid)
            row["notes"] = notes
            for seed, kind, rec in runs:
                chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
                if not chk.get("ok"):
                    raise RuntimeError(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
                est = Q.rough_seconds(chk.get("estimate") or {}, status.get("nprocs") or 1) or 0.0
                total += est
                row["runs"].append({"seed": seed, "kind": kind, "atoms": len(rec["structure"]["atoms"]),
                                    "estimate_s": round(est, 1)})
                log(f"  {seed} ({kind}): {len(rec['structure']['atoms'])} atoms, estimated {est / 3600:.2f} h")
                todo.append((row, seed, rec))
            for n in notes:
                log(f"    {n}")
        except Exception as exc:  # noqa: BLE001
            row["status"], row["error"] = "error", str(exc)
            log(f"  error: {exc}")
    ids, pending = {}, []
    if not args.dry_run:
        for row, seed, rec in todo:
            again = args.rerun == "all" or seed in args.rerun.split(",")
            if seed in done and not again:
                ids[seed] = done[seed]
            else:
                pending.append((seed, rec))
        jobs = wait_all(api, ids, args.poll, pending, pid)
        for row in rows:
            if row.get("status") == "error":
                continue
            mine = {x["seed"]: jobs[x["seed"]] for x in row["runs"]}
            for x in row["runs"]:
                j = mine[x["seed"]]
                x.update(job_id=j["id"], status=j["status"],
                         seconds=((j.get("result") or {}).get("qe") or {}).get("seconds"))
            bad = [s for s, j in mine.items() if j["status"] != "succeeded"]
            if bad:
                row["status"], row["error"] = "error", "; ".join(f"{s} {mine[s]['status']}: "
                                                                 f"{(mine[s].get('error') or '')[:200]}" for s in bad)
                continue
            key = row["id"]
            try:
                row["ok"], row["summary"], res = judge(api, key, CASES[key], mine)
                row["status"] = "succeeded"
                res.update({"case": key, "experiment": CASES[key]["experiment"], "runs": row["runs"],
                            "summary": row["summary"]})
                if not args.no_save:
                    save(pid, args.user, f"surfaces_{key}.json", json.dumps(res, indent=1).encode(), "application/json")
                log(f"  {key}: {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
            except Exception as exc:  # noqa: BLE001
                row["status"], row["error"] = "error", str(exc)
    else:
        for row in rows:
            row.setdefault("status", "checked")
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "project": args.project, "protocol": args.protocol, "nprocs": status.get("nprocs"),
            "estimated_h": round(total / 3600, 2)}
    lines = [f"# D-4 surfaces: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, protocol {meta['protocol']}, "
             f"{meta['nprocs']} MPI process(es), project \"{meta['project']}\"; estimated {meta['estimated_h']} h in all", "",
             "| Case | Check | Runs (real / estimated, h) | Status |", "| --- | --- | --- | --- |"]
    for r in rows:
        runs = "; ".join(f"{x['seed']} {(x.get('seconds') or 0) / 3600:.2f} / {x['estimate_s'] / 3600:.2f}" for x in r["runs"])
        lines.append(f"| {r['name']} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} | {runs} | "
                     f"{r.get('status')}{(': ' + r['error'][:300]) if r.get('error') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['name']}** (experiment: {r['experiment']})", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    print("```json\n" + json.dumps({"meta": meta, "rows": rows}, indent=1, default=str) + "\n```")
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"surfaces_report_{stamp}.md", text.encode(), "text/markdown")
    return 0


def save(pid, user_email, name, data, content_type):
    from prayoga_server.db import session_factory
    from prayoga_server.models import StoredFile, User, new_id
    from prayoga_server.storage import get_storage, object_key
    with session_factory()() as s:
        u = s.query(User).filter(User.email == user_email).one()
        fid = new_id()
        key = object_key(u.id, pid, fid, name)
        get_storage().put_bytes(key, data, content_type)
        s.add(StoredFile(id=fid, owner_id=u.id, project_id=pid, kind="input", name=name, key=key, size=len(data),
                         content_type=content_type, status="ready"))
        s.commit()


if __name__ == "__main__":
    sys.exit(main())
