# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The runs of the DFT module's defect illustrative projects: standard, well-known defects whose results are compared
with experiment, made with the defect builder's settings (narrow smearing for semiconductors and insulators, D-3)
through the server the way a user's runs go. The runs go into the user's DFT project "Defect illustrative projects"
(made if missing); a run that already succeeded there is not run again (--rerun). tools/dft_pilot/
export_defect_examples.py then exports them for examples/dft/.

The k-meshes: Al keeps the host's spacing (a metal); Si V_Si takes 3 x 3 x 3 and NV- 2 x 2 x 2, the usual meshes for
supercells of this size in a semiconductor / insulator (the host's balanced spacing gave 4 x 4 x 4: 16 and 44 h).

Cases (--only; "cu_v" and "si_v216" only when named):
- al_v: the vacancy in aluminium, 107 atoms (3 x 3 x 3 conventional cells), relaxed. Experiment: E_f = 0.67 eV
  (positron annihilation and dilatometry, 0.66 - 0.68). PBE is known to give about 0.6 - 0.7 eV.
- si_v: the vacancy in silicon, 63 atoms, neutral and +1, the symmetry broken before each relaxation, with the host
  reference. Experiment: E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2); EPR (Watkins): V+ has spin 1/2 and a
  tetragonal (D2d) distortion - two pairs of the four neighbours closer together.
- si_v216 (on request; an Advanced-plan example): the same vacancy in 215 atoms (3 x 3 x 3 conventional cells,
  images 16.3 Angstrom apart), k-mesh 2 x 2 x 2. In 63 atoms the vacancy's t2 levels interact with their images and
  spread into a band (about 0.35 eV), so V+ keeps no moment and neither state pairs its neighbours; the larger cell
  is for the EPR facts (V+ spin 1/2, D2d). Each charge state is relaxed at Gamma first (its own run, seed
  ..._relax), then run at 2 x 2 x 2 from the relaxed positions without a relaxation (the energies, levels and
  moments); a short band path (4 points: the supercell's bands are nearly flat). Relaxing at 2 x 2 x 2 would take
  about 120 h per charge state. The relaxation: the atoms within 7 Angstrom of the vacancy move (the rest stay at
  the bulk's positions), energy threshold 1e-3 Ry (5 meV per 215 atoms; the first try, at 1e-4 Ry, ran 28 BFGS
  steps of about 50 min each with every force already below 1e-3 Ry/bohr), and V+ starts from V0's relaxed
  positions. At most 15 BFGS steps: the second try (24 MPI) had every force below 1e-3 Ry/bohr from step 13 and
  the total force flat at 0.0075 Ry/bohr, yet BFGS went on until an SCF failed at step 29 - after 15 steps the run
  goes on from the last positions (a warning, not a failure). The SCFs mix more gently (mixing_beta 0.2, up to 200
  iterations). With the total moment free, V0 came out at 1.44 uB and V+ at 0.23 uB: two more runs at the same
  relaxed positions fix the moment (V0 at 0, the singlet; V+ at 1 uB, spin 1/2, seeds ..._m0 and ..._m1); the
  report compares their energies with the free runs and gives the formation energy and level from the lower state of
  each charge. Runs that can start at once (their relaxation done) are submitted together, so two QE slots
  (QE_CONCURRENCY=2) run them side by side. Needs dft.max_atoms of at least 216 (admin: the user's limits) and a job time limit
  of a day or more.
- nv: the NV- centre in diamond (N next to a C vacancy, charge -1), 127 atoms, spins free, relaxed, with the host
  reference and the N2 molecule for mu_N. Experiment (EPR): the ground state is a spin triplet (S = 1, 2 Bohr
  magnetons), the spin on the three C atoms next to the vacancy (hyperfine: most of it), little on N.
- cu_v (on request): the vacancy in copper, 107 atoms. Experiment 1.28 eV; PBE is known to give about 1.0 - 1.1 eV
  (the vacancy's inner surface is underbound by PBE) - an example of a known error of the functional.

Like the other pilots it runs inside the API container:

    # PowerShell:  docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_defect_examples.py api:/tmp/run_defect_examples.py
    #              docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_defect_examples.py --user you@example.org --dry-run
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/dft_pilot/run_defect_examples.py api:/tmp/run_defect_examples.py
    docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/run_defect_examples.py --user you@example.org

Options: --only al_v,si_v, --dry-run (build and check: sizes and estimated times), --rerun [SEEDS], --protocol (default
balanced), --project NAME, --poll. The report goes to standard output and is saved in the project as
defect_examples_report_<time>.md, the results per case as defect_examples_<case>.json (for the export).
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

H = "0.0 0.0 0.0"


def fcc(a, species, counts, positions):
    h = a / 2
    return (f"{' '.join(species)}\n1.0\n0.0 {h} {h}\n{h} 0.0 {h}\n{h} {h} 0.0\n{' '.join(species)}\n"
            f"{' '.join(str(c) for c in counts)}\nDirect\n" + "\n".join(positions) + "\n")


CASES = {
    "al_v": {"name": "Vacancy in aluminium (107 atoms)", "host": fcc(4.0495, ["Al"], [1], [H]),
             "supercell": "conventional 3 x 3 x 3", "ops": [{"kind": "vacancy", "site": 1}],
             "charges": [0], "relax": {}, "refs": [],
             "checks": {"formation": [0.55, 0.80]},
             "experiment": "E_f = 0.67 eV (positron annihilation, dilatometry: 0.66 - 0.68 eV)"},
    "si_v": {"name": "Vacancy in silicon (63 atoms)", "host": fcc(5.431, ["Si"], [2], [H, "0.25 0.25 0.25"]),
             "supercell": "conventional 2 x 2 x 2", "ops": [{"kind": "vacancy", "site": 1}],
             "charges": [0, 1], "relax": {}, "distort": {"amplitude": 0.1}, "refs": [], "epsilon": 11.7,
             "spin": {"on": "shell"},     # V+ has an odd electron count: spin 1/2 needs collinear spins
             "kmesh": [3, 3, 3],
             "checks": {"formation": [3.0, 4.0], "moment_q": {"1": [0.8, 1.2]}, "pairing": 0.08},
             "experiment": "E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2 eV); V+: spin 1/2, D2d (EPR, Watkins)"},
    "si_v216": {"name": "Vacancy in silicon (215 atoms)", "host": fcc(5.431, ["Si"], [2], [H, "0.25 0.25 0.25"]),
                "optional": True, "supercell": "conventional 3 x 3 x 3", "ops": [{"kind": "vacancy", "site": 1}],
                "charges": [0, 1], "relax": {"etot_conv_thr": 1e-3, "free_radius": 7.0, "nstep": 15},
                "electrons": {"mixing_beta": 0.2}, "electron_maxstep": 200,
                "distort": {"amplitude": 0.1}, "refs": [], "epsilon": 11.7,
                "spin": {"on": "shell"}, "kmesh": [2, 2, 2], "relax_kmesh": [1, 1, 1], "path_points": 4,
                "fixed_moments": {0: 0.0, 1: 1.0},
                "checks": {"formation": [3.0, 4.0], "moment_q": {"1": [0.8, 1.2]}, "pairing": 0.08},
                "experiment": "E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2 eV); V+: spin 1/2, D2d (EPR, Watkins)"},
    "nv": {"name": "NV- centre in diamond (127 atoms)", "host": fcc(3.5668, ["C"], [2], [H, "0.25 0.25 0.25"]),
           "supercell": "4 x 4 x 4", "ops": [{"kind": "substitution", "site": 1, "element": "N"},
                                            {"kind": "vacancy", "site": 1}],
           "charges": [-1], "relax": {}, "spin": {"on": "shell"}, "refs": ["N"], "epsilon": 5.7,
           "kmesh": [2, 2, 2],
           "checks": {"moment_q": {"-1": [1.8, 2.2]}, "on_carbons": 1.0},
           "experiment": "S = 1 ground state (2 Bohr magnetons), the spin on the three C next to the vacancy (EPR)"},
    "cu_v": {"name": "Vacancy in copper (107 atoms)", "host": fcc(3.6149, ["Cu"], [1], [H]), "optional": True,
             "supercell": "conventional 3 x 3 x 3", "ops": [{"kind": "vacancy", "site": 1}],
             "charges": [0], "relax": {}, "refs": [], "checks": {"formation": [0.9, 1.3]},
             "experiment": "E_f = 1.28 eV (positron annihilation); PBE about 1.0 - 1.1 eV (a known underestimate)"},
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


def qsuffix(q):
    return f"q{'p' if q > 0 else 'm' if q < 0 else ''}{abs(q)}"


def plan(api, key, c, args, pid):
    """[(seed, kind, recipe)] of a case: its charge states, the host reference, the element references."""
    host = api.call("POST", "/dft/structure/read", {"text": c["host"], "filename": "POSCAR", "cell": "primitive",
                                                   "spin": "none", "source": "defect illustrative projects",
                                                   "protocol": args.protocol})["recipe"]
    sites = api.call("POST", "/dft/defects/sites", {"recipe": host, "min_distance": 7})
    cell = next((o for o in sites["supercells"]["options"]
                 if o["label"] == c["supercell"] or o["label"].startswith(c["supercell"] + " (")), None)
    if cell is None:
        raise RuntimeError(f"no supercell {c['supercell']!r} (there are: "
                           f"{', '.join(o['label'] for o in sites['supercells']['options'])})")
    body = {"recipe": host, "matrix": cell["matrix"], "operations": c["ops"], "project_id": pid,
            "relax": c.get("relax")}
    for k in ("spin", "distort"):
        if c.get(k):
            body[k] = c[k]
    first = c["charges"][0]
    if first:
        body["charge"] = first
    built = api.call("POST", "/dft/defects/build", body)
    base = built["recipe"]
    if c.get("kmesh"):              # a supercell's own mesh (the host reference and charge states copy it)
        base["scf"] = dict(base.get("scf") or {}, kmesh=list(c["kmesh"]))
        built["notes"] = [n for n in built["notes"] if not n.startswith("SCF k-mesh")] + \
            [f"SCF k-mesh {' x '.join(map(str, c['kmesh']))} (a supercell of this size and gap; the host's spacing "
             "would be denser)"]
    out = []
    for q in c["charges"]:
        rec = base if q == first else api.call("POST", "/dft/defects/charge", {"recipe": base, "charge": q,
                                                                             "project_id": pid})["recipe"]
        rec["name"] = f"{c['name'].split(' (')[0]}: q = {q:+d}" if q else c["name"].split(" (")[0]
        out.append((f"ex_{key}_{qsuffix(q)}", f"q = {q:+d}", rec))
    ref = api.call("POST", "/dft/defects/reference", {"recipe": base, "project_id": pid})["recipe"]
    ref["name"] = f"{c['name'].split(' (')[0]}: host reference ({len(ref['structure']['atoms'])} atoms)"
    out.append((f"ex_{key}_host", "host reference", ref))
    for el in c.get("refs") or []:
        r = api.call("POST", "/dft/defects/element", {"recipe": base, "element": el, "project_id": pid})["recipe"]
        out.append((f"ex_{key}_ref_{el.lower()}", f"{el} reference", r))
    notes = list(built["notes"])
    if c.get("electrons") or c.get("electron_maxstep"):     # gentler SCF mixing (large, nearly metallic cells)
        for _, _, r in out:
            if c.get("electrons"):
                r["electrons"] = dict(r.get("electrons") or {}, **c["electrons"])
            if c.get("electron_maxstep"):
                ex = dict(r.get("extra") or {})
                ex["electrons"] = dict(ex.get("electrons") or {}, electron_maxstep=int(c["electron_maxstep"]))
                r["extra"] = ex
        notes.append(f"SCF: mixing_beta {(c.get('electrons') or {}).get('mixing_beta', 'as the protocol')}, "
                     f"at most {c.get('electron_maxstep', 100)} iterations")
    if c.get("path_points"):          # a short band path (a large supercell's bands are nearly flat)
        for _, _, r in out:
            short_path(r, c["path_points"])
        notes.append(f"band path: {c['path_points']} k-points (the bands of a cell this large are nearly flat)")
    if not c.get("relax_kmesh"):
        return [(s, k, r, None) for s, k, r in out], notes
    # two stages per charge state: the relaxation on a small mesh, then the run on the case's mesh from the relaxed
    # positions (the main loop puts them in), without a relaxation
    staged, first_relax = [], None
    for seed, kind, r in out:
        if r.get("relax") in (None, False):
            staged.append((seed, kind, r, None))
            continue
        r1 = json.loads(json.dumps(r))
        r1["scf"] = dict(r1.get("scf") or {}, kmesh=list(c["relax_kmesh"]))
        r1["name"] = f"{r['name']} (relaxation)"
        r2 = json.loads(json.dumps(r))
        r2.pop("relax", None)
        # the next charge states start from the first one's relaxed positions (fewer steps)
        staged += [(f"{seed}_relax", f"{kind}, relaxation", r1, first_relax), (seed, kind, r2, f"{seed}_relax")]
        first_relax = first_relax or f"{seed}_relax"
    notes.append(f"each charge state relaxed at k-mesh {' x '.join(map(str, c['relax_kmesh']))} first (its own run), "
                 f"then run at {' x '.join(map(str, c['kmesh']))} from the relaxed positions without a relaxation")
    for q, m in (c.get("fixed_moments") or {}).items():      # the same positions with the total moment fixed
        seed = f"ex_{key}_{qsuffix(int(q))}"
        base_run = next((r for s_, _, r, _ in staged if s_ == seed), None)
        if base_run is None:
            continue
        r3 = json.loads(json.dumps(base_run))
        r3["spin"] = "collinear"
        ex = dict(r3.get("extra") or {})
        ex["system"] = dict(ex.get("system") or {}, tot_magnetization=float(m))
        r3["extra"] = ex
        r3["name"] = f"{base_run['name']} (moment fixed at {m:g} uB)"
        staged.append((f"{seed}_m{int(m)}", f"q = {int(q):+d}, moment fixed at {m:g} uB", r3, f"{seed}_relax"))
    if c.get("fixed_moments"):
        notes.append("and with the total moment fixed: " + ", ".join(f"q = {int(q):+d} at {m:g} uB"
                                                                     for q, m in c["fixed_moments"].items()))
    return staged, notes


def short_path(recipe, n):
    """The recipe's band path cut to its first segment with ``n`` points (in place)."""
    path = (recipe.get("bands") or {}).get("path") or {}
    pts = [list(p) for p in path.get("points") or []]
    if len(pts) >= 2:
        recipe["bands"]["path"] = dict(path, points=[pts[0][:3] + [max(1, n - 1), pts[0][4]],
                                                     pts[1][:3] + [1, pts[1][4]]])


def pairing(recipe):
    """The spread (max - min, Angstrom) of the distances between the defect's nearest neighbours (a Jahn-Teller
    distortion pairs them: D2d gives two short and four long)."""
    import numpy as np
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_edit as E
    norm, _ = Q.normalize(recipe)
    cell, frac = E._cell_and_frac(norm)
    shell = ((recipe.get("defect") or {}).get("shells") or [[]])[0]
    d = []
    for i in range(len(shell)):
        for j in range(i + 1, len(shell)):
            v = frac[shell[i] - 1] - frac[shell[j] - 1]
            v -= np.round(v)
            d.append(min(float(np.linalg.norm((v + np.array(t)) @ cell))
                         for t in [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]))
    return (max(d) - min(d), sorted(round(x, 3) for x in d)) if d else (None, [])


def judge(api, key, c, jobs):
    ch, out, ok = c["checks"], [], True
    res = {}
    charge_jobs = [jobs[f"ex_{key}_{qsuffix(q)}"] for q in c["charges"]]
    refs = {el: jobs[f"ex_{key}_ref_{el.lower()}"]["id"] for el in c.get("refs") or []}
    body = {"job_ids": [j["id"] for j in charge_jobs], "host_job": jobs[f"ex_{key}_host"]["id"], "references": refs,
            "epsilon": c.get("epsilon")}
    try:
        f = api.call("POST", "/dft/defects/formation", body)
        res["formation"] = f
        metal = not (f.get("gap_eV") or 0) > 0
        res["metal"] = metal
        for r in f["charges"]:
            if metal:                       # no VBM: the Fermi energy is the reference, q = 0 only
                out.append(f"q = {r['q']:+d}: E_f = {r['formation_at_vbm_eV']:.3f} eV (a metal)")
                continue
            out.append(f"q = {r['q']:+d}: E_f = {r['formation_at_vbm_eV']:.3f} eV at the VBM"
                       + f" ({r['formation_at_cbm_eV']:.3f} at the CBM)"
                       + (f"; E_corr {r['correction']['e_corr_eV']:+.3f}" if r["q"] else ""))
        if f["transition_levels"]:
            out.append("transition levels: " + ", ".join(f"{t['label']} at E_VBM + {t['energy_eV']:.2f} eV"
                                                        for t in f["transition_levels"]))
        if "formation" in ch:
            lo, hi = ch["formation"]
            e0 = next(r["formation_at_vbm_eV"] for r in f["charges"] if r["q"] == c["charges"][0])
            ok &= lo <= e0 <= hi
        out += [f"warning: {w}" for w in f["warnings"]]
    except RuntimeError as exc:
        out.append(f"formation energy: {exc}")
        ok &= "formation" not in ch
    for q, j in zip(c["charges"], charge_jobs):
        qe = (j.get("result") or {}).get("qe") or {}
        rj = jobs.get(f"ex_{key}_{qsuffix(q)}_relax")          # a two-stage case: the relaxation's own run
        rel = qe.get("relax") or ((rj or {}).get("result") or {}).get("qe", {}).get("relax") or {}
        line = f"q = {q:+d}: {rel.get('bfgs_steps')} BFGS steps, {rel.get('energy_change_eV', 0):+.3f} eV, largest move " \
               f"{rel.get('max_displacement_A', 0):.3f} A"
        rr = (j.get("result") or {}).get("relaxed_recipe") or \
            (((rj or {}).get("result") or {}).get("relaxed_recipe") if rj else None)
        if rr and "pairing" in ch:         # only where a pairing is looked for (the vacancy's shell; fcc or NV
            spread, d = pairing(rr)        # shells have distances that differ without any distortion)
            res.setdefault("pairs", {})[str(q)] = d
            if spread is not None:
                line += f"; neighbour distances {d[0]:.3f} - {d[-1]:.3f} A (spread {spread:.3f})"
                ok &= spread >= ch["pairing"]
        mom = qe.get("total_magnetization")
        if mom is not None:
            line += f"; moment {mom:.2f} uB"
            want = (ch.get("moment_q") or {}).get(str(q))
            if want:
                ok &= want[0] <= abs(mom) <= want[1]
        if res.get("metal"):
            out.append(line)
            continue
        try:
            lv = api.call("GET", f"/dft/runs/{j['id']}/defect_levels?host={jobs[f'ex_{key}_host']['id']}")
            m = lv.get("moments") or {}
            res.setdefault("levels", {})[str(q)] = {k: lv.get(k) for k in ("levels", "gap_eV", "moments", "alignment")}
            if m.get("sites"):
                line += f"; on the defect and its neighbours {m.get('region')} uB ({m.get('method')})"
                if "on_carbons" in ch:
                    on_c = sum(s["moment"] for s in m["sites"] if s["element"] == "C" and s["where"] == "shell 1")
                    line += f", on its C neighbours {on_c:.2f}"
                    ok &= on_c >= ch["on_carbons"]
            line += f"; {lv.get('in_gap')} levels in the gap"
        except RuntimeError as exc:
            line += f"; levels: {exc}"
        out.append(line)
    fixed = c.get("fixed_moments") or {}
    if fixed:
        best = {}
        for q, j in zip(c["charges"], charge_jobs):
            e_free = ((j.get("result") or {}).get("qe") or {}).get("total_energy_eV")
            m_free = ((j.get("result") or {}).get("qe") or {}).get("total_magnetization")
            best[q] = (e_free, j["id"], "free")
            m = fixed.get(q)
            fj = jobs.get(f"ex_{key}_{qsuffix(q)}_m{int(m)}") if m is not None else None
            if not fj:
                continue
            e_fix = ((fj.get("result") or {}).get("qe") or {}).get("total_energy_eV")
            if e_free is None or e_fix is None:
                continue
            d = e_fix - e_free
            res.setdefault("fixed_moments", {})[str(q)] = {"moment_fixed": m, "moment_free": m_free,
                                                         "e_fixed_minus_free_eV": round(d, 4)}
            out.append(f"q = {q:+d}: moment fixed at {m:g} uB: {d * 1000:+.0f} meV against the free run "
                       f"({m_free if m_free is None else round(m_free, 2)} uB) - the "
                       f"{'fixed' if d < 0 else 'free'} state is lower")
            if d < 0:
                best[q] = (e_fix, fj["id"], f"moment {m:g} uB")
        if any(v[2] != "free" for v in best.values()):
            try:
                f2 = api.call("POST", "/dft/defects/formation", dict(body, job_ids=[best[q][1] for q in c["charges"]]))
                res["formation_lowest"] = f2
                for r in f2["charges"]:
                    out.append(f"lowest states: q = {r['q']:+d} ({best[r['q']][2]}): E_f = {r['formation_at_vbm_eV']:.3f} eV "
                               "at the VBM")
                if f2["transition_levels"]:
                    out.append("lowest states: transition levels " + ", ".join(
                        f"{t['label']} at E_VBM + {t['energy_eV']:.2f} eV" for t in f2["transition_levels"]))
            except RuntimeError as exc:
                out.append(f"lowest states: formation energy: {exc}")
    return bool(ok), out, res


def main(argv=None, app=None):
    ap = argparse.ArgumentParser(description="the runs of the DFT defect illustrative projects")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="cases, comma separated: " + ",".join(CASES))
    ap.add_argument("--project", default="Defect illustrative projects")
    ap.add_argument("--protocol", default="balanced", choices=("fast", "balanced", "precise"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", nargs="?", const="all", default="",
                    help="run again even when a run succeeded: all (no value) or seeds, comma separated")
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
    wanted = [x for x in args.only.split(",") if x]
    unknown = set(wanted) - set(CASES)
    if unknown:
        raise SystemExit(f"unknown case(s): {', '.join(sorted(unknown))}")
    pid = project_id(api, args.project)
    done = {}
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):
        if r["status"] == "succeeded" and r["seed"] not in done:
            done[r["seed"]] = r["job_id"]
    rows, total = [], 0.0
    for key, c in CASES.items():
        if (wanted and key not in wanted) or (not wanted and c.get("optional")):
            continue
        row = {"id": key, "name": c["name"], "experiment": c["experiment"], "runs": []}
        rows.append(row)
        log(f"\n== {c['name']}")
        try:
            runs, notes = plan(api, key, c, args, pid)
            row["notes"] = notes
            jobs = {}
            presub = {}
            if not args.dry_run:          # runs that can start now (their relaxation done): submitted together
                ready = [(s_, r_, f_) for s_, _, r_, f_ in runs if (s_ not in done or args.rerun == "all"
                                                                   or s_ in args.rerun.split(","))
                         and (f_ is None or f_ in done)]
                if len(ready) > 1:
                    for s_, r_, f_ in ready:
                        if f_:
                            fj = api.call("GET", f"/jobs/{done[f_]}")
                            r_ = json.loads(json.dumps(r_))
                            r_["structure"] = ((fj.get("result") or {}).get("relaxed_recipe") or {})["structure"]
                        try:
                            presub[s_] = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                                                   "params": {"recipe": r_, "seed": s_}})["id"]
                            log(f"  {s_}: job {presub[s_]} (submitted with the others that can start now)")
                        except RuntimeError as exc:
                            log(f"  {s_}: not submitted yet ({str(exc)[:120]})")
            for seed, kind, rec, from_seed in runs:
                if from_seed and not args.dry_run:      # the relaxed positions of the run before
                    relaxed = ((jobs[from_seed].get("result") or {}).get("relaxed_recipe") or {}).get("structure")
                    if not relaxed:
                        raise RuntimeError(f"{from_seed}: no relaxed structure")
                    rec = json.loads(json.dumps(rec))
                    rec["structure"] = relaxed
                chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
                if not chk.get("ok"):
                    raise RuntimeError(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
                est = Q.rough_seconds(chk.get("estimate") or {}, status.get("nprocs") or 1) or 0.0
                total += est
                item = {"seed": seed, "kind": kind, "atoms": len(rec["structure"]["atoms"]), "estimate_s": round(est, 1)}
                row["runs"].append(item)
                log(f"  {seed} ({kind}): {item['atoms']} atoms, estimated {est / 3600:.2f} h")
                if args.dry_run:
                    continue
                again = args.rerun == "all" or seed in args.rerun.split(",")
                if seed in presub:
                    j = wait(api, presub[seed], args.poll)
                elif seed in done and not again:
                    j = wait(api, done[seed], args.poll)
                else:
                    jid = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid,
                                                     "params": {"recipe": rec, "seed": seed}})["id"]
                    log(f"  {seed}: job {jid}")
                    j = wait(api, jid, args.poll)
                item.update(job_id=j["id"], status=j["status"], seconds=((j.get("result") or {}).get("qe") or {}).get("seconds"))
                if j["status"] != "succeeded":
                    raise RuntimeError(f"{seed} {j['status']}: {(j.get('error') or '')[:300]}")
                done[seed] = j["id"]
                jobs[seed] = j
            if args.dry_run:
                row["status"] = "checked"
                continue
            row["ok"], row["summary"], res = judge(api, key, c, jobs)
            row["status"] = "succeeded"
            res.update({"case": key, "experiment": c["experiment"], "runs": row["runs"], "summary": row["summary"]})
            if not args.no_save:
                save(pid, args.user, f"defect_examples_{key}.json", json.dumps(res, indent=1).encode(), "application/json")
            log(f"  {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
        except Exception as exc:  # noqa: BLE001 - one case's problem must not stop the others
            row["status"], row["error"] = "error", str(exc)
            log(f"  error: {exc}")
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "project": args.project, "protocol": args.protocol, "nprocs": status.get("nprocs"),
            "estimated_h": round(total / 3600, 2)}
    lines = [f"# Defect illustrative projects: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, protocol "
             f"{meta['protocol']}, {meta['nprocs']} MPI process(es), project \"{meta['project']}\"; estimated "
             f"{meta['estimated_h']} h in all", "", "| Case | Check | Runs (real / estimated, h) | Status |", "| --- | --- | --- | --- |"]
    for r in rows:
        runs = "; ".join(f"{x['seed']} {(x.get('seconds') or 0) / 3600:.2f} / {x['estimate_s'] / 3600:.2f}" for x in r["runs"])
        lines.append(f"| {r['name']} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} | {runs} | "
                     f"{r['status']}{(': ' + r['error'][:200]) if r.get('error') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['name']}** (experiment: {r['experiment']})", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    print("```json\n" + json.dumps({"meta": meta, "rows": rows}, indent=1, default=str) + "\n```")
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"defect_examples_report_{stamp}.md", text.encode(), "text/markdown")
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
