# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""D-3 pilot of the DFT module's formation energies and charge states, through the server the way a user's runs go.

It works in the D-2 pilot's project ("D-2 defect states": tools/dft_pilot/run_defect_states.py), whose defect runs
and host references it reuses:

- Si V_Si (63 atoms): the charge states (default -1 and +1; --charges) made from the neutral run d2_si_v
  (POST /dft/defects/charge, each relaxed), then E_f(E_F) with the image-charge correction (epsilon 11.7) and the
  transition levels. mu_Si comes from the host.
- MoS2 V_S (47 atoms, neutral): the element references of Mo (bcc) and S (the S8 ring in a box) (POST
  /dft/defects/element), then E_f at the Mo-rich and S-rich limits and MoS2's formation enthalpy.

A run that already succeeded in the project is not run again (--rerun). Like the other pilots it runs inside the API
container:

    # PowerShell:  docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_formation.py api:/tmp/run_formation.py
    #              docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_formation.py --user you@example.org --dry-run
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/dft_pilot/run_formation.py api:/tmp/run_formation.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/run_formation.py --user you@example.org

Options: --only si_v,mos2_vs, --charges=-1,1 (Si; with the "=": +2 and -2 add two more relaxations), --dry-run, --rerun,
--project NAME, --poll. The report goes to standard output and is saved in the project as d3_formation_report_<time>.md.

Expected (PBE, ranges from the literature for supercells of this size):
- Si V_Si: E_f(q = 0) 3.0 - 4.0 eV; the charged states' corrections 0.1 - 0.3 eV for |q| = 1 (epsilon 11.7, 63
  atoms); the levels within the (small, ~0.6 eV) PBE gap.
- MoS2 V_S: E_f 2.3 - 3.3 eV S-rich, 0.9 - 1.9 eV Mo-rich (the two differ by MoS2's formation enthalpy / 2 per S);
  the formation enthalpy of MoS2 -3.3 ... -2.0 eV per formula unit (experiment -2.9 eV; with S8 molecules as the S
  reference somewhat more negative).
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

EPS_SI = 11.7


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
    raise SystemExit(f"no DFT project {name!r}: run the D-2 pilot first (tools/dft_pilot/run_defect_states.py)")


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


def final_recipe(job):
    return (job.get("result") or {}).get("relaxed_recipe") or (job.get("params") or {}).get("recipe")


def ensure(api, pid, seed, recipe, done, args, row, kind):
    """Run (or find) the run of ``seed``; returns the job."""
    chk = api.call("POST", "/dft/check", {"recipe": recipe, "project_id": pid})
    if not chk.get("ok"):
        raise RuntimeError(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
    import prayoga_dft.qe as Q
    est = Q.rough_seconds(chk.get("estimate") or {}, row.get("_nprocs") or 1)
    row.setdefault("runs", []).append({"seed": seed, "kind": kind, "atoms": len(recipe["structure"]["atoms"]),
                                       "estimate_s": round(est, 1) if est else None})
    log(f"  {seed}: {len(recipe['structure']['atoms'])} atoms, estimated {row['runs'][-1]['estimate_s']} s")
    if args.dry_run:
        return None
    if seed in done and not args.rerun:
        log(f"  {seed}: already run ({done[seed]})")
        j = wait(api, done[seed], args.poll)
    else:
        jid = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid, "params": {"recipe": recipe, "seed": seed}})["id"]
        log(f"  {seed}: job {jid}")
        j = wait(api, jid, args.poll)
    row["runs"][-1].update({"job_id": j["id"], "status": j["status"],
                            "seconds": ((j.get("result") or {}).get("qe") or {}).get("seconds")})
    if j["status"] != "succeeded":
        raise RuntimeError(f"{seed} {j['status']}: {(j.get('error') or '')[:300]}")
    done[seed] = j["id"]
    return j


def si_v(api, pid, done, args, row):
    if "d2_si_v" not in done:
        raise RuntimeError("no d2_si_v run in the project (the D-2 pilot)")
    neutral = api.call("GET", f"/jobs/{done['d2_si_v']}")
    base = final_recipe(neutral)
    jobs = [neutral["id"]]
    for q in args.charges:
        if q == 0:
            continue
        rec = api.call("POST", "/dft/defects/charge", {"recipe": base, "charge": q, "project_id": pid})["recipe"]
        rec["name"] = f"D-3 pilot: Si V_Si (q = {q:+d})"
        j = ensure(api, pid, f"d3_si_v_q{q:+d}".replace("+", "p").replace("-", "m"), rec, done, args, row, f"q = {q:+d}")
        if j:
            jobs.append(j["id"])
    if args.dry_run:
        return {}
    res = api.call("POST", "/dft/defects/formation", {"job_ids": jobs, "epsilon": EPS_SI})
    rows = {c["q"]: c for c in res["charges"]}
    out, ok = [], True
    e0 = rows[0]["formation_at_vbm_eV"]
    out.append(f"E_f(q=0) = {e0:.3f} eV (expected 3.0-4.0)")
    ok &= 3.0 <= e0 <= 4.0
    for q, c in sorted(rows.items(), reverse=True):
        if q:
            cc = c["correction"]
            out.append(f"q = {q:+d}: E_f at VBM {c['formation_at_vbm_eV']:.3f}, at CBM {c['formation_at_cbm_eV']:.3f} eV; "
                       f"E_corr {cc['e_corr_eV']:.3f} (E_PC {cc['e_pc_eV']:.3f}, alignment {cc['alignment_V']:+.3f} V over "
                       f"{cc['sampled']} atoms, spread {cc.get('alignment_spread_V')})")
            if abs(q) == 1:
                ok &= 0.05 <= cc["e_pc_eV"] <= 0.35
    out.append("transition levels: " + (", ".join(f"{t['label']} at E_VBM + {t['energy_eV']:.3f} eV"
                                                 for t in res["transition_levels"]) or "none in the gap") +
               f" (gap {res['gap_eV']:.3f} eV)")
    out += [f"warning: {w}" for w in res["warnings"]]
    row["result"] = {k: res[k] for k in ("charges", "transition_levels", "gap_eV", "warnings")}
    return {"ok": bool(ok), "summary": out}


def mos2_vs(api, pid, done, args, row):
    if "d2_mos2_vs" not in done:
        raise RuntimeError("no d2_mos2_vs run in the project (the D-2 pilot)")
    neutral = api.call("GET", f"/jobs/{done['d2_mos2_vs']}")
    like = final_recipe(neutral)
    refs = {}
    for el in ("Mo", "S"):
        r = api.call("POST", "/dft/defects/element", {"recipe": like, "element": el, "project_id": pid})
        rec = r["recipe"]
        rec["name"] = f"D-3 pilot: {rec['name']}"
        row.setdefault("notes", []).extend(r["notes"])
        j = ensure(api, pid, f"d3_ref_{el.lower()}", rec, done, args, row, f"{el} reference")
        if j:
            refs[el] = j["id"]
    if args.dry_run:
        return {}
    out, ok, limits = [], True, {}
    for rich in ("S", "Mo"):
        res = api.call("POST", "/dft/defects/formation", {"job_ids": [neutral["id"]], "references": refs, "rich": rich})
        c = res["charges"][0]
        limits[rich] = c["formation_at_vbm_eV"]
        mu = ", ".join(f"{el} {m['mu']:.3f}" for el, m in res["chemical_potentials"].items())
        out.append(f"{rich}-rich: E_f = {c['formation_at_vbm_eV']:.3f} eV (mu: {mu})")
        dh = res.get("formation_enthalpy_eV")
        out += [f"warning: {w}" for w in res["warnings"]]
    out.append(f"MoS2 formation enthalpy {dh:.3f} eV per formula unit (expected -3.3 ... -2.0)")
    ok &= 2.3 <= limits["S"] <= 3.3 and 0.9 <= limits["Mo"] <= 1.9 and -3.3 <= dh <= -2.0
    ok &= abs((limits["S"] - limits["Mo"]) + dh / 2) < 0.01        # the two limits differ by dH / 2 per S
    row["result"] = {"limits": limits, "formation_enthalpy_eV": dh}
    return {"ok": bool(ok), "summary": out}


CASES = {"si_v": ("Si V_Si: charge states (63 atoms)", si_v), "mos2_vs": ("MoS2 V_S: Mo- and S-rich (47 atoms)", mos2_vs)}


def report(rows, meta):
    lines = [f"# D-3 formation energy pilot: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, project "
             f"\"{meta['project']}\", {meta['nprocs']} MPI process(es)", "", "| Case | Check | Runs (real / estimated) | Status |",
             "| --- | --- | --- | --- |"]
    for r in rows:
        runs = "; ".join(f"{x['seed']} {x.get('seconds') or '-'} / {x.get('estimate_s') or '-'} s" for x in r.get("runs", []))
        lines.append(f"| {r['name']} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} | {runs} | "
                     f"{r.get('status')}{(': ' + r['error'][:200]) if r.get('error') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['name']}**", ""] + [f"    {x}" for x in r["summary"]]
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
    ap = argparse.ArgumentParser(description="D-3 pilot of the DFT module's formation energies")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="cases, comma separated: " + ",".join(CASES))
    ap.add_argument("--charges", default="-1,1", help="Si V_Si's charge states besides 0, comma separated")
    ap.add_argument("--project", default="D-2 defect states")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--poll", type=float, default=15.0)
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    try:
        args.charges = sorted({int(x) for x in args.charges.split(",") if x.strip()}, reverse=True)
    except ValueError:
        raise SystemExit("--charges: whole numbers, e.g. -1,1,2") from None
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
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):            # newest first
        if r["status"] == "succeeded" and r["seed"] not in done:
            done[r["seed"]] = r["job_id"]
    rows = []
    for key, (name, fn) in CASES.items():
        if wanted and key not in wanted:
            continue
        row = {"id": key, "name": name, "_nprocs": status.get("nprocs") or 1}
        rows.append(row)
        log(f"\n== {name}")
        try:
            res = fn(api, pid, done, args, row)
            row["status"] = "checked" if args.dry_run else "succeeded"
            row.update(res)
            if res.get("summary"):
                log(f"  {'OK' if res['ok'] else 'CHECK'}:\n    " + "\n    ".join(res["summary"]))
        except Exception as exc:  # noqa: BLE001 - one case's problem must not stop the pilot
            row["status"], row["error"] = "error", str(exc)
            log(f"  error: {exc}")
        row.pop("_nprocs", None)
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "project": args.project, "nprocs": status.get("nprocs")}
    text = report(rows, meta)
    print(text)
    print("```json\n" + json.dumps({"meta": meta, "rows": rows}, indent=1, default=str) + "\n```")
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"d3_formation_report_{stamp}.md", text.encode(), "text/markdown")
        log(f"\nsaved in the project \"{args.project}\": d3_formation_report_{stamp}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
