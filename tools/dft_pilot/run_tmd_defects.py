# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Defects in TMD layers (illustrative projects): chalcogen vacancies in MoS2 (monolayer and bilayer), MoSe2, WS2
and WSe2, and O on an S site of MoS2 - their localised levels in the gap against the host's band edges. Each defect
is made with the Defects tab's builder from the host layer (balanced protocol, the experimental structure), in a 5 x 5
supercell, relaxed (at Gamma, its own run; then the SCF, bands and projections at 3 x 3 x 1 from the relaxed
positions), with its host reference (the perfect supercell with the same settings) for the band edges. The
runs go into the user's DFT project "TMD defects" (made if missing); a run that already succeeded there is not run
again (--rerun [seeds]); runs are submitted as the plan's limit on jobs at once allows.

Cases (--only):
- mos2_vs: S vacancy in monolayer MoS2 (74 atoms). PBE (e.g. Komsa and Krasheninnikov 2015): an occupied level near
  the valence top and an empty, doubly degenerate level about 0.5 eV below the conduction band, on the three Mo next
  to the vacancy (Mo d); no moment. Experiment: the commonest point defect of MoS2 layers (STEM).
- mos2_os: O on an S site of monolayer MoS2 (74 atoms). O is isovalent with S: no deep level in the gap. Experiment
  (Barja et al. 2019, STM + nc-AFM): many of the "S vacancies" seen in the microscope are O substitutions, which show
  no in-gap state - the vacancy's states are what tells them apart.
- mos2bi_vs: S vacancy in bilayer MoS2 (2H, 149 atoms), on an outer face; the atoms within 7 Angstrom of the
  vacancy relaxed. The vacancy's levels stay in the gap, but the bilayer's gap is smaller and indirect: the empty
  level sits closer to the conduction band.
- mose2_vse, ws2_vs, wse2_vse: the chalcogen vacancy in monolayer MoSe2, WS2, WSe2 (74 atoms each): the same pattern
  across the family. Spin-orbit coupling (which splits the empty level in WS2 by about 0.25 eV in STM, Schuler et al.
  2019) is not in these runs: the defect levels are read for runs without non-collinear spins.

Runs inside the API container:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_tmd_defects.py api:/tmp/run_tmd_defects.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_tmd_defects.py --user you@example.org --dry-run

Options: --only mos2_vs,mos2_os, --dry-run, --rerun [seeds], --project NAME, --poll, --kmesh (default 3, the
supercell's k-mesh n x n x 1), --path-points (default 9: the builder's path of about 40 points shortened - the
folded bands of a 5 x 5 supercell are nearly flat, and the bands step was most of the estimated time). The report goes to standard output and is saved in the project as
tmd_defects_report_<time>.md, the results per case as tmd_defects_<case>.json.
"""
import argparse
import datetime
import json
import math
import sys
import time
import os

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

T1, T2 = "0.3333333333 0.6666666667", "0.6666666667 0.3333333333"


def monolayer(name, M, X, a, h, c=20.0):
    return (f"{name}\n1.0\n{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n{M} {X}\n1 2\nDirect\n"
            f"{T2} 0.5\n{T1} {0.5 + h / c:.10f}\n{T1} {0.5 - h / c:.10f}\n")


def bilayer(name, M, X, a, h, d, c=28.0):
    """2H bilayer; the chalcogens in the order: layer 1 outer (bottom), layer 1 inner, layer 2 inner, layer 2 outer."""
    z1, z2 = (c - d) / 2, (c + d) / 2
    f = lambda z: f"{z / c:.10f}"  # noqa: E731
    return (f"{name}\n1.0\n{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n{M} {X}\n2 4\nDirect\n"
            f"{T2} {f(z1)}\n{T1} {f(z2)}\n"
            f"{T1} {f(z1 - h)}\n{T1} {f(z1 + h)}\n{T2} {f(z2 - h)}\n{T2} {f(z2 + h)}\n")


# experimental bulk structures: a, c (A), chalcogen height above the metal plane (A)
TMD = {"MoS2": ("Mo", "S", 3.160, 12.294, 1.586), "MoSe2": ("Mo", "Se", 3.288, 12.927, 1.667),
       "WS2": ("W", "S", 3.153, 12.323, 1.577), "WSe2": ("W", "Se", 3.282, 12.960, 1.672)}

# host: (formula, "mono" | "bi"); site: the host atom (1-based) the operation acts on; checks: see judge()
HOSTS = {"mos2": ("MoS2", "mono"), "mos2bi": ("MoS2", "bi"), "mose2": ("MoSe2", "mono"), "ws2": ("WS2", "mono"),
         "wse2": ("WSe2", "mono")}
CASES = {
    "mos2_vs": {"name": "MoS2 monolayer: S vacancy", "host": "mos2", "ops": [{"kind": "vacancy", "site": 2}],
                "relax": {}, "checks": {"empty_in_gap": 1, "element": "Mo", "moment": 0.2},
                "expected": "an empty Mo-d level in the gap, about 0.5 eV below the conduction band; no moment"},
    "mos2_os": {"name": "MoS2 monolayer: O on an S site", "host": "mos2",
                "ops": [{"kind": "substitution", "site": 2, "element": "O"}], "relax": {},
                "checks": {"no_deep": True, "moment": 0.2},
                "expected": "no deep level in the gap (O is isovalent with S; Barja et al. 2019)"},
    "mos2bi_vs": {"name": "MoS2 bilayer: S vacancy (outer face)", "host": "mos2bi",
                  "ops": [{"kind": "vacancy", "site": 3}], "relax": {"free_radius": 7.0},
                  "checks": {"empty_in_gap": 1, "element": "Mo", "moment": 0.2},
                  "expected": "the empty Mo-d level stays in the (smaller, indirect) gap of the bilayer"},
    "mose2_vse": {"name": "MoSe2 monolayer: Se vacancy", "host": "mose2", "ops": [{"kind": "vacancy", "site": 2}],
                  "relax": {}, "checks": {"empty_in_gap": 1, "element": "Mo", "moment": 0.2},
                  "expected": "an empty Mo-d level in the gap"},
    "ws2_vs": {"name": "WS2 monolayer: S vacancy", "host": "ws2", "ops": [{"kind": "vacancy", "site": 2}],
               "relax": {}, "checks": {"empty_in_gap": 1, "element": "W", "moment": 0.2},
               "expected": "an empty W-d level in the gap (split by spin-orbit coupling in STM, not in this run)"},
    "wse2_vse": {"name": "WSe2 monolayer: Se vacancy", "host": "wse2", "ops": [{"kind": "vacancy", "site": 2}],
                 "relax": {}, "checks": {"empty_in_gap": 1, "element": "W", "moment": 0.2},
                 "expected": "an empty W-d level in the gap"},
}
SUPERCELL = "5 x 5 x 1"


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


def scale_path(recipe, total):
    """The recipe's band path with about ``total`` k-points, shared among its segments by their counts (in place):
    the supercell's bands are folded and nearly flat, so a few points per segment show the levels' dispersion."""
    path = (recipe.get("bands") or {}).get("path") or {}
    pts = [list(p) for p in path.get("points") or []]
    if len(pts) < 2:
        return
    walked = sum(p[3] for p in pts[:-1] if p[3] > 1) or 1
    for p in pts[:-1]:
        if p[3] > 1:
            p[3] = max(2, round(p[3] * (total - 1) / walked))
    recipe["bands"]["path"] = dict(path, points=pts)


def host_layer(api, key):
    formula, kind = HOSTS[key]
    M, X, a, c, h = TMD[formula]
    text = monolayer(formula, M, X, a, h) if kind == "mono" else bilayer(formula + " bilayer", M, X, a, h, c / 2)
    r = api.call("POST", "/dft/structure/read", {"text": text, "filename": "POSCAR", "cell": "as_given", "spin": "none",
                                                "source": "TMD defects (experimental structure)", "protocol": "balanced"})
    return r["recipe"]


def plan(api, keys, pid, kmesh, path_points):
    """[(seed, kind, recipe, from_seed)] for the chosen cases (each relaxed defect in two runs: its relaxation at
    Gamma, then the run from the relaxed positions - from_seed) and their hosts' references, and notes."""
    out, notes, hosts = [], [], {}
    for key in keys:
        c = CASES[key]
        host = host_layer(api, c["host"])
        atoms = host["structure"]["atoms"]
        site = atoms[c["ops"][0]["site"] - 1]
        sites = api.call("POST", "/dft/defects/sites", {"recipe": host, "min_distance": 10})
        cell = next((o for o in sites["supercells"]["options"]
                     if o["label"] == SUPERCELL or o["label"].startswith(SUPERCELL + " (")), None)
        if cell is None:
            raise RuntimeError(f"{key}: no supercell {SUPERCELL} (there are: "
                               f"{', '.join(o['label'] for o in sites['supercells']['options'])})")
        b = api.call("POST", "/dft/defects/build", {"recipe": host, "matrix": cell["matrix"], "operations": c["ops"],
                                                    "relax": c["relax"], "project_id": pid})
        rec = b["recipe"]
        rec["scf"]["kmesh"] = [kmesh, kmesh, 1]
        scale_path(rec, path_points)
        rec["name"] = f"{c['name']} ({len(rec['structure']['atoms'])} atoms)"
        path_text = " - ".join(f"{p[4]}({p[3]})" for p in rec["bands"]["path"]["points"])
        notes.append(f"{key}: {cell['label']}, images {cell['image_distance_A']} A; acts on host atom "
                     f"{c['ops'][0]['site']} ({site[0]} at z = {site[3]:.4f}); {len(rec['structure']['atoms'])} atoms, "
                     f"k-mesh {rec['scf']['kmesh']}, path {path_text}, cutoffs {rec['cutoffs']['ecutwfc']:g} Ry, "
                     f"smearing {rec.get('occupations')}")
        notes += [f"    {n}" for n in b["notes"][1:]]
        if rec.get("relax") not in (None, False):
            # two stages: the relaxation at Gamma (a 5 x 5 cell of a semiconductor: forces converge there), then the
            # SCF, bands and projections at the case's k-mesh from the relaxed positions, without a relaxation
            r1 = json.loads(json.dumps(rec))
            r1["scf"]["kmesh"] = [1, 1, 1]
            pts = r1["bands"]["path"]["points"]
            r1["bands"]["path"] = dict(r1["bands"]["path"], points=[list(pts[0][:3]) + [1, pts[0][4]],
                                                                    list(pts[1][:3]) + [1, pts[1][4]]])
            r1["name"] = rec["name"] + " - relaxation at Gamma"
            r2 = json.loads(json.dumps(rec))
            r2.pop("relax", None)
            out.append((f"td_{key}_relax", "relaxation", r1, None))
            out.append((f"td_{key}", "defect", r2, f"td_{key}_relax"))
        else:
            out.append((f"td_{key}", "defect", rec, None))
        if c["host"] not in hosts:
            ref = api.call("POST", "/dft/defects/reference", {"recipe": host, "matrix": cell["matrix"], "like": rec,
                                                              "project_id": pid})["recipe"]
            ref["name"] = f"{HOSTS[c['host']][0]} {'bilayer' if HOSTS[c['host']][1] == 'bi' else 'monolayer'} host " \
                          f"reference ({len(ref['structure']['atoms'])} atoms)"
            hosts[c["host"]] = ref
            out.append((f"td_{c['host']}_host", "host", ref, None))
    return out, notes


def judge(key, c, defect_job, host_job, api, relax_job=None):
    lv = api.call("GET", f"/dft/runs/{defect_job['id']}/defect_levels?host={host_job['id']}")
    ch, out, ok = c["checks"], [], True
    levels = lv.get("levels") or []
    gap_lv = [x for x in levels if x["where"] == "gap"]
    gap = lv.get("gap_eV")
    out.append(f"{len(levels)} localised, {len(gap_lv)} in the gap (host gap {gap} eV, {lv.get('edges_from')}, "
               f"shift {lv.get('shift_eV')} eV)")
    for x in levels[:8]:
        sp = {"all": "", "up": " up", "down": " down"}[x["channel"]]
        char = ", ".join(f"{q['element']}-{q['l']} {q['share']:.0%}" for q in x["character"][:2])
        below = f", {gap - x['energy_eV']:.2f} eV below the CBM" if gap and x["where"] == "gap" else ""
        out.append(f"  band {x['band']}{sp}: {x['energy_eV']:+.2f} eV from the VBM ({x['where']}{below}), occ "
                   f"{x['occupation']}, {x['localisation']:.0%} on the defect, {char}")
    empty = [x for x in gap_lv if x["occupation"] is not None and x["occupation"] <= 0.05]
    if "empty_in_gap" in ch:
        good = len(empty) >= ch["empty_in_gap"]
        ok &= good
        out.append(f"empty levels in the gap: {len(empty)}" + ("" if good else "  <- CHECK"))
    if "element" in ch:
        good = any(x["character"] and x["character"][0]["element"] == ch["element"] for x in (empty or gap_lv))
        ok &= good
        out.append(f"{ch['element']} character" + ("" if good else "  <- CHECK"))
    if ch.get("no_deep"):
        deep = [x for x in gap_lv if gap and 0.25 < x["energy_eV"] < gap - 0.25]
        good = not deep
        ok &= good
        out.append(f"deep levels in the gap (more than 0.25 eV from both edges): {len(deep)}" + ("" if good else "  <- CHECK"))
    m = lv.get("moments") or {}
    tot = abs(m.get("total") or 0.0)
    if "moment" in ch:
        good = tot <= ch["moment"]
        ok &= good
        out.append(f"moment {tot:.2f} uB" + ("" if good else "  <- CHECK"))
    rel = (((relax_job or defect_job).get("result") or {}).get("qe") or {}).get("relax") or {}
    if rel:
        out.append(f"relaxation: {rel.get('bfgs_steps')} BFGS steps, largest move {rel.get('max_displacement_A', 0):.3f} A")
    out += [f"warning: {w}" for w in lv.get("warnings") or []]
    return bool(ok), out, {"levels": lv, "relax": rel}


def wait_all(api, ids, poll, pending=(), pid=None):
    """Wait for the jobs ``ids`` {seed: job id}; ``pending`` [(seed, recipe, from_seed)] are submitted as the plan's
    limit on jobs at once allows, each once its from_seed run has succeeded (with that run's relaxed positions)."""
    last = {}
    pending = list(pending)
    while True:
        for item in list(pending):
            seed, rec, frm = item
            if frm:
                if frm not in ids:
                    continue
                fj = api.call("GET", f"/jobs/{ids[frm]}")
                if fj["status"] in ("failed", "cancelled"):
                    raise RuntimeError(f"{seed}: its relaxation {frm} {fj['status']}: {(fj.get('error') or '')[:200]}")
                if fj["status"] != "succeeded":
                    continue
                relaxed = ((fj.get("result") or {}).get("relaxed_recipe") or {}).get("structure")
                if not relaxed:
                    raise RuntimeError(f"{seed}: {frm} has no relaxed structure")
                rec = json.loads(json.dumps(rec))
                rec["structure"] = relaxed
            try:
                ids[seed] = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                                       "params": {"recipe": rec, "seed": seed}})["id"]
            except RuntimeError as exc:
                if " 403 " not in str(exc) and " 429 " not in str(exc):
                    raise
                if last.get(seed) != "waiting":
                    log(f"  {seed}: waiting for a free job slot ({str(exc)[:120]})")
                    last[seed] = "waiting"
                break
            log(f"  {seed}: job {ids[seed]}" + (f" (from {frm}'s relaxed positions)" if frm else ""))
            pending.remove(item)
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
        if not alive and all(frm and frm in ids for _, _, frm in pending):
            bad = [frm for _, _, frm in pending if api.call("GET", f"/jobs/{ids[frm]}")["status"] != "succeeded"]
            if bad:
                raise RuntimeError(f"relaxation(s) {', '.join(bad)} did not succeed")
        time.sleep(poll)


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


def main(argv=None, app=None):
    ap = argparse.ArgumentParser(description="defects in TMD layers")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="cases, comma separated: " + ",".join(CASES))
    ap.add_argument("--project", default="TMD defects")
    ap.add_argument("--kmesh", type=int, default=3)
    ap.add_argument("--path-points", type=int, default=9, help="k-points along the band path (default 9)")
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
    keys = [x for x in args.only.split(",") if x] or list(CASES)
    unknown = set(keys) - set(CASES)
    if unknown:
        raise SystemExit(f"unknown case(s): {', '.join(sorted(unknown))}")
    pid = project_id(api, args.project)
    done = {}
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):
        if r["status"] == "succeeded" and r["seed"] not in done:
            done[r["seed"]] = r["job_id"]
    runs, notes = plan(api, keys, pid, args.kmesh, args.path_points)
    for n in notes:
        log(n)
    total, est = 0.0, {}
    for seed, kind, rec, _ in runs:
        chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
        if not chk.get("ok"):
            raise SystemExit(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
        for i in chk.get("issues", []):
            if i["level"] == "warning":
                log(f"    {seed} warning: {i['where']}: {i['message'][:160]}")
        e = Q.rough_seconds(chk.get("estimate") or {}, status.get("nprocs") or 1) or 0.0
        est[seed] = e
        total += e
        log(f"  {seed} ({kind}): {len(rec['structure']['atoms'])} atoms, estimated {e / 3600:.2f} h")
    rows = []
    if not args.dry_run:
        ids, pending = {}, []
        order = {"relaxation": 0, "host": 1, "defect": 2}       # the relaxations first: the runs after them wait
        for seed, kind, rec, frm in sorted(runs, key=lambda r: order[r[1]]):
            again = args.rerun == "all" or seed in args.rerun.split(",")
            if seed in done and not again:
                ids[seed] = done[seed]
            else:
                pending.append((seed, rec, frm))
        jobs = wait_all(api, ids, args.poll, pending, pid)
        for key in keys:
            c = CASES[key]
            d, h = jobs[f"td_{key}"], jobs[f"td_{c['host']}_host"]
            row = {"id": key, "name": c["name"], "expected": c["expected"],
                   "runs": [{"seed": s, "job_id": jobs[s]["id"], "status": jobs[s]["status"], "estimate_s": round(est[s], 1),
                             "seconds": ((jobs[s].get("result") or {}).get("qe") or {}).get("seconds")}
                            for s in (f"td_{key}_relax", f"td_{key}", f"td_{c['host']}_host") if s in jobs]}
            rows.append(row)
            bad = [x for x in row["runs"] if x["status"] != "succeeded"]
            if bad:
                row["status"] = "error"
                row["error"] = "; ".join(f"{x['seed']} {x['status']}: {(jobs[x['seed']].get('error') or '')[:200]}" for x in bad)
                continue
            try:
                row["ok"], row["summary"], res = judge(key, c, d, h, api, jobs.get(f"td_{key}_relax"))
                row["status"] = "succeeded"
                res.update({"case": key, "expected": c["expected"], "runs": row["runs"], "summary": row["summary"],
                            "host_seed": f"td_{c['host']}_host"})
                if not args.no_save:
                    save(pid, args.user, f"tmd_defects_{key}.json", json.dumps(res, indent=1).encode(), "application/json")
                log(f"  {key}: {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
            except Exception as exc:  # noqa: BLE001
                row["status"], row["error"] = "error", str(exc)
                log(f"  {key}: error: {exc}")
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "project": args.project, "nprocs": status.get("nprocs"), "estimated_h": round(total / 3600, 2)}
    lines = [f"# TMD defects: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, {meta['nprocs']} MPI process(es), "
             f"project \"{meta['project']}\"; estimated {meta['estimated_h']} h in all", ""]
    if rows:
        lines += ["| Case | Check | Runs (real / estimated, h) | Status |", "| --- | --- | --- | --- |"]
        for r in rows:
            rr = "; ".join(f"{x['seed']} {(x.get('seconds') or 0) / 3600:.2f} / {x['estimate_s'] / 3600:.2f}" for x in r["runs"])
            lines.append(f"| {r['name']} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} | {rr} | "
                         f"{r.get('status')}{(': ' + r['error'][:300]) if r.get('error') else ''} |")
        for r in rows:
            if r.get("summary"):
                lines += ["", f"**{r['name']}** (expected: {r['expected']})", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"tmd_defects_report_{stamp}.md", text.encode(), "text/markdown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
