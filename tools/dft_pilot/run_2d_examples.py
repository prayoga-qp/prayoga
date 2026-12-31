# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""2D illustrative projects (Tier A): MoS2 from the monolayer to the bulk, and the TMD monolayers with spin-orbit
coupling. The runs go through the server the way a user's runs go, into the user's DFT project "2D examples" (made
if missing); a run that already succeeded there is not run again (--rerun [seeds]). Runs are submitted as the plan's
limit on jobs running or queued at once allows.

Cases (--only):
- mos2_layers: MoS2 monolayer, bilayer (2H stacking) and bulk 2H, all at the experimental bulk structure (a 3.160 A,
  c 12.294 A, S height 1.586 A; the bilayer's layers 6.147 A apart, as in the bulk), so no van der Waals correction
  is needed. Balanced protocol (SSSP), one cutoff for the three runs. Experiment (photoluminescence, Mak et al. 2010;
  Splendiani et al. 2010): monolayer direct, optical gap about 1.9 eV; bilayer indirect, about 1.6 eV; bulk indirect,
  1.29 eV. PBE: about 1.7 / 1.2 - 1.5 / 0.8 - 1.0 eV - too small, but the same trend and the same direct -> indirect
  change.
- tmd_soc: MoS2, MoSe2, WS2 and WSe2 monolayers with spin-orbit coupling (PseudoDojo: the fully relativistic files),
  and WSe2 without it (the scalar-relativistic files of the same family, the same cutoffs). Experimental bulk lattices
  and chalcogen heights (Schutte et al. 1987). The valence band at K splits; PBE (Zhu, Cheng and Schwingenschloegl 2011;
  Kormanyos et al. 2015): about 0.148, 0.186, 0.43, 0.46 eV; experiment (A - B exciton splitting): about 0.15, 0.20,
  0.40, 0.43 eV. The conduction band at K splits by a few to a few tens of meV.

- mos2_stacking: the MoS2 bilayer in 2H stacking (the second layer rotated: inversion symmetric, P-3m1) and in 3R
  stacking (the second layer shifted: no inversion, P3m1), each with and without spin-orbit coupling (PseudoDojo, one
  cutoff for the four); the layers as far apart as in each polytype's bulk (6.147 / 6.123 A). With spin-orbit
  coupling every band of 2H stays doubly degenerate (inversion + time reversal), while 3R's pairs split away from
  Gamma and M. Experiment: spin-resolved ARPES finds spin-split, spin-polarised valence bands at K in 3R bulk
  (Suzuki et al. 2014); 3R bilayers give a strong second harmonic, 2H ones almost none. The gaps of the two
  stackings nearly agree.

Runs inside the API container:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_2d_examples.py api:/tmp/run_2d_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_2d_examples.py --user you@example.org --dry-run

Options: --only mos2_layers,mos2_stacking,tmd_soc, --dry-run (build and check: sizes and estimated times), --rerun [seeds],
--project NAME, --poll. The report goes to standard output and is saved in the project as twod_report_<time>.md, the
results per case as twod_<case>.json (export_2d_examples.py picks them up).
"""
import argparse
import datetime
import json
import math
import re
import sys
import time
import xml.etree.ElementTree as ET
import os

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

HARTREE_EV = 27.211386245988
T1, T2 = "0.3333333333 0.6666666667", "0.6666666667 0.3333333333"


def monolayer(name, M, X, a, h, c=20.0):
    """A 1H (trigonal prismatic) monolayer: M at the middle of a cell c high, X at +- h above and below."""
    z0 = 0.5
    return (f"{name}\n1.0\n{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n{M} {X}\n1 2\nDirect\n"
            f"{T2} {z0}\n{T1} {z0 + h / c:.10f}\n{T1} {z0 - h / c:.10f}\n")


def bilayer(name, M, X, a, h, d, c=28.0):
    """Two layers in 2H stacking (the second rotated: M over X), their metal planes d apart, centred in a cell c high."""
    z1, z2 = (c - d) / 2, (c + d) / 2
    f = lambda z: f"{z / c:.10f}"  # noqa: E731
    return (f"{name}\n1.0\n{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n{M} {X}\n2 4\nDirect\n"
            f"{T2} {f(z1)}\n{T1} {f(z2)}\n"
            f"{T1} {f(z1 - h)}\n{T1} {f(z1 + h)}\n{T2} {f(z2 - h)}\n{T2} {f(z2 + h)}\n")


def bilayer3r(name, M, X, a, h, d, c=28.0):
    """Two layers in 3R stacking (the second shifted, not rotated: both point the same way; its M over the first
    layer's X, its X over the hollow), their metal planes d apart. No inversion centre (P3m1)."""
    z1, z2 = (c - d) / 2, (c + d) / 2
    f = lambda z: f"{z / c:.10f}"  # noqa: E731
    return (f"{name}\n1.0\n{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n{M} {X}\n2 4\nDirect\n"
            f"{T2} {f(z1)}\n{T1} {f(z2)}\n"
            f"{T1} {f(z1 - h)}\n{T1} {f(z1 + h)}\n0.0 0.0 {f(z2 - h)}\n0.0 0.0 {f(z2 + h)}\n")


def bulk2h(name, M, X, a, c, h):
    """2H bulk (P6_3/mmc): M at (1/3, 2/3, 1/4) and (2/3, 1/3, 3/4), X at +- h about each."""
    u = h / c
    return (f"{name}\n1.0\n{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n{M} {X}\n2 4\nDirect\n"
            f"{T2} 0.25\n{T1} 0.75\n{T1} {0.25 - u:.10f}\n{T1} {0.25 + u:.10f}\n{T2} {0.75 - u:.10f}\n{T2} {0.75 + u:.10f}\n")


# experimental bulk structures: a, c (A), chalcogen height above the metal plane h = (3/4 - z) c (A)
TMD = {"MoS2": ("Mo", "S", 3.160, 12.294, 1.586), "MoSe2": ("Mo", "Se", 3.288, 12.927, 1.667),
       "WS2": ("W", "S", 3.153, 12.323, 1.577), "WSe2": ("W", "Se", 3.282, 12.960, 1.672)}

CASES = {
    "mos2_layers": {
        "name": "MoS2 from the monolayer to the bulk", "kind": "layers",
        "runs": {"mono": ("MoS2 monolayer", "mono", 187), "bi": ("MoS2 bilayer (2H stacking)", "bi", 164),
                 "bulk": ("MoS2 bulk (2H)", "bulk", 194)},
        # gap ranges (PBE at the experimental structure), direct or not, where the valence band top must be
        "checks": {"mono": {"gap": [1.55, 1.90], "direct": True, "vbm": "K"},
                   "bi": {"gap": [1.00, 1.60], "direct": False, "vbm": "\u0393"},
                   "bulk": {"gap": [0.70, 1.15], "direct": False, "vbm": "\u0393"}},
        "experiment": "monolayer direct, about 1.9 eV (optical); bilayer indirect, about 1.6 eV; bulk indirect, 1.29 eV",
    },
    "mos2_stacking": {
        "name": "MoS2 bilayers: 2H against 3R stacking", "kind": "stacking",
        # (title, stacking, spin, space group); the layers' spacing from each polytype's bulk: 2H c/2 = 6.147 A,
        # 3R c/3 = 6.123 A (a 3.163, c 18.37)
        "runs": {"bi3r_soc": ("MoS2 bilayer, 3R stacking, with spin-orbit coupling", "3r", "soc", 156),
                 "bi2h_soc": ("MoS2 bilayer, 2H stacking, with spin-orbit coupling", "2h", "soc", 164),
                 "bi3r": ("MoS2 bilayer, 3R stacking", "3r", "none", 156),
                 "bi2h": ("MoS2 bilayer, 2H stacking", "2h", "none", 164)},
        # the largest splitting of the top valence pair / the lowest conduction pair along the path (eV): zero in 2H
        # (inversion + time reversal: every band doubly degenerate), not in 3R
        "checks": {"degenerate_2h": 0.005, "split_3r": 0.010, "gap_close": 0.10},
        "experiment": "3R MoS2 keeps spin-polarised, spin-split valence bands at K (spin-resolved ARPES on 3R bulk, "
                      "Suzuki et al. 2014) and a strong second-harmonic signal from bilayers on; 2H bilayers and bulk "
                      "have inversion symmetry, spin-degenerate bands and almost no second harmonic",
    },
    "tmd_soc": {
        "name": "TMD monolayers with spin-orbit coupling", "kind": "soc",
        "runs": {"mos2": ("MoS2", "soc", 187), "mose2": ("MoSe2", "soc", 187), "ws2": ("WS2", "soc", 187),
                 "wse2": ("WSe2", "soc", 187), "wse2_nosoc": ("WSe2", "none", 187)},
        # valence-band splitting at K: [PBE reference, tolerance], experiment (A - B excitons)
        "checks": {"mos2": {"split": [0.148, 0.03], "exp": 0.15}, "mose2": {"split": [0.186, 0.03], "exp": 0.20},
                   "ws2": {"split": [0.43, 0.04], "exp": 0.40}, "wse2": {"split": [0.46, 0.04], "exp": 0.43},
                   "nosoc_gap_drop": [0.12, 0.40]},
        "experiment": "valence-band splitting at K (A - B excitons): MoS2 about 0.15, MoSe2 0.20, WS2 0.40, WSe2 0.43 eV",
    },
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


def dojo_sr(status):
    """The scalar-relativistic PseudoDojo library of this server (its fully relativistic companion serves the
    spin-orbit runs), or None."""
    libs = status.get("libraries") or []
    names = [x.get("name") if isinstance(x, dict) else x for x in libs]
    names += list(((status.get("library") or {}).get("sources")) or [])
    for x in libs:
        if isinstance(x, dict) and "dojo" in str(x.get("name", "")).lower() and x.get("relativistic") != "full":
            return x["name"]
    for n in names:
        if n and "dojo" in n.lower() and "fr" not in n.lower().split():
            return n
    return None


def read(api, text, spin, cell, library=None, name=None):
    body = {"text": text, "filename": "POSCAR", "cell": cell, "spin": spin, "source": "2D examples (experimental "
            "structure)", "protocol": "balanced"}
    if library:
        body["library"] = library
    r = api.call("POST", "/dft/structure/read", body)
    rec, info = r["recipe"], r["info"]
    if name:
        rec["name"] = name
    return rec, info


def plan(api, key, c, status):
    """[(seed, kind, recipe)] and notes."""
    out, notes = [], []
    if c["kind"] == "layers":
        M, X, a, cb, h = TMD["MoS2"]
        texts = {"mono": (monolayer("MoS2 monolayer", M, X, a, h), "as_given"),
                 "bi": (bilayer("MoS2 bilayer 2H", M, X, a, h, cb / 2), "as_given"),
                 "bulk": (bulk2h("MoS2 2H bulk", M, X, a, cb, h), "primitive")}
        recs = {}
        for role, (title, _, sg) in c["runs"].items():
            text, cell = texts[role]
            rec, info = read(api, text, "none", cell, name=title)
            got = (info.get("spacegroup") or {}).get("number")
            notes.append(f"{role}: {info.get('formula')} {(info.get('spacegroup') or {}).get('symbol')} ({got}), "
                         f"{info['atoms']['used']} atoms, k-mesh {rec['scf'].get('kmesh')}"
                         + ("" if got == sg else f" - space group {sg} expected"))
            recs[role] = rec
        ew = max(float(r["cutoffs"]["ecutwfc"]) for r in recs.values())
        er = max(float(r["cutoffs"].get("ecutrho") or 4 * ew) for r in recs.values())
        for role, rec in recs.items():
            rec["cutoffs"] = {"ecutwfc": ew, "ecutrho": er}
            out.append((f"t_{key}_{role}", role, rec))
        notes.append(f"cutoffs {ew:g} / {er:g} Ry for the three runs")
        return out, notes
    lib = dojo_sr(status)
    if lib is None:
        raise RuntimeError("no PseudoDojo library on this server (tools/qe_pseudo/install_libraries.py)")
    notes.append(f"library {lib} (its fully relativistic companion for the spin-orbit runs)")
    if c["kind"] == "stacking":
        M, X, a, cb, h = TMD["MoS2"]
        recs = {}
        for role, (title, stack, spin, sg) in c["runs"].items():
            text = bilayer("MoS2 bilayer 2H", M, X, a, h, cb / 2) if stack == "2h" else \
                bilayer3r("MoS2 bilayer 3R", M, X, a, h, 18.37 / 3)
            rec, info = read(api, text, spin, "as_given", lib, title)
            got = (info.get("spacegroup") or {}).get("number")
            files = ", ".join(f"{k}: {v.get('pseudo')}" for k, v in rec["species"].items())
            notes.append(f"{role}: {(info.get('spacegroup') or {}).get('symbol')} ({got}), {files}; k-mesh "
                         f"{rec['scf'].get('kmesh')}" + ("" if got == sg else f" - space group {sg} expected"))
            recs[role] = rec
        ew = max(float(r["cutoffs"]["ecutwfc"]) for r in recs.values())
        er = max(float(r["cutoffs"].get("ecutrho") or 4 * ew) for r in recs.values())
        for role, rec in recs.items():
            rec["cutoffs"] = {"ecutwfc": ew, "ecutrho": er}
            out.append((f"t_{key}_{role}", role, rec))
        notes.append(f"cutoffs {ew:g} / {er:g} Ry for the four runs")
        return out, notes
    soc = {}
    for role, (formula, spin, sg) in c["runs"].items():
        M, X, a, _, h = TMD[formula]
        title = f"{formula} monolayer" + (" with spin-orbit coupling" if spin == "soc" else " without spin-orbit coupling")
        rec, info = read(api, monolayer(formula, M, X, a, h), spin, "as_given", lib, title)
        got = (info.get("spacegroup") or {}).get("number")
        files = ", ".join(f"{k}: {v.get('pseudo')}" for k, v in rec["species"].items())
        notes.append(f"{role}: {files}; cutoffs {rec['cutoffs']['ecutwfc']:g} / {rec['cutoffs'].get('ecutrho')} Ry; "
                     f"k-mesh {rec['scf'].get('kmesh')}" + ("" if got == sg else f" - space group {got}, {sg} expected"))
        if spin == "soc":
            soc[formula] = rec
        else:                                   # the same cutoffs as the spin-orbit run: only the coupling differs
            rec["cutoffs"] = dict(soc[formula]["cutoffs"])
            notes.append(f"{role}: cutoffs set to the spin-orbit run's")
        out.append((f"t_{key}_{role}", role, rec))
    return out, notes


# ------------------------------------------------------------------------------------------------ band analysis
def _label(s):
    return "\u0393" if str(s).upper() in ("G", "GAMMA", "\\GAMMA", "\u0393") else str(s)


def band_edges(xml: bytes, recipe: dict, nelec: float) -> dict:
    """The band edges along the path from pw.x's XML: the valence top and the conduction bottom (value, where), the
    gap, direct or not, the valence and conduction splittings at K (spin-orbit runs: the two highest valence and the
    two lowest conduction states there), and E_v(K) - E_v(G)."""
    import prayoga_dft.qe as Q
    root = ET.fromstring(xml)
    bs = root.find("output/band_structure")
    noncolin = (bs.findtext("noncolin") or "false").strip().lower() == "true"
    lsda = (bs.findtext("lsda") or "false").strip().lower() == "true"
    if lsda:
        raise ValueError("a spin-polarised run: not analysed here")
    ks = bs.findall("ks_energies")
    kc = [[float(x) for x in k.find("k_point").text.split()] for k in ks]
    eig = [[float(x) * HARTREE_EV for x in k.find("eigenvalues").text.split()] for k in ks]
    nv = int(round(nelec)) if noncolin else int(round(nelec / 2))
    iv, ic = nv - 1, nv
    norm, _ = Q.normalize(recipe)
    pts = norm["bands"]["path"]["points"]
    nodes, idx = [], 0
    for i, p in enumerate(pts):
        nodes.append((idx, _label(p["label"]), p["n"]))
        idx += p["n"] if i < len(pts) - 1 else 0
    if nodes[-1][0] != len(ks) - 1:
        raise ValueError(f"the path's nodes ({nodes[-1][0] + 1} points) do not match the {len(ks)} k-points")
    dist = [0.0]
    for a, b in zip(kc, kc[1:]):
        dist.append(dist[-1] + math.dist(a, b))

    def where(i):
        for j, (n_i, lab, _) in enumerate(nodes):
            if n_i == i:
                return lab
        for (a_i, a, _), (b_i, b, _) in zip(nodes, nodes[1:]):
            if a_i < i < b_i:
                t = (dist[i] - dist[a_i]) / ((dist[b_i] - dist[a_i]) or 1.0)
                if {a, b} == {"\u0393", "K"}:
                    tg = t if a == "\u0393" else 1 - t
                    return f"\u039b ({tg:.2f} of the way from \u0393 to K)"
                return f"between {a} and {b} ({t:.2f})"
        return f"k-point {i + 1}"

    vb = [e[iv] for e in eig]
    cb = [e[ic] for e in eig]
    kv = max(range(len(vb)), key=vb.__getitem__)
    kcb = min(range(len(cb)), key=cb.__getitem__)
    direct = math.dist(kc[kv], kc[kcb]) < 1e-4
    out = {"vbm_eV": round(vb[kv], 4), "cbm_eV": round(cb[kcb], 4), "gap_eV": round(cb[kcb] - vb[kv], 4),
           "direct": direct, "vbm_at": where(kv), "cbm_at": where(kcb), "noncolin": noncolin, "valence_bands": nv}
    k_i = next((n_i for n_i, lab, _ in nodes if lab == "K"), None)
    g_i = next((n_i for n_i, lab, _ in nodes if lab == "\u0393"), None)
    if k_i is not None:
        out["gap_at_K_eV"] = round(cb[k_i] - vb[k_i], 4)
        if noncolin:
            out["vb_split_K_eV"] = round(eig[k_i][iv] - eig[k_i][iv - 1], 4)
            out["cb_split_K_eV"] = round(eig[k_i][ic + 1] - eig[k_i][ic], 4)
        if g_i is not None:
            out["ev_K_minus_G_eV"] = round(vb[k_i] - vb[g_i], 4)
        if noncolin:                            # the four highest valence states at K, from the highest
            out["vb_top4_K_eV"] = [round(eig[k_i][iv - j] - eig[k_i][iv], 4) for j in range(4)]
    if noncolin:
        # the pairs: in a crystal with inversion every band is doubly degenerate at every k (Kramers + inversion)
        sv = [abs(e[iv] - e[iv - 1]) for e in eig]
        sc = [abs(e[ic + 1] - e[ic]) for e in eig]
        jv, jc = max(range(len(sv)), key=sv.__getitem__), max(range(len(sc)), key=sc.__getitem__)
        out.update({"vb_pair_split_max_eV": round(sv[jv], 4), "vb_pair_split_max_at": where(jv),
                    "cb_pair_split_max_eV": round(sc[jc], 4), "cb_pair_split_max_at": where(jc),
                    "cbm_pair_split_eV": round(sc[kcb], 4)})
    return out


def run_files(job_id, names=("qe_bands.xml", "qe_scf.out")):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, StoredFile
    from prayoga_server.storage import get_storage
    st = get_storage()
    with session_factory()() as s:
        j = s.get(Job, job_id)
        files = (j.result or {}).get("qe_files") or {}
        recipe = (j.result or {}).get("relaxed_recipe") or (j.params or {}).get("recipe")
        data = {}
        for n in names:
            f = s.get(StoredFile, files.get(n) or "")
            if f is not None and f.status == "ready":
                data[n] = st.get_bytes(f.key)
    return recipe, data


def analyse(job_id):
    recipe, data = run_files(job_id)
    if "qe_bands.xml" not in data or "qe_scf.out" not in data:
        raise RuntimeError(f"job {job_id}: no band structure or SCF output")
    m = re.search(r"number of electrons\s*=\s*([\d.]+)", data["qe_scf.out"].decode(errors="replace"))
    if not m:
        raise RuntimeError(f"job {job_id}: the number of electrons is not in the SCF output")
    return band_edges(data["qe_bands.xml"], recipe, float(m.group(1)))


def judge(key, c, jobs):
    ch, out, ok, res = c["checks"], [], True, {"bands": {}}
    for role in c["runs"]:
        res["bands"][role] = analyse(jobs[f"t_{key}_{role}"]["id"])
    b = res["bands"]
    if c["kind"] == "layers":
        for role, (title, _, _) in c["runs"].items():
            x, want = b[role], ch[role]
            good = want["gap"][0] <= x["gap_eV"] <= want["gap"][1] and x["direct"] == want["direct"] \
                and x["vbm_at"] == want["vbm"]
            ok &= good
            out.append(f"{title}: gap {x['gap_eV']:.3f} eV, {'direct' if x['direct'] else 'indirect'}, valence top at "
                       f"{x['vbm_at']}, conduction bottom at {x['cbm_at']}; E_v(K) - E_v(G) {x.get('ev_K_minus_G_eV', 0):+.3f}"
                       f" eV; gap at K {x.get('gap_at_K_eV', 0):.3f} eV" + ("" if good else "  <- CHECK"))
        trend = b["mono"]["gap_eV"] > b["bi"]["gap_eV"] > b["bulk"]["gap_eV"]
        ok &= trend
        out.append("gap: monolayer > bilayer > bulk" + ("" if trend else "  <- CHECK"))
        return bool(ok), out, res
    if c["kind"] == "stacking":
        for role, (title, stack, spin, _) in c["runs"].items():
            x = b[role]
            line = (f"{title}: gap {x['gap_eV']:.3f} eV, {'direct' if x['direct'] else 'indirect'} ({x['vbm_at']} -> "
                    f"{x['cbm_at']}); gap at K {x.get('gap_at_K_eV', 0):.3f} eV")
            if spin == "soc":
                top = ", ".join(f"{v * 1000:+.0f}" for v in x.get("vb_top4_K_eV") or [])
                line += (f"; valence at K (meV from the top): {top}; largest pair splitting: valence "
                         f"{x['vb_pair_split_max_eV'] * 1000:.0f} meV ({x['vb_pair_split_max_at']}), conduction "
                         f"{x['cb_pair_split_max_eV'] * 1000:.0f} meV ({x['cb_pair_split_max_at']}), at the CBM "
                         f"{x['cbm_pair_split_eV'] * 1000:.0f} meV")
                if stack == "2h":
                    good = max(x["vb_pair_split_max_eV"], x["cb_pair_split_max_eV"]) <= ch["degenerate_2h"]
                    line += "; every band doubly degenerate" if good else "  <- CHECK (2H should stay degenerate)"
                else:
                    good = max(x["vb_pair_split_max_eV"], x["cb_pair_split_max_eV"]) >= ch["split_3r"]
                    line += "; the pairs split" if good else "  <- CHECK (3R should split)"
                ok &= good
            out.append(line)
        d = abs(b["bi3r"]["gap_eV"] - b["bi2h"]["gap_eV"])
        good = d <= ch["gap_close"]
        ok &= good
        res["gap_difference_eV"] = round(d, 4)
        out.append(f"gap 3R - 2H (no spin-orbit): {b['bi3r']['gap_eV'] - b['bi2h']['gap_eV']:+.3f} eV"
                   + ("" if good else "  <- CHECK"))
        return bool(ok), out, res
    for role, (formula, spin, _) in c["runs"].items():
        x = b[role]
        line = (f"{formula}{'' if spin == 'soc' else ' (no spin-orbit)'}: gap {x['gap_eV']:.3f} eV, "
                f"{'direct' if x['direct'] else 'indirect'} ({x['vbm_at']} -> {x['cbm_at']}); E_v(K) - E_v(G) "
                f"{x.get('ev_K_minus_G_eV', 0):+.3f} eV")
        if spin == "soc":
            ref, tol = ch[role]["split"]
            s = x.get("vb_split_K_eV")
            good = s is not None and abs(s - ref) <= tol
            ok &= good
            line += (f"; splitting at K: valence {s:.3f} eV (PBE {ref}, experiment {ch[role]['exp']}), conduction "
                     f"{abs(x.get('cb_split_K_eV') or 0) * 1000:.0f} meV" + ("" if good else "  <- CHECK"))
        out.append(line)
    drop = b["wse2_nosoc"]["gap_eV"] - b["wse2"]["gap_eV"]
    lo, hi = ch["nosoc_gap_drop"]
    good = lo <= drop <= hi
    ok &= good
    res["wse2_gap_drop_eV"] = round(drop, 4)
    out.append(f"WSe2: spin-orbit coupling lowers the gap by {drop:.3f} eV" + ("" if good else "  <- CHECK"))
    return bool(ok), out, res


def wait_all(api, ids, poll, pending=(), pid=None):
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
    ap = argparse.ArgumentParser(description="2D illustrative projects: MoS2 layers, TMD monolayers with spin-orbit")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="cases, comma separated: " + ",".join(CASES))
    ap.add_argument("--project", default="2D examples")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rerun", nargs="?", const="all", default="")
    ap.add_argument("--poll", type=float, default=20.0)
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
            runs, notes = plan(api, key, c, status)
            row["notes"] = notes
            for n in notes:
                log(f"    {n}")
            for seed, kind, rec in runs:
                chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
                if not chk.get("ok"):
                    raise RuntimeError(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
                for i in chk.get("issues", []):
                    if i["level"] == "warning":
                        log(f"    {seed} warning: {i['where']}: {i['message'][:160]}")
                est = Q.rough_seconds(chk.get("estimate") or {}, status.get("nprocs") or 1) or 0.0
                total += est
                row["runs"].append({"seed": seed, "kind": kind, "atoms": len(rec["structure"]["atoms"]),
                                    "estimate_s": round(est, 1)})
                log(f"  {seed}: {len(rec['structure']['atoms'])} atoms, spin {rec.get('spin', 'none')}, estimated "
                    f"{est / 60:.1f} min")
                todo.append((row, seed, rec))
        except Exception as exc:  # noqa: BLE001
            row["status"], row["error"] = "error", str(exc)
            log(f"  error: {exc}")
    if not args.dry_run:
        ids, pending = {}, []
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
                row["ok"], row["summary"], res = judge(key, CASES[key], mine)
                row["status"] = "succeeded"
                res.update({"case": key, "experiment": CASES[key]["experiment"], "runs": row["runs"],
                            "summary": row["summary"], "notes": row.get("notes")})
                if not args.no_save:
                    save(pid, args.user, f"twod_{key}.json", json.dumps(res, indent=1).encode(), "application/json")
                log(f"  {key}: {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
            except Exception as exc:  # noqa: BLE001
                row["status"], row["error"] = "error", str(exc)
                log(f"  {key}: error: {exc}")
    else:
        for row in rows:
            row.setdefault("status", "checked")
    s = get_settings()
    meta = {"site": s.public_url or "this site", "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "user": args.user, "project": args.project, "nprocs": status.get("nprocs"), "estimated_h": round(total / 3600, 2)}
    lines = [f"# 2D examples: {meta['site']}", "", f"{meta['when']}, user {meta['user']}, {meta['nprocs']} MPI process(es), "
             f"project \"{meta['project']}\"; estimated {meta['estimated_h']} h in all", "",
             "| Case | Check | Runs (real / estimated, min) | Status |", "| --- | --- | --- | --- |"]
    for r in rows:
        runs = "; ".join(f"{x['seed']} {(x.get('seconds') or 0) / 60:.1f} / {x['estimate_s'] / 60:.1f}" for x in r["runs"])
        lines.append(f"| {r['name']} | {'OK' if r.get('ok') else 'CHECK' if r.get('status') == 'succeeded' else '-'} | {runs} | "
                     f"{r.get('status')}{(': ' + r['error'][:300]) if r.get('error') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['name']}** (experiment: {r['experiment']})", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"twod_report_{stamp}.md", text.encode(), "text/markdown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
