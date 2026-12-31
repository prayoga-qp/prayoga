# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""G-6 pilot of the DFT module: ten materials run through the server, the way a user's run goes, and compared with
published PBE values.

Each material goes: its structure (a POSCAR below, experimental lattice; or, with --databases, the first entry of a
COD entry with the right space group) -> POST /dft/structure/read with the "balanced" protocol (the
library's files, cutoffs, k-mesh) -> magnetism / DFT+U / density of states as the material needs -> the server's
checks -> a dft.qe job on the QE queue -> the result against the reference: the gap along the band path (direct or
not), metal or not, the magnetic moment; and the real run time against the page's estimate.

It runs inside the API container, as a user of the site (Advanced plan, with enough Quantum ESPRESSO hours), and puts
the runs in that user's DFT project "G-6 pilot" (made if missing), where they can be looked at, compared and
downloaded on the web page. A material whose run already succeeded there is not run again (--rerun to run it again).
The image has no tools/: copy the script into the API container, then run it (bash or PowerShell alike):

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_pilot.py api:/tmp/run_pilot.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_pilot.py --user you@example.org
    # the pilot server: -f deploy/docker-compose.yml --env-file deploy/.env

Options: --only si,nio,bi2se3 (some materials), --dry-run (read and check only: sizes and estimated times),
--rerun, --databases (structures from the COD instead of the POSCARs; NiO keeps its AFM cell), --protocol fast|balanced|precise,
--project NAME. Progress goes to standard error; the report (Markdown, then the results as JSON) to standard output,
and it is also saved in the project as g6_pilot_report_<time>.md and g6_pilot_results_<time>.json.

The references are typical PBE values of the literature and the Materials Project for the experimental structures
(no relaxation here); pseudopotentials and codes differ, hence the tolerances. They are a sanity check of the whole
chain, not a benchmark.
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


ZNO = """ZnO wurtzite
1.0
3.2496 0.0 0.0
-1.6248 2.814236 0.0
0.0 0.0 5.2042
Zn O
2 2
Direct
0.3333333333 0.6666666667 0.0
0.6666666667 0.3333333333 0.5
0.3333333333 0.6666666667 0.3819
0.6666666667 0.3333333333 0.8819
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
FE = """Fe bcc
1.0
-1.43325 1.43325 1.43325
1.43325 -1.43325 1.43325
1.43325 1.43325 -1.43325
Fe
1
Direct
0.0 0.0 0.0
"""
NIO = """NiO AFM-II cell (two (111) planes of Ni)
1.0
-2.0885 2.0885 0.0
0.0 -2.0885 2.0885
2.0885 2.0885 4.177
Ni O
2 2
Cartesian
0.0 0.0 0.0
0.0 2.0885 2.0885
2.0885 0.0 0.0
2.0885 2.0885 2.0885
"""
_T = ("0.0", "0.6666666667 0.3333333333", "0.3333333333 0.6666666667")
BI2SE3 = """Bi2Se3 hexagonal cell (R-3m)
1.0
4.143 0.0 0.0
-2.0715 3.587943 0.0
0.0 0.0 28.636
Bi Se
6 9
Direct
0.0 0.0 0.4008
0.0 0.0 0.5992
0.6666666667 0.3333333333 0.7341333333
0.6666666667 0.3333333333 0.9325333333
0.3333333333 0.6666666667 0.0674666667
0.3333333333 0.6666666667 0.2658666667
0.0 0.0 0.0
0.0 0.0 0.2117
0.0 0.0 0.7883
0.6666666667 0.3333333333 0.3333333333
0.6666666667 0.3333333333 0.5450333333
0.6666666667 0.3333333333 0.1216333333
0.3333333333 0.6666666667 0.6666666667
0.3333333333 0.6666666667 0.8783666667
0.3333333333 0.6666666667 0.4549666667
"""

# checks: gap [reference eV, tolerance], direct (True / False / None: not checked), metal, moment [reference muB per
# magnetic atom, tolerance], net [reference muB per cell, tolerance]
MATERIALS = [
    {"id": "si", "name": "Si (diamond)", "poscar": fcc(5.431, ["Si"], [2], [H, "0.25 0.25 0.25"]), "spacegroup": 227,
     "dos": True, "checks": {"gap": [0.61, 0.15], "direct": False},
     "reference": "PBE about 0.6 eV, indirect (Gamma -> near X); Materials Project mp-149"},
    {"id": "c", "name": "C (diamond)", "poscar": fcc(3.567, ["C"], [2], [H, "0.25 0.25 0.25"]), "spacegroup": 227,
     "checks": {"gap": [4.15, 0.2], "direct": False}, "reference": "PBE about 4.1-4.2 eV, indirect; mp-66"},
    {"id": "gaas", "name": "GaAs (zinc blende)", "poscar": fcc(5.653, ["Ga", "As"], [1, 1], [H, "0.25 0.25 0.25"]),
     "spacegroup": 216, "checks": {"gap": [0.5, 0.3], "direct": True},
     "reference": "PBE (no spin-orbit) 0.4-0.6 eV at the experimental lattice, direct at Gamma"},
    {"id": "mgo", "name": "MgO (rock salt)", "poscar": fcc(4.212, ["Mg", "O"], [1, 1], [H, "0.5 0.5 0.5"]),
     "spacegroup": 225, "checks": {"gap": [4.6, 0.35], "direct": True},
     "reference": "PBE about 4.5-4.8 eV at the experimental lattice (4.45 eV at the larger PBE lattice, mp-1265), "
                  "direct at Gamma"},
    {"id": "zno", "name": "ZnO (wurtzite)", "poscar": ZNO, "spacegroup": 186, "checks": {"gap": [0.75, 0.3], "direct": True},
     "reference": "PBE about 0.7-0.8 eV, direct at Gamma; mp-2133"},
    {"id": "cu", "name": "Cu (fcc)", "poscar": fcc(3.615, ["Cu"], [1], [H]), "spacegroup": 225, "dos": True,
     "checks": {"metal": True}, "reference": "a non-magnetic metal"},
    {"id": "fe", "name": "Fe (bcc, ferromagnetic)", "poscar": FE, "spacegroup": 229, "dos": True,
     "magnetism": "ferro", "checks": {"metal": True, "moment": [2.2, 0.15]},
     "reference": "PBE 2.2-2.3 muB per atom (experiment 2.22)"},
    {"id": "nio", "name": "NiO (AFM-II, DFT+U)", "poscar": NIO, "cell": "as_given", "spacegroup": None,
     "magnetism": "afm111", "hubbard": True, "checks": {"gap": [3.0, 0.8], "moment": [1.7, 0.25], "net": [0.0, 0.1]},
     "reference": "PBE+U (U about 6 eV on Ni 3d): gap about 2.5-3.5 eV, about 1.7 muB per Ni, antiferromagnetic"},
    {"id": "mos2", "name": "MoS2 monolayer", "poscar": MOS2, "spacegroup": 187, "checks": {"gap": [1.67, 0.15], "direct": True},
     "reference": "PBE (no spin-orbit) about 1.65-1.75 eV, direct at K"},
    {"id": "bi2se3", "name": "Bi2Se3 (spin-orbit)", "poscar": BI2SE3, "spacegroup": 166, "spin": "soc",
     # the fully relativistic PseudoDojo files need high cutoffs and the long rhombohedral cell a large FFT grid:
     # protocol fast and the short path Z - Gamma - L (the gap is at Gamma) keep it to about 2 h on 2-4 processes
     "protocol": "fast", "path": [[0.5, 0.5, 0.5, 30, "Z"], [0.0, 0.0, 0.0, 30, "G"], [0.5, 0.0, 0.0, 1, "L"]],
     "checks": {"gap": [0.3, 0.15]},
     "reference": "PBE + spin-orbit about 0.3 eV at the experimental structure (topological insulator)"},
]
DB_FORMULA = {"si": "Si", "c": "C", "gaas": "GaAs", "mgo": "MgO", "zno": "ZnO", "cu": "Cu", "fe": "Fe", "mos2": "MoS2",
              "bi2se3": "Bi2Se3"}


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
    from fastapi.testclient import TestClient
    from fastapi import Depends
    from prayoga_server.auth import current_user
    from prayoga_server.db import get_db
    from prayoga_server.models import User
    if app is None:
        from prayoga_server.main import app
    from prayoga_server.db import session_factory
    with session_factory()() as s:
        if s.query(User).filter(User.email == email).first() is None:
            raise SystemExit(f"no user {email} on this site: log in once on the web page first")

    def me(db=Depends(get_db)):
        u = db.query(User).filter(User.email == email).first()
        if u is None:
            raise RuntimeError(f"no user {email} on this site: log in once on the web page first")
        return u
    app.dependency_overrides[current_user] = me
    return TestClient(app)


def project_id(api, name):
    for p in api.call("GET", "/projects"):
        if p.get("product") == "dft" and p.get("name") == name:
            return p["id"]
    return api.call("POST", "/projects", {"product": "dft", "name": name})["id"]


def structure_text(api, m, use_db):
    """With --databases: the first usable COD entry with the expected space group; else the POSCAR above."""
    import re
    if use_db and m["id"] in DB_FORMULA and m["spacegroup"]:
        try:
            rows = api.call("POST", "/dft/databases/search", {"database": "cod", "kind": "formula",
                                                              "value": DB_FORMULA[m["id"]]}).get("results", [])
            for row in rows:
                sg = re.search(r"\((\d+)\)", row.get("spacegroup") or "")
                if row.get("usable", True) and sg and int(sg.group(1)) == m["spacegroup"]:
                    f = api.call("POST", "/dft/databases/fetch", {"database": "cod", "id": row["id"]})
                    return f["text"], f["filename"], f.get("source") or f"COD {row['id']}"
            log("  no COD entry with the right space group: the built-in structure")
        except RuntimeError as exc:
            log(f"  COD: {exc}; the built-in structure")
    return m["poscar"], "POSCAR", "G-6 pilot (experimental lattice)"


def prepare(api, m, args, pid):
    text, filename, source = structure_text(api, m, args.databases)
    read = api.call("POST", "/dft/structure/read", {"text": text, "filename": filename, "cell": m.get("cell", "primitive"),
                                                   "spin": m.get("spin", "none"), "source": source,
                                                   "protocol": m.get("protocol", args.protocol)})
    recipe, info = read["recipe"], read["info"]
    sg = (info.get("spacegroup") or {}).get("number")
    notes = [f"{info.get('formula')} {(info.get('spacegroup') or {}).get('symbol')} ({sg}), {info['atoms']['used']} atoms"]
    if m["spacegroup"] and sg != m["spacegroup"]:
        notes.append(f"space group {sg}, {m['spacegroup']} expected")
    atoms = recipe["structure"]["atoms"]
    if m.get("magnetism") == "ferro":
        moments = [0.5 if a[0].startswith("Fe") else 0 for a in atoms]
        recipe = api.call("POST", "/dft/edit/moments", {"recipe": recipe, "moments": moments})["recipe"]
    elif m.get("magnetism") == "afm111":                 # + / - on alternate (111) planes of Ni
        vec = recipe["structure"]["lattice"]["vectors"]
        moments = []
        for a in atoms:
            cart = [sum(a[1 + j] * vec[j][i] for j in range(3)) for i in range(3)]
            plane = round(sum(cart) / 2.0885) % 4
            moments.append(0 if not a[0].startswith("Ni") else (0.5 if plane == 0 else -0.5))
        recipe = api.call("POST", "/dft/edit/moments", {"recipe": recipe, "moments": moments})["recipe"]
    if m.get("hubbard"):
        sug = api.call("POST", "/dft/edit/hubbard", {"recipe": recipe})["species"]
        u = {f"{s['species']}-{s['manifold']}": s["suggested"] for s in sug if s.get("suggested")}
        recipe["hubbard"] = {"projector": "ortho-atomic", "u": u}
        notes.append("U " + ", ".join(f"{k} {v}" for k, v in u.items()))
    if m.get("path"):
        recipe["bands"]["path"] = {"units": "crystal_b", "points": m["path"]}
        notes.append("path " + " - ".join(p[4] for p in m["path"]))
    if m.get("protocol"):
        notes.append(f"protocol {m['protocol']}")
    if m.get("dos"):
        recipe["dos"] = {}
    recipe["name"] = m["name"]                     # the material ("C (diamond)"), as the illustrative projects name it
    check = api.call("POST", "/dft/check", {"recipe": recipe, "project_id": pid})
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


def judge(m, qe):
    checks, out, ok = m["checks"], [], True
    gap = qe.get("gap_eV")
    if "gap" in checks:
        ref, tol = checks["gap"]
        good = gap is not None and abs(gap - ref) <= tol
        out.append(f"gap {'-' if gap is None else f'{gap:.3f}'} eV (ref {ref} +- {tol})")
        ok &= good
    if checks.get("direct") is not None and qe.get("gap_direct") is not None:
        good = qe["gap_direct"] == checks["direct"]
        out.append(("direct" if qe["gap_direct"] else "indirect") + ("" if good else " (expected the other)"))
        ok &= good
    if "metal" in checks:
        metal = gap is None or gap == 0 or bool(qe.get("band_overlap"))
        good = metal == checks["metal"]
        out.append("metal" if metal else f"not a metal (gap {gap})")
        ok &= good
    if "moment" in checks:
        ref, tol = checks["moment"]
        sites = [abs(x) for x in (qe.get("site_moments") or []) if abs(x) > 0.3]
        if sites:
            val, how = sum(sites) / len(sites), "per site"
        elif qe.get("total_magnetization") is not None and "net" not in checks:
            val, how = abs(qe["total_magnetization"]), "per cell"
        elif qe.get("absolute_magnetization") is not None:
            val, how = qe["absolute_magnetization"] / 2, "absolute / 2"
        else:
            val, how = None, ""
        good = val is not None and abs(val - ref) <= tol
        out.append(f"moment {'-' if val is None else f'{val:.2f}'} muB {how} (ref {ref} +- {tol})")
        ok &= good
    if "net" in checks:
        ref, tol = checks["net"]
        val = qe.get("total_magnetization")
        good = val is not None and abs(val - ref) <= tol
        out.append(f"net {'-' if val is None else f'{val:.2f}'} muB/cell")
        ok &= good
    return ok, "; ".join(out)


def report(rows, meta):
    lines = [f"# G-6 pilot: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, protocol {meta['protocol']}, "
             f"{meta['nprocs']} MPI process(es), project \"{meta['project']}\"", "",
             "| Material | Result | Check | Real / estimated time | Status |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        t = r.get("seconds")
        est = r.get("estimate_s")
        ratio = f" ({t / est:.2f})" if t and est else ""
        lines.append(f"| {r['name']} | {r.get('summary', '')} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} "
                     f"| {'-' if t is None else f'{t:.0f} s'} / {'-' if est is None else f'{est:.0f} s'}{ratio} | "
                     f"{r.get('status')}{(': ' + r['error'][:160]) if r.get('error') else ''} |")
    done = [r for r in rows if r.get("status") == "succeeded"]
    lines += ["", f"{sum(1 for r in done if r.get('ok'))} of {len(done)} finished runs within the references; "
              f"{len(rows) - len(done)} not finished."]
    ratios = [r["seconds"] / r["estimate_s"] for r in done if r.get("seconds") and r.get("estimate_s")]
    if ratios:
        lines.append(f"Real / estimated time: {min(ratios):.2f} - {max(ratios):.2f} (median {sorted(ratios)[len(ratios) // 2]:.2f}).")
    lines += ["", "References:"] + [f"- {r['name']}: {r['reference']}" for r in rows]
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
    ap = argparse.ArgumentParser(description="G-6 pilot of the DFT module")
    ap.add_argument("--user", required=True, help="the e-mail of the user who runs the pilot (Advanced plan)")
    ap.add_argument("--only", default="", help="material ids, comma separated: " + ",".join(m["id"] for m in MATERIALS))
    ap.add_argument("--project", default="G-6 pilot")
    ap.add_argument("--protocol", default="balanced", choices=("fast", "balanced", "precise"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--databases", action="store_true")
    ap.add_argument("--poll", type=float, default=10.0)
    ap.add_argument("--no-save", action="store_true", help="do not save the report in the project")
    args = ap.parse_args(argv)
    import prayoga_dft.qe as Q
    from prayoga_server.config import get_settings

    api = Api(client_for(args.user, app))
    status = api.call("GET", "/dft")
    if not status["allowed"]:
        raise SystemExit(f"{args.user} may not run Quantum ESPRESSO here (Advanced plan, dft.qe_run)")
    if not status["available"]:
        raise SystemExit("Quantum ESPRESSO is not available on this server (QE_AVAILABLE, --profile qe)")
    b = status.get("budget") or {}
    log(f"Quantum ESPRESSO hours: {b.get('used', 0):.2f} of {b.get('hours', 0):g} used")
    pid = project_id(api, args.project)
    wanted = [x for x in args.only.split(",") if x]
    unknown = set(wanted) - {m["id"] for m in MATERIALS}
    if unknown:
        raise SystemExit(f"unknown material(s): {', '.join(sorted(unknown))}")
    mats = [m for m in MATERIALS if not wanted or m["id"] in wanted]
    done = {r["seed"]: r for r in api.call("GET", f"/dft/projects/{pid}/runs") if r["status"] == "succeeded"}
    rows = []
    for m in mats:
        seed = f"g6_{m['id']}"
        row = {"id": m["id"], "name": m["name"], "seed": seed, "reference": m["reference"]}
        rows.append(row)
        log(f"\n== {m['name']}")
        try:
            recipe, check, notes = prepare(api, m, args, pid)
            row["notes"] = notes + [f"{i['where']}: {i['message']}" for i in check.get("issues", [])
                                    if i["level"] == "warning"]
            est = Q.rough_seconds(check.get("estimate") or {}, status.get("nprocs") or 1)
            row["estimate_s"] = round(est, 1) if est else None
            log(f"  {'; '.join(notes)}; estimated {row['estimate_s']} s")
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
            qe = (j.get("result") or {}).get("qe") or {}
            row["qe"] = {k: qe.get(k) for k in ("gap_eV", "gap_direct", "band_overlap", "fermi_energy_eV",
                                                "total_magnetization", "absolute_magnetization", "site_moments",
                                                "seconds", "qe_version", "nprocs", "steps")}
            row["seconds"] = qe.get("seconds")
            row["ok"], row["summary"] = judge(m, row["qe"])
            log(f"  {'OK' if row['ok'] else 'CHECK'}: {row['summary']}")
        except Exception as exc:  # noqa: BLE001 - one material's problem must not stop the pilot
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
        save(pid, args.user, f"g6_pilot_report_{stamp}.md", text.encode(), "text/markdown")
        save(pid, args.user, f"g6_pilot_results_{stamp}.json", data.encode(), "application/json")
        log(f"\nsaved in the project \"{args.project}\": g6_pilot_report_{stamp}.md, g6_pilot_results_{stamp}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
