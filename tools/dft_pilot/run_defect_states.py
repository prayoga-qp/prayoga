# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""D-2 pilot of the DFT module's defect states and magnetism: host references and defect supercells run through the
server the way a user's runs go, then their levels (GET /dft/runs/{job}/defect_levels) against what is expected.

The defects start from the D-1 pilot's relaxed structures (project "D-1 defects", seeds d1_<id>: tools/dft_pilot/
run_defects.py) when they are there - no second relaxation - and are built afresh with the relaxation otherwise. Each
host reference is the perfect supercell with the defect run's settings (POST /dft/defects/reference). Like the other
pilots it runs inside the API container:

    # PowerShell:  docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_defect_states.py api:/tmp/run_defect_states.py
    #              docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_defect_states.py --user you@example.org --dry-run
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/dft_pilot/run_defect_states.py api:/tmp/run_defect_states.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/run_defect_states.py --user you@example.org

Options: --only hbn_cb,mos2_vs (cases; si_v_jt is only run when named), --dry-run (build and check: sizes and
estimated times), --rerun, --protocol, --project NAME (default "D-2 defect states"), --from-project (default
"D-1 defects"). The report (Markdown, then JSON) goes to standard output and is saved in the project as
d2_states_report_<time>.md.

Expected (PBE, neutral defects; Kohn-Sham levels, so the gaps are small):
- hBN C_B (32 atoms), spin-polarised: one electron more than the B it replaces - about 1 Bohr magneton, a filled
  spin-up and an empty spin-down C p_z level in the gap (the down one higher).
- Si V_Si (63 atoms): localised levels of the four dangling bonds near the valence top (in the PBE gap or just
  below it), mostly on the four neighbours; no moment.
- MoS2 V_S (47 atoms): empty levels in the gap, below the conduction band, of the three Mo next to the vacancy (Mo d);
  no moment.
- si_v_jt (on request): V_Si built afresh with the symmetry broken (0.1 A at random) and relaxed: the neighbours pair
  up (D2d), the largest move 0.1-0.6 A.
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


def fcc(a, species, counts, positions):
    h = a / 2
    return (f"{' '.join(species)}\n1.0\n0.0 {h} {h}\n{h} 0.0 {h}\n{h} {h} 0.0\n{' '.join(species)}\n"
            f"{' '.join(str(c) for c in counts)}\nDirect\n" + "\n".join(positions) + "\n")


HBN = """hBN monolayer
1.0
2.504 0.0 0.0
-1.252 2.168527 0.0
0.0 0.0 20.0
B N
1 1
Direct
0.3333333333 0.6666666667 0.5
0.6666666667 0.3333333333 0.5
"""
MOS2 = """MoS2 monolayer
1.0
3.16 0.0 0.0
-1.58 2.73664 0.0
0.0 0.0 20.0
Mo S
1 2
Direct
0.6666666667 0.3333333333 0.5
0.3333333333 0.6666666667 0.5793
0.3333333333 0.6666666667 0.4207
"""
SI = fcc(5.431, ["Si"], [2], [H, "0.25 0.25 0.25"])

# from: the D-1 pilot's seed whose relaxed structure is the start; spin / distort: as POST /dft/defects/build takes them
CASES = [
    {"id": "hbn_cb", "name": "hBN: C_B, spin-polarised (32 atoms)", "host": HBN, "supercell": "4 x 4 x 1",
     "ops": [{"kind": "substitution", "site": 1, "element": "C"}], "from": "d1_hbn_cb", "spin": {"on": "shell"},
     "checks": {"moment": [0.8, 1.2], "in_gap": 2, "filled_up_empty_down": True, "element": "C"},
     "expected": "about 1 Bohr magneton; a filled spin-up and an empty spin-down C p level in the gap"},
    {"id": "si_v", "name": "Si: V_Si (63 atoms)", "host": SI, "supercell": "conventional 2 x 2 x 2",
     "ops": [{"kind": "vacancy", "site": 1}], "from": "d1_si_v",
     "checks": {"levels": 1, "localisation": 0.3},
     "expected": "localised dangling-bond levels near the valence top, on the four neighbours"},
    {"id": "mos2_vs", "name": "MoS2: V_S (47 atoms)", "host": MOS2, "supercell": "4 x 4 x 1",
     "ops": [{"kind": "vacancy", "site": 2}], "from": "d1_mos2_vs",
     "checks": {"in_gap": 1, "empty_in_gap": 1, "element": "Mo"},
     "expected": "empty Mo-d levels in the gap below the conduction band"},
    {"id": "si_v_jt", "name": "Si: V_Si, symmetry broken and relaxed (63 atoms)", "host": SI,
     "supercell": "conventional 2 x 2 x 2", "ops": [{"kind": "vacancy", "site": 1}], "distort": {"amplitude": 0.1},
     "optional": True, "checks": {"levels": 1, "max_move": [0.1, 0.7]},
     "expected": "the neighbours pair up (Jahn-Teller): largest move 0.1-0.6 A; levels near the valence top"},
]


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


def project_id(api, name, create=True):
    for p in api.call("GET", "/projects"):
        if p.get("product") == "dft" and p.get("name") == name:
            return p["id"]
    return api.call("POST", "/projects", {"product": "dft", "name": name})["id"] if create else None


def wait(api, job_id, poll):
    last = None
    while True:
        j = api.call("GET", f"/jobs/{job_id}")
        msg = f"{j['status']} {round(100 * (j.get('progress') or 0))} % {j.get('message') or ''}"
        if msg != last:
            log("  " + msg)
            last = msg
        if j["status"] in ("succeeded", "failed", "cancelled"):
            return j
        time.sleep(poll)


def build(api, c, args, pid, relaxed):
    """(defect recipe, host reference recipe, notes)."""
    host = api.call("POST", "/dft/structure/read", {"text": c["host"], "filename": "POSCAR", "cell": "primitive",
                                                   "spin": "none", "source": "D-2 pilot", "protocol": args.protocol})["recipe"]
    sites = api.call("POST", "/dft/defects/sites", {"recipe": host, "min_distance": 10})
    cell = next((o for o in sites["supercells"]["options"]
                 if o["label"] == c["supercell"] or o["label"].startswith(c["supercell"] + " (")), None)
    if cell is None:
        raise RuntimeError(f"no supercell {c['supercell']!r}")
    body = {"recipe": host, "matrix": cell["matrix"], "operations": c["ops"], "project_id": pid,
            "relax": None if relaxed else {}}
    for k in ("spin", "distort"):
        if c.get(k):
            body[k] = c[k]
    built = api.call("POST", "/dft/defects/build", body)
    recipe = built["recipe"]
    notes = list(built["notes"][1:])
    if relaxed:                            # the D-1 relaxed positions, in the builder's new recipe (same atom order)
        old = relaxed["structure"]
        if len(old["atoms"]) != len(recipe["structure"]["atoms"]):
            raise RuntimeError("the D-1 relaxed structure has another number of atoms")
        species = [a[0] for a in recipe["structure"]["atoms"]]
        recipe["structure"] = dict(old, atoms=[[s] + list(a[1:]) for s, a in zip(species, old["atoms"])])
        notes.append("the D-1 pilot's relaxed positions (no relaxation here)")
    recipe["name"] = f"D-2 pilot: {c['name']}"
    ref = api.call("POST", "/dft/defects/reference", {"recipe": host, "matrix": cell["matrix"], "like": recipe,
                                                      "project_id": pid})["recipe"]
    ref["name"] = f"D-2 pilot: {c['name'].split(':')[0]} host reference ({len(ref['structure']['atoms'])} atoms)"
    return recipe, ref, notes


def run(api, recipe, seed, pid, done, args):
    if seed in done and not args.rerun:
        log(f"  {seed}: already run ({done[seed]['job_id']})")
        return wait(api, done[seed]["job_id"], args.poll)
    job_id = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                        "params": {"recipe": recipe, "seed": seed}})["id"]
    log(f"  {seed}: job {job_id}")
    return wait(api, job_id, args.poll)


def judge(c, lv, result):
    ch, out, ok = c["checks"], [], True
    levels = lv.get("levels") or []
    gap_lv = [x for x in levels if x["where"] == "gap"]
    out.append(f"{len(levels)} localised, {len(gap_lv)} in the gap (host gap {lv.get('gap_eV')} eV, {lv.get('edges_from')}, "
               f"shift {lv.get('shift_eV')} eV)")
    for x in levels[:6]:
        sp = {"all": "", "up": " up", "down": " down"}[x["channel"]]
        char = ", ".join(f"{q['element']}-{q['l']} {q['share']:.0%}" for q in x["character"][:2])
        out.append(f"  band {x['band']}{sp}: {x['energy_eV']:+.2f} eV, occ {x['occupation']}, {x['localisation']:.0%} on the "
                   f"defect, {char}")
    if "in_gap" in ch:
        ok &= len(gap_lv) >= ch["in_gap"]
    if "levels" in ch:
        ok &= len(levels) >= ch["levels"]
    if "localisation" in ch:
        ok &= bool(levels) and max(x["localisation"] for x in levels) >= ch["localisation"]
    if "empty_in_gap" in ch:
        ok &= sum(1 for x in gap_lv if x["occupation"] is not None and x["occupation"] <= 0.05) >= ch["empty_in_gap"]
    if ch.get("filled_up_empty_down"):
        ok &= any(x["channel"] == "up" and (x["occupation"] or 0) >= 0.95 for x in gap_lv)
        ok &= any(x["channel"] == "down" and x["occupation"] is not None and x["occupation"] <= 0.05 for x in gap_lv)
    if "element" in ch:
        ok &= any(x["character"] and x["character"][0]["element"] == ch["element"] for x in gap_lv or levels)
    m = lv.get("moments") or {}
    if "moment" in ch:
        lo, hi = ch["moment"]
        tot = abs(m.get("total") or 0.0)
        out.append(f"moment {tot:.2f} uB (on the defect {m.get('region')})")
        ok &= lo <= tot <= hi
    if "max_move" in ch:
        rel = (result.get("qe") or {}).get("relax") or {}
        mv = rel.get("max_displacement_A") or 0.0
        lo, hi = ch["max_move"]
        out.append(f"largest move {mv:.3f} A")
        ok &= lo <= mv <= hi
    out += [f"warning: {w}" for w in lv.get("warnings") or []]
    return bool(ok), out


def report(rows, meta):
    lines = [f"# D-2 defect states pilot: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, protocol "
             f"{meta['protocol']}, {meta['nprocs']} MPI process(es), project \"{meta['project']}\"", "",
             "| Case | Check | Defect run | Host run | Status |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        def t(k):
            s, e = r.get(f"{k}_s"), r.get(f"{k}_est")
            return "-" if s is None else f"{s:.0f} s" + (f" (est. {e:.0f} s, {s / e:.2f})" if e else "")
        lines.append(f"| {r['name']} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} | "
                     f"{t('defect')} | {t('host')} | {r.get('status')}{(': ' + r['error'][:160]) if r.get('error') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['name']}** (expected: {r['expected']})", ""] + [f"    {x}" for x in r["summary"]]
    lines += ["", "Notes:"] + [f"- {r['name']}: {'; '.join(r.get('notes', []))}" for r in rows if r.get("notes")]
    return "\n".join(lines) + "\n"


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
    ap = argparse.ArgumentParser(description="D-2 pilot of the DFT module's defect states and magnetism")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="cases, comma separated: " + ",".join(c["id"] for c in CASES))
    ap.add_argument("--project", default="D-2 defect states")
    ap.add_argument("--from-project", default="D-1 defects")
    ap.add_argument("--protocol", default="fast", choices=("fast", "balanced", "precise"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--poll", type=float, default=15.0)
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
    b = status.get("budget") or {}
    log(f"Quantum ESPRESSO hours: {b.get('used', 0):.2f} of {b.get('hours', 0):g} used")
    pid = project_id(api, args.project)
    src = project_id(api, args.from_project, create=False)
    d1 = {}
    if src:
        for r in api.call("GET", f"/dft/projects/{src}/runs"):
            if r["status"] == "succeeded" and r["seed"] not in d1:
                d1[r["seed"]] = r["job_id"]
    wanted = [x for x in args.only.split(",") if x]
    unknown = set(wanted) - {c["id"] for c in CASES}
    if unknown:
        raise SystemExit(f"unknown case(s): {', '.join(sorted(unknown))}")
    done = {r["seed"]: r for r in api.call("GET", f"/dft/projects/{pid}/runs") if r["status"] == "succeeded"}
    rows = []
    for c in [x for x in CASES if (x["id"] in wanted) or (not wanted and not x.get("optional"))]:
        row = {"id": c["id"], "name": c["name"], "expected": c["expected"]}
        rows.append(row)
        log(f"\n== {c['name']}")
        try:
            relaxed = None
            if c.get("from") and c["from"] in d1:
                relaxed = (api.call("GET", f"/jobs/{d1[c['from']]}").get("result") or {}).get("relaxed_recipe")
            recipe, ref, notes = build(api, c, args, pid, relaxed)
            row["notes"] = notes
            plan = []
            for kind, rec in (("defect", recipe), ("host", ref)):
                chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
                est = Q.rough_seconds(chk.get("estimate") or {}, status.get("nprocs") or 1)
                row[f"{kind}_est"] = round(est, 1) if est else None
                log(f"  {kind}: {len(rec['structure']['atoms'])} atoms, estimated {row[f'{kind}_est']} s")
                if not chk.get("ok"):
                    raise RuntimeError(f"{kind} check: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
                plan.append((kind, rec))
            if args.dry_run:
                row["status"] = "checked"
                continue
            host_seed = f"d2_host_{c['id'].split('_')[0]}"
            jobs = {}
            for kind, rec in plan:
                seed = host_seed if kind == "host" else f"d2_{c['id']}"
                j = run(api, rec, seed, pid, done, args)
                done.setdefault(seed, {"job_id": j["id"]})
                jobs[kind] = j
                row[f"{kind}_s"] = ((j.get("result") or {}).get("qe") or {}).get("seconds")
                if j["status"] != "succeeded":
                    raise RuntimeError(f"{kind} run {j['status']}: {(j.get('error') or '')[:300]}")
            lv = api.call("GET", f"/dft/runs/{jobs['defect']['id']}/defect_levels?host={jobs['host']['id']}")
            row["status"] = "succeeded"
            row["ok"], row["summary"] = judge(c, lv, jobs["defect"].get("result") or {})
            row["levels"] = {k: lv.get(k) for k in ("gap_eV", "shift_eV", "edges_from", "in_gap", "levels", "moments",
                                                    "warnings")}
            log(f"  {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
        except Exception as exc:  # noqa: BLE001 - one case's problem must not stop the pilot
            row["status"], row["error"] = "error", str(exc)
            log(f"  error: {exc}")
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "protocol": args.protocol, "nprocs": status.get("nprocs"), "project": args.project}
    text = report(rows, meta)
    print(text)
    print("```json\n" + json.dumps({"meta": meta, "rows": rows}, indent=1) + "\n```")
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"d2_states_report_{stamp}.md", text.encode(), "text/markdown")
        log(f"\nsaved in the project \"{args.project}\": d2_states_report_{stamp}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
