# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""D-1 pilot of the DFT module's defects: four defect supercells made with the defect builder and run with the
relaxation, through the server the way a user's run goes.

Each defect goes: the host crystal (a POSCAR below, read by POST /dft/structure/read with the protocol, default
"fast") -> POST /dft/defects/sites (the supercell of the chosen kind) -> POST
/dft/defects/build (the defect, the relaxation) -> the server's checks -> a dft.qe job -> the relaxation against what
is expected (it converges, the energy goes down, the largest move in a range) and the real run time against the
estimate. The runs go into the user's DFT project "D-1 defects" (made if missing); a defect whose run already
succeeded there is not run again (--rerun). Like run_pilot.py, it runs inside the API container:

    # PowerShell:  docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_defects.py api:/tmp/run_defects.py
    #              docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_defects.py --user you@example.org --dry-run
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/dft_pilot/run_defects.py api:/tmp/run_defects.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/run_defects.py --user you@example.org

Options: --only si_v,hbn_cb, --dry-run (build and check only: sizes and estimated times), --rerun,
--protocol fast|balanced|precise, --project NAME. The report (Markdown, then JSON) goes to standard output and is saved
in the project as d1_defects_report_<time>.md.

The expectations are loose (no charge states, no spin yet: those come with D-2 and D-3): the neutral silicon vacancy
pulls its four neighbours in by about 0.1-0.6 Angstrom (Jahn-Teller; the size depends on the cell and the k-mesh),
the As antisite in GaAs barely moves them, C on a B site of hBN stays in the plane, and the S vacancy of MoS2 moves
its Mo neighbours by a few hundredths of an Angstrom.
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

# supercell: "conventional 2 x 2 x 2", "n x n x 1", or "recommended"; ops: as POST /dft/defects/build takes them, the
# site a host atom number; checks: max_move [low, high] Angstrom, planar (largest move out of the plane, Angstrom)
DEFECTS = [
    {"id": "si_v", "name": "Si vacancy (V_Si, 63 atoms)", "host": fcc(5.431, ["Si"], [2], [H, "0.25 0.25 0.25"]),
     "supercell": "conventional 2 x 2 x 2", "ops": [{"kind": "vacancy", "site": 1}],
     "checks": {"max_move": [0.05, 0.7]},
     "expected": "the four neighbours move in by about 0.1-0.6 A (Jahn-Teller; the energy goes down)"},
    {"id": "gaas_asga", "name": "GaAs antisite (As_Ga, 64 atoms)", "host": fcc(5.653, ["Ga", "As"], [1, 1], [H, "0.25 0.25 0.25"]),
     "supercell": "conventional 2 x 2 x 2", "ops": [{"kind": "antisite", "site": 1, "element": "As"}],
     "checks": {"max_move": [0.0, 0.3]},
     "expected": "As on a Ga site (EL2's core): the neighbours barely move (a few hundredths of an A)"},
    {"id": "hbn_cb", "name": "hBN: C on a B site (C_B, 32 atoms)", "host": HBN,
     "supercell": "4 x 4 x 1", "ops": [{"kind": "substitution", "site": 1, "element": "C"}],
     "checks": {"max_move": [0.0, 0.3], "planar": 0.05},
     "expected": "the layer stays flat; the C-N bonds a little shorter than B-N"},
    {"id": "mos2_vs", "name": "MoS2: S vacancy (V_S, 47 atoms)", "host": MOS2,
     "supercell": "4 x 4 x 1", "ops": [{"kind": "vacancy", "site": 2}],
     "checks": {"max_move": [0.0, 0.3]},
     "expected": "the three Mo next to it move by a few hundredths of an A"},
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
    """The site's API in this process, called as this user (no login needed inside the container)."""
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


def host_recipe(api, d, protocol):
    if d.get("template"):
        return api.call("GET", f"/dft/templates/{d['template']}")["recipe"]
    return api.call("POST", "/dft/structure/read", {"text": d["host"], "filename": "POSCAR", "cell": "primitive",
                                                   "spin": "none", "source": "D-1 pilot", "protocol": protocol})["recipe"]


def choose_supercell(sites, wanted):
    opts = sites["supercells"]["options"]
    if wanted == "recommended":
        return sites["supercells"]["recommended"]
    for o in opts:
        if o["label"] == wanted or o["label"].startswith(wanted + " ("):
            return o
    raise RuntimeError(f"no supercell {wanted!r} (there are: {', '.join(o['label'] for o in opts)})")


def prepare(api, d, args, pid):
    host = host_recipe(api, d, args.protocol)
    sites = api.call("POST", "/dft/defects/sites", {"recipe": host, "min_distance": 10})
    cell = choose_supercell(sites, d["supercell"])
    built = api.call("POST", "/dft/defects/build", {"recipe": host, "matrix": cell["matrix"], "operations": d["ops"],
                                                    "relax": {}, "project_id": pid})
    recipe = built["recipe"]
    recipe["name"] = f"D-1 pilot: {d['name']}"
    check = api.call("POST", "/dft/check", {"recipe": recipe, "project_id": pid})
    notes = [f"{cell['label']}: {cell['atoms']} host atoms, images {cell['image_distance_A']} A"] + built["notes"][1:]
    return recipe, check, notes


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


def judge(d, result):
    """(ok, text) of a run's relaxation against the defect's expectations."""
    qe = result.get("qe") or {}
    rel = qe.get("relax") or {}
    out, ok = [], True
    if not rel:
        return False, "no relaxation in the result"
    out.append(f"{rel.get('bfgs_steps')} steps" + ("" if rel.get("converged") else " NOT converged"))
    ok &= bool(rel.get("converged"))
    de = rel.get("energy_change_eV") or 0.0
    out.append(f"energy {de:+.3f} eV")
    ok &= de <= 1e-4
    lo, hi = d["checks"]["max_move"]
    mv = rel.get("max_displacement_A") or 0.0
    good = lo <= mv <= hi
    out.append(f"largest move {mv:.3f} A (expected {lo}-{hi})")
    ok &= good
    if "planar" in d["checks"]:
        before = (result.get("relaxed_recipe") or {}).get("structure", {}).get("atoms") or []
        zs = [a[3] for a in before]
        vec = ((result.get("relaxed_recipe") or {}).get("structure", {}).get("lattice") or {}).get("vectors")
        if zs and vec:
            spread = (max(zs) - min(zs)) * abs(vec[2][2])
            out.append(f"layer {spread:.3f} A thick")
            ok &= spread <= d["checks"]["planar"]
    gap = qe.get("gap_eV")
    if gap is not None:
        out.append(f"gap along the path {gap:.3f} eV")
    return ok, "; ".join(out)


def report(rows, meta):
    lines = [f"# D-1 defects pilot: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, protocol {meta['protocol']}, "
             f"{meta['nprocs']} MPI process(es), project \"{meta['project']}\"", "",
             "| Defect | Relaxation | Check | Real / estimated time | Status |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        t, est = r.get("seconds"), r.get("estimate_s")
        ratio = f" ({t / est:.2f})" if t and est else ""
        lines.append(f"| {r['name']} | {r.get('summary', '')} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} "
                     f"| {'-' if t is None else f'{t:.0f} s'} / {'-' if est is None else f'{est:.0f} s'}{ratio} | "
                     f"{r.get('status')}{(': ' + r['error'][:160]) if r.get('error') else ''} |")
    lines += ["", "Expected:"] + [f"- {r['name']}: {r['expected']}" for r in rows]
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
    ap = argparse.ArgumentParser(description="D-1 pilot of the DFT module's defects")
    ap.add_argument("--user", required=True, help="the e-mail of the user who runs it (Advanced plan)")
    ap.add_argument("--only", default="", help="defect ids, comma separated: " + ",".join(d["id"] for d in DEFECTS))
    ap.add_argument("--project", default="D-1 defects")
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
        raise SystemExit(f"{args.user} may not run Quantum ESPRESSO here (Advanced plan, dft.qe_run)")
    if not status["available"] and not args.dry_run:
        raise SystemExit("Quantum ESPRESSO is not available on this server (QE_AVAILABLE, --profile qe)")
    b = status.get("budget") or {}
    log(f"Quantum ESPRESSO hours: {b.get('used', 0):.2f} of {b.get('hours', 0):g} used")
    pid = project_id(api, args.project)
    wanted = [x for x in args.only.split(",") if x]
    unknown = set(wanted) - {d["id"] for d in DEFECTS}
    if unknown:
        raise SystemExit(f"unknown defect(s): {', '.join(sorted(unknown))}")
    done = {r["seed"]: r for r in api.call("GET", f"/dft/projects/{pid}/runs") if r["status"] == "succeeded"}
    rows = []
    for d in [x for x in DEFECTS if not wanted or x["id"] in wanted]:
        seed = f"d1_{d['id']}"
        row = {"id": d["id"], "name": d["name"], "seed": seed, "expected": d["expected"]}
        rows.append(row)
        log(f"\n== {d['name']}")
        try:
            recipe, check, notes = prepare(api, d, args, pid)
            row["notes"] = notes + [f"{i['where']}: {i['message']}" for i in check.get("issues", []) if i["level"] == "warning"]
            est = Q.rough_seconds(check.get("estimate") or {}, status.get("nprocs") or 1)
            row["estimate_s"] = round(est, 1) if est else None
            row["atoms"] = len(recipe["structure"]["atoms"])
            log(f"  {'; '.join(notes)}; {row['atoms']} atoms, estimated {row['estimate_s']} s")
            if not check.get("ok"):
                row["status"] = "check failed"
                row["error"] = "; ".join(f"{i['where']}: {i['message']}" for i in check.get("issues", []) if i["level"] == "error")
                log("  " + row["error"])
                continue
            if args.dry_run:
                row["status"] = "checked"
                continue
            if seed in done and not args.rerun:
                job_id = done[seed]["job_id"]
                log(f"  already run ({job_id})")
            else:
                job_id = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                                    "params": {"recipe": recipe, "seed": seed}})["id"]
            j = wait(api, job_id, args.poll)
            row["job_id"], row["status"] = job_id, j["status"]
            if j["status"] != "succeeded":
                row["error"] = j.get("error") or ""
                continue
            res = j.get("result") or {}
            qe = res.get("qe") or {}
            rel = dict(qe.get("relax") or {})
            rel.pop("all_displacements_A", None)
            row["qe"] = {"relax": rel, **{k: qe.get(k) for k in ("gap_eV", "fermi_energy_eV", "seconds", "nprocs", "steps",
                                                                   "qe_version")}}
            row["seconds"] = qe.get("seconds")
            row["ok"], row["summary"] = judge(d, res)
            log(f"  {'OK' if row['ok'] else 'CHECK'}: {row['summary']}")
        except Exception as exc:  # noqa: BLE001 - one defect's problem must not stop the pilot
            row["status"], row["error"] = "error", str(exc)
            log(f"  error: {exc}")
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "protocol": args.protocol, "nprocs": status.get("nprocs"), "project": args.project}
    text = report(rows, meta)
    data = json.dumps({"meta": meta, "rows": rows}, indent=1)
    print(text)
    print("```json\n" + data + "\n```")
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"d1_defects_report_{stamp}.md", text.encode(), "text/markdown")
        log(f"\nsaved in the project \"{args.project}\": d1_defects_report_{stamp}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
