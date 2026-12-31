# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NiO with DFT+U and DFT+U+V (roadmap 4e): three Hubbard recipes on one AFM-II cell, compared with experiment.
The runs go through the server the way a user's runs go, into the user's DFT project "NiO U+V examples" (made if
missing); a run that already succeeded there is not run again (--rerun [seeds]).

The cell is dft-nio's (4 atoms, rhombohedral AFM-II cell of the experimental rock salt, a = 4.177 A; Ni1 spin up,
Ni2 spin down), written here from scratch, with dft-nio's settings: SSSP efficiency files (GBRV Ni, pslibrary O),
50 / 400 Ry, SCF k-mesh 13 x 14 x 7, Marzari-Vanderbilt smearing 0.01 Ry, ortho-atomic projectors, dft-nio's path.
Only the Hubbard section differs:

- nio_u:  U(Ni 3d) 6.2 eV - dft-nio, the baseline (3.12 eV, 1.68 uB on the stack).
- nio_uo: U(Ni 3d) 7.6, U(O 2p) 3.0 eV - U on the oxygen too (stack run, 10 Dec 2026: 3.79 eV, 1.74 uB).
- nio_uv: U(Ni 3d) 7.65, U(O 2p) 2.52, V(Ni 3d - O 2p, nearest neighbours) 3.15 eV - the PBE+U+V values of
  arXiv 2205.02972, Table 1 (extended ACBN0; PseudoDojo norm-conserving files, Loewdin-orthogonalised atomic
  projectors, a = 4.1704 A; their result 3.79 eV, 1.77 uB).

For each run: the gap (indirect and direct), the Ni moment, and the character of the band edges from projwfc.x's
projections along the path - O 2p or Ni 3d at the top of the valence band, Ni 4s or Ni 3d at the bottom of the
conduction band - and how far above the conduction band minimum the empty Ni 3d band (upper Hubbard band) starts.
Experiment: gap 3.7-4.3 eV (optical absorption, photoemission + inverse photoemission), moment 1.77-1.90 uB (neutron
diffraction); the gap is charge-transfer type (O 2p -> Ni 3d).

Runs inside the API container:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_uv_examples.py api:/tmp/run_uv_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_uv_examples.py --user you@example.org --dry-run

Options: --only nio_u,nio_uo,nio_uv, --dry-run (build and check: estimated times, which QE worker, the V pairs),
--rerun [seeds], --project NAME, --poll. The report goes to standard output and is saved in the project as
uv_report_<time>.md, the results as uv_examples.json (export_uv_examples.py picks them up).
"""
import argparse
import copy
import datetime
import json
import os
import sys
import tempfile
import time

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

PROJECT = "NiO U+V examples"
SOURCE_UV = ("arXiv 2205.02972 (Quantum ESPRESSO, extended ACBN0), Table 1, NiO PBE+U+V: U Ni 3d 7.65, U O 2p 2.52, "
             "V Ni 3d - O 2p 3.15 eV (nearest neighbours); their files PseudoDojo norm-conserving, Loewdin-"
             "orthogonalised atomic projectors, a = 4.1704 A; their result 3.79 eV, 1.77 uB")
SOURCE_UO = "PRAYOGA stack run, 10 Dec 2026: U on Ni 3d and on O 2p (3.79 eV indirect, 1.74 uB)"
EXPERIMENT = {"gap_eV": [3.7, 4.3], "moment_uB": [1.77, 1.90]}
# Two Ni moments: "sphere" - pw.x's moment integrated in a sphere (R = 0.292 alat; summary site_moments); "projected" -
# Tr[n(up)] - Tr[n(down)] on the Hubbard projectors (ortho-atomic = Loewdin; pw.x's "Atomic magnetic moment for
# atom", summary hubbard_moments), the one DFT+U(+V) papers quote.
# The published PBE+U+V numbers: a reference, not a pass/fail - they belong to PseudoDojo norm-conserving files and the
# paper's own projectors and lattice; U and V do not carry over to other files exactly.
PUBLISHED = {"nio_uv": {"gap_eV": 3.79, "moment_uB": 1.77,
                        "note": "arXiv 2205.02972: PseudoDojo norm-conserving files, Loewdin-orthogonalised atomic "
                                "projectors, a = 4.1704 A - not this run's files"}}
# validation against the paper: the gap only
VALIDATION = {"nio_uv": {"gap_eV": [3.79, 0.5]}}
# regression on the stack runs of 11 Dec 2026 (QE 7.5, dft-hubbard-v b2c9397; the first two also = the 10 Dec runs)
REGRESSION = {"nio_u": {"gap_eV": [3.124, 0.05], "moment_sphere_uB": [1.681, 0.02], "moment_projected_uB": [1.714, 0.02]},
              "nio_uo": {"gap_eV": [3.793, 0.05], "moment_sphere_uB": [1.744, 0.02],
                         "moment_projected_uB": [1.782, 0.02]},
              "nio_uv": {"moment_sphere_uB": [1.618, 0.02], "moment_projected_uB": [1.646, 0.02]}}
NAMES = {"gap_eV": ("gap", "eV"), "moment_sphere_uB": ("Ni moment (sphere)", "uB"),
         "moment_projected_uB": ("Ni moment (Hubbard projectors)", "uB")}

A = 2.0885                                               # a / 2 (A): experimental rock salt a = 4.177 A
PATH = [[0.0, 0.0, 0.0, 23, "G"], [-0.5, 0.5, -0.5, 12, "X"], [-0.5, 0.25, -1.0, 8, "W"], [-0.375, 0.0, -1.125, 25, "K"],
        [0.0, 0.0, 0.0, 20, "G"], [0.0, 0.0, -1.0, 14, "L"], [-0.375, 0.375, -0.875, 8, "U"], [-0.5, 0.25, -1.0, 17, "W"],
        [0.0, 0.0, -1.0, 14, "L"], [-0.375, 0.0, -1.125, 1, "K"], [-0.375, 0.375, -0.875, 8, "U"], [-0.5, 0.5, -0.5, 1, "X"]]


def base_recipe(name):
    return {
        "format": "prayoga-qe-recipe", "version": 1, "name": name,
        "description": "NiO, AFM-II order in the 4-atom rhombohedral cell of the experimental rock salt (a = 4.177 A); "
                       "the Hubbard settings compared in the NiO U+V example.",
        "structure": {"lattice": {"ibrav": 0, "vectors": [[-A, A, 0.0], [0.0, -A, A], [A, A, 2 * A]]},
                      "positions": "crystal",
                      "atoms": [["Ni1", 0.0, 0.0, 0.0], ["Ni2", 0.5, 0.0, 0.5], ["O", 0.25, 0.5, 0.25],
                                ["O", 0.75, 0.5, 0.75]]},
        "species": {"Ni1": {"pseudo": "ni_pbe_v1.4.uspp.F.UPF", "starting_magnetization": 0.5},
                    "Ni2": {"pseudo": "ni_pbe_v1.4.uspp.F.UPF", "starting_magnetization": -0.5},
                    "O": {"pseudo": "O.pbe-n-kjpaw_psl.0.1.UPF"}},
        "spin": "collinear",
        "cutoffs": {"ecutwfc": 50, "ecutrho": 400},
        "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
        "scf": {"kmesh": [13, 14, 7]},
        "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": copy.deepcopy(PATH)}},
        "electrons": {"conv_thr": 1e-9},
        "protocol": {"name": "balanced", "library": "SSSP 1.3.0 PBE efficiency"},
    }


def recipes():
    """seed -> (title, recipe)."""
    out = {}
    r = base_recipe("NiO (AFM-II), DFT+U: U(Ni 3d) 6.2 eV")
    r["hubbard"] = {"projector": "ortho-atomic", "u": {"Ni1-3d": 6.2, "Ni2-3d": 6.2}}
    out["nio_u"] = ("DFT+U, U on Ni 3d (6.2 eV)", r)
    r = base_recipe("NiO (AFM-II), DFT+U: U(Ni 3d) 7.6, U(O 2p) 3.0 eV")
    r["hubbard"] = {"projector": "ortho-atomic", "u": {"Ni1-3d": 7.6, "Ni2-3d": 7.6, "O-2p": 3.0}, "source": SOURCE_UO}
    out["nio_uo"] = ("DFT+U, U on Ni 3d (7.6 eV) and O 2p (3.0 eV)", r)
    r = base_recipe("NiO (AFM-II), DFT+U+V: U(Ni 3d) 7.65, U(O 2p) 2.52, V(Ni 3d-O 2p) 3.15 eV")
    r["hubbard"] = {"projector": "ortho-atomic", "u": {"Ni1-3d": 7.65, "Ni2-3d": 7.65, "O-2p": 2.52},
                    "v": [{"pair": ["Ni1-3d", "O-2p"], "shell": 1, "value": 3.15},
                          {"pair": ["Ni2-3d", "O-2p"], "shell": 1, "value": 3.15}],
                    "source": SOURCE_UV}
    out["nio_uv"] = ("DFT+U+V (arXiv 2205.02972)", r)
    return out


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


# ------------------------------------------------------------------------------------------------ analysis
L_NAMES = ("s", "p", "d", "f")


def edges(xml_path, proj, species):
    """The band edges of a collinear run along the path, with each edge state's character.

    xml_path: the bands run's pw.x XML; proj: {"up": read_projwfc(...), "down": ...}; species: element of each atom.
    Character: the state's projections summed by element and angular momentum, normalised (Ni s is Ni 4s: the 3s
    semicore states lie 100 eV down). Also the lowest empty state that is at least half Ni d (the upper Hubbard
    band) and its height above the conduction band minimum."""
    import numpy as np
    from prayoga_dft.qe_defect_states import _bands_xml
    b = _bands_xml(xml_path)
    ef, ch = b.get("fermi_energy"), b["channels"]
    if ef is None:
        raise ValueError("the bands file has no Fermi energy")
    allv = np.concatenate([a.ravel() for a in ch.values()])
    vbm, cbm = float(allv[allv <= ef].max()), float(allv[allv > ef].min())
    occ = np.max([np.where(a <= ef, a, -np.inf).max(axis=1) for a in ch.values()], axis=0)
    emp = np.min([np.where(a > ef, a, np.inf).min(axis=1) for a in ch.values()], axis=0)
    kd = int(np.argmin(emp - occ))
    out = {"gap_eV": round(cbm - vbm, 4), "direct_gap_eV": round(float(emp[kd] - occ[kd]), 4), "direct_gap_k": kd}

    def where(val):
        for c, a in ch.items():
            hit = np.argwhere(np.abs(a - val) < 1e-6)
            if hit.size:
                return c, int(hit[0][0]), int(hit[0][1])
        raise ValueError(f"no state at {val} eV")

    def character(c, ik, ib):
        p = proj.get(c)
        if p is None:
            return {}
        w = {}
        for ia in range(min(p["atom_l"].shape[0], len(species))):
            for il, ln in enumerate(L_NAMES):
                v = float(p["atom_l"][ia, il, ik, ib])
                if v > 1e-4:
                    key = f"{species[ia]} {ln}"
                    w[key] = w.get(key, 0.0) + v
        tot = sum(w.values()) or 1.0
        return {k: round(v / tot, 3) for k, v in sorted(w.items(), key=lambda kv: -kv[1]) if v / tot >= 0.005}

    for name, val in (("vbm", vbm), ("cbm", cbm)):
        c, ik, ib = where(val)
        out[name] = {"channel": c, "k": ik, "band": ib + 1, "character": character(c, ik, ib)}
    best = None
    for c, a in ch.items():
        for ik in range(a.shape[0]):
            for ib in np.nonzero(a[ik] > ef)[0]:
                if best is not None and a[ik, ib] >= best[0]:
                    continue
                if sum(v for k, v in character(c, ik, int(ib)).items() if k == "Ni d") >= 0.5:
                    best = (float(a[ik, ib]), c, ik, int(ib))
    if best:
        out["ni_d_empty"] = {"above_cbm_eV": round(best[0] - cbm, 3), "channel": best[1], "k": best[2],
                             "band": best[3] + 1}
    return out


def edge_text(chi, top=2):
    return ", ".join(f"{k} {100 * v:.0f} %" for k, v in list(chi.items())[:top]) or "-"


def analyse(seed, summary, files, species=("Ni", "Ni", "O", "O")):
    """(ok, lines, numbers) of one run: summary is the job's result["qe"]; files the run's qe_bands.xml,
    qe_projwfc_up / _down and (for the moments on the Hubbard projectors when the summary lacks them: runs made
    before 11 Dec 2026) qe_scf.out, as bytes."""
    from prayoga_dft.qe_defect_states import read_projwfc
    qe = summary or {}
    mom = [abs(m) for m in (qe.get("site_moments") or [])[:2]]
    hm = qe.get("hubbard_moments")
    if not hm and files.get("qe_scf.out"):
        from prayoga_dft.qe_run import hubbard_moments
        hm = hubbard_moments(files["qe_scf.out"].decode("utf-8", "replace"), {"hubbard": {"projector": "ortho-atomic"}})
    pm = [abs(a["moment"]) for a in (hm or {}).get("atoms", []) if str(a.get("label", "Ni")).startswith("Ni")
          or a["atom"] <= 2][:2]
    n = {"gap_eV": qe.get("gap_eV"), "moment_sphere_uB": round(sum(mom) / len(mom), 3) if mom else None,
         "moment_projected_uB": round(sum(pm) / len(pm), 3) if pm else None,
         "total_magnetization": qe.get("total_magnetization"), "hubbard_v": qe.get("hubbard_v")}
    with tempfile.TemporaryDirectory() as d:
        paths = {}
        for name, data in files.items():
            paths[name] = os.path.join(d, name)
            with open(paths[name], "wb") as fh:
                fh.write(data)
        proj = {c: read_projwfc(paths[f"qe_projwfc_{c}"], len(species)) for c in ("up", "down")
                if f"qe_projwfc_{c}" in paths}
        n.update(edges(paths["qe_bands.xml"], proj, list(species)))
    n["path_gap_eV"] = n["gap_eV"]
    if qe.get("gap_eV") is not None:                     # the run's own number (the same path; kept as the run reports it)
        n["gap_eV"] = qe["gap_eV"]
    pmt = f"{n['moment_projected_uB']:.3f}" if n["moment_projected_uB"] is not None else "-"
    lines = [f"gap {n['gap_eV']:.3f} eV ({'direct' if qe.get('gap_direct') else 'indirect'}; smallest direct gap on the "
             f"path {n['direct_gap_eV']:.3f} eV), Ni moment {n['moment_sphere_uB']:.3f} uB (sphere) / {pmt} uB "
             f"(Hubbard projectors), net {n['total_magnetization']}",
             f"valence band top: {edge_text(n['vbm']['character'])}; conduction band bottom: "
             f"{edge_text(n['cbm']['character'])}"
             + (f"; empty Ni 3d from {n['ni_d_empty']['above_cbm_eV']:.2f} eV above it" if n.get("ni_d_empty") else "")]
    if n.get("hubbard_v"):
        v = n["hubbard_v"]
        lines.append(f"V pairs: {v.get('pairs')} written, pw.x's table {v.get('pw_table')} - "
                     f"{'DIFFERENT: ' + '; '.join(v['mismatch'][:3]) if v.get('mismatch') else 'the same'}")
    ok = not (n.get("hubbard_v") or {}).get("mismatch")
    for kind, table in (("validation", VALIDATION), ("regression", REGRESSION)):
        for key, (ref, tol) in (table.get(seed) or {}).items():
            got = n.get(key)
            good = got is not None and abs(got - ref) <= tol
            ok = ok and good
            name, unit = NAMES[key]
            lines.append(f"{kind}: {name} {'-' if got is None else format(got, '.3f')} {unit} against {ref} +- {tol} - "
                         f"{'OK' if good else 'OUTSIDE'}")
    if seed in PUBLISHED:
        p = PUBLISHED[seed]
        lines.append(f"published (a reference, not a check): {p['gap_eV']} eV, {p['moment_uB']} uB ({p['note']})")
    g, m = EXPERIMENT["gap_eV"], EXPERIMENT["moment_uB"]

    def where(x, lo, hi):
        return "-" if x is None else "inside" if lo <= x <= hi else "below" if x < lo else "above"
    lines.append(f"experiment {g[0]}-{g[1]} eV, {m[0]}-{m[1]} uB: gap {where(n['gap_eV'], *g)}, moment "
                 f"{where(n['moment_projected_uB'], *m)} (projected), {where(n['moment_sphere_uB'], *m)} (sphere)")
    return ok, lines, n


def pseudo_text(rec):
    """The pseudopotential files of a recipe, one per element."""
    seen = {}
    for sp, d in (rec.get("species") or {}).items():
        el = "".join(c for c in sp if c.isalpha())
        seen.setdefault(el, d.get("pseudo"))
    return ", ".join(f"{el}: {f}" for el, f in seen.items())


def run_files(job_id, names=("qe_bands.xml", "qe_projwfc_up", "qe_projwfc_down", "qe_scf.out")):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, StoredFile
    from prayoga_server.storage import get_storage
    st = get_storage()
    with session_factory()() as s:
        j = s.get(Job, job_id)
        files = (j.result or {}).get("qe_files") or {}
        data = {}
        for n in names:
            f = s.get(StoredFile, files.get(n) or "")
            if f is not None and f.status == "ready":
                data[n] = st.get_bytes(f.key)
    return data


def wait_all(api, ids, poll, pending=(), pid=None):
    last = {}
    pending = list(pending)
    while True:
        while pending:
            seed, rec = pending[0]
            try:
                j = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                               "params": {"recipe": rec, "seed": seed}})
                ids[seed] = j["id"]
            except RuntimeError as exc:
                if " 403 " not in str(exc) and " 429 " not in str(exc):
                    raise
                if seed not in last:
                    log(f"  {seed}: waiting for a free job slot ({str(exc)[:120]})")
                    last[seed] = "waiting"
                break
            log(f"  {seed}: job {ids[seed]} on queue {j.get('queue')}")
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


def table(rows):
    """The comparison table (markdown) of the analysed runs."""
    g, m = EXPERIMENT["gap_eV"], EXPERIMENT["moment_uB"]
    out = ["| Recipe | Gap (eV) | Smallest direct gap (eV) | Ni moment, sphere (uB) | Ni moment, Hubbard projectors (uB) "
           "| Valence band top | Conduction band bottom | Empty Ni 3d above it (eV) |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        n = r.get("numbers")
        if not n:
            continue
        pm = n.get("moment_projected_uB")
        out.append(f"| {r['title']} | {n['gap_eV']:.2f} | {n['direct_gap_eV']:.2f} | {n['moment_sphere_uB']:.2f} | "
                   f"{'-' if pm is None else format(pm, '.2f')} | "
                   f"{edge_text(n['vbm']['character'])} | {edge_text(n['cbm']['character'])} | "
                   f"{(n.get('ni_d_empty') or {}).get('above_cbm_eV', '-')} |")
    out.append(f"| Experiment | {g[0]}-{g[1]} | | | {m[0]}-{m[1]} (neutrons) | O 2p (charge transfer) | | |")
    return out


def main(argv=None, app=None):
    ap = argparse.ArgumentParser(description="NiO with DFT+U and DFT+U+V (4e)")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="runs, comma separated: " + ",".join(recipes()))
    ap.add_argument("--project", default=PROJECT)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", nargs="?", const="all", default="")
    ap.add_argument("--poll", type=float, default=30.0)
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    import prayoga_dft.qe as Q
    from prayoga_server.config import get_settings
    from prayoga_server.products import dft as KQ
    s = get_settings()
    api = Api(client_for(args.user, app))
    status = api.call("GET", "/dft")
    if not status["allowed"]:
        raise SystemExit(f"{args.user} may not run Quantum ESPRESSO here")
    if not status["available"] and not args.dry_run:
        raise SystemExit("Quantum ESPRESSO is not available on this server")
    wanted = [x for x in args.only.split(",") if x]
    unknown = set(wanted) - set(recipes())
    if unknown:
        raise SystemExit(f"unknown run(s): {', '.join(sorted(unknown))}")
    pid = project_id(api, args.project)
    done = {}
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):
        if r["status"] == "succeeded" and r["seed"] not in done:
            done[r["seed"]] = r["job_id"]
    rows, todo, total = [], [], 0.0
    for seed, (title, rec) in recipes().items():
        if wanted and seed not in wanted:
            continue
        chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
        if not chk.get("ok"):
            raise SystemExit(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
        for i in chk.get("issues", []):
            if i["level"] in ("warning", "note") and "hubbard" in str(i.get("where", "")):
                log(f"    {seed} {i['level']}: {i['where']}: {i['message'][:200]}")
            elif i["level"] == "warning":
                log(f"    {seed} warning: {i['where']}: {i['message'][:160]}")
        lane = KQ.route_qe({"recipe": rec}) or KQ.QE_QUEUE
        n = s.qe_small_nprocs if lane == KQ.QE_SMALL_QUEUE else (status.get("nprocs") or 1)
        e = chk.get("estimate") or {}
        est = Q.rough_seconds({"work": e.get("work") or 0}, n) or 0.0
        total += est
        rows.append({"seed": seed, "title": title, "queue": lane, "estimate_s": round(est, 1),
                     "hubbard": rec["hubbard"], "pseudopotentials": pseudo_text(rec)})
        log(f"  {seed}: {e.get('kpoints_scf_irr')} SCF / {e.get('kpoints_bands')} path k-points, {e.get('bands')} bands; "
            f"estimated {est / 60:.0f} min on {n} processes (queue {lane})")
        todo.append((seed, rec))
    results = {}
    if not args.dry_run:
        ids, pending = {}, []
        for seed, rec in todo:
            again = args.rerun == "all" or seed in args.rerun.split(",")
            if seed in done and not again:
                ids[seed] = done[seed]
            else:
                pending.append((seed, rec))
        jobs = wait_all(api, ids, args.poll, pending, pid)
        for row in rows:
            j = jobs.get(row["seed"])
            if j is None:
                continue
            res = j.get("result") or {}
            row.update(job_id=j["id"], status=j["status"], seconds=(res.get("qe") or {}).get("seconds"))
            if j["status"] != "succeeded":
                row["error"] = (j.get("error") or "")[:300]
                continue
            try:
                row["ok"], row["summary"], row["numbers"] = analyse(row["seed"], res.get("qe"), run_files(j["id"]))
                log(f"  {row['seed']}: {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
            except Exception as exc:  # noqa: BLE001
                row["status"], row["error"] = "error", str(exc)
                log(f"  {row['seed']}: error: {exc}")
        results = {"runs": rows, "experiment": EXPERIMENT, "published": PUBLISHED, "validation": VALIDATION,
                   "regression": REGRESSION, "sources": {"nio_uv": SOURCE_UV, "nio_uo": SOURCE_UO}}
        if not args.no_save:
            save(pid, args.user, "uv_examples.json", json.dumps(results, indent=1).encode(), "application/json")
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# NiO U+V examples: {s.public_url or 'this site'}", "",
             f"{when}, user {args.user}, project \"{args.project}\"; estimated {total / 3600:.2f} h in all", "",
             "Pseudopotentials: " + "; ".join(sorted({r["pseudopotentials"] for r in rows})) + ". Ni moments: "
             "\"sphere\" = pw.x's sphere-integrated moment (R = 0.292 alat); \"Hubbard projectors\" = Tr[n(up)] - "
             "Tr[n(down)] on the ortho-atomic (Loewdin) projectors, the one DFT+U(+V) papers quote.", "",
             "| Run | Check | Queue | Real / estimated (min) | Status |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        chk = "OK" if r.get("ok") else "CHECK" if r.get("summary") else "-"
        lines.append(f"| {r['title']} | {chk} | {r['queue']} | {(r.get('seconds') or 0) / 60:.1f} / {r['estimate_s'] / 60:.1f} | "
                     f"{r.get('status', 'checked')}{(': ' + r['error']) if r.get('error') else ''} |")
    if any(r.get("numbers") for r in rows):
        lines += [""] + table(rows)
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['title']}**", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"uv_report_{stamp}.md", text.encode(), "text/markdown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
