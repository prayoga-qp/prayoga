# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Spin-texture illustrative projects (ST-3): bands.x <sigma_x,y,z> along the path for crystals where experiment has
seen the spin structure. The runs go through the server the way a user's runs go, into the user's DFT project
"Spin texture examples" (made if missing); a run that already succeeded there is not run again (--rerun [seeds]).
Runs are submitted as the plan's limit on jobs at once allows; short runs go to the small QE worker when it is on
(QE_SMALL_MINUTES), so they can run next to a long calculation on the main one.

Runs (all with spin-orbit coupling, PseudoDojo fully relativistic files, spin_texture on):
- wse2_mono: WSe2 monolayer, path G-K-M-K'-G. Spin-valley locking: the top valence state at K has sigma_z close to
  +-1 and the one at K' the opposite sign (time reversal), the valence pair split by about 0.46 eV (PBE; A - B exciton
  splitting 0.43 eV). The mirror plane keeps the spin along z: in-plane sigma near zero.
- mos2_bi2h: MoS2 bilayer, 2H stacking (inversion): inversion x time reversal makes every band a degenerate pair -
  the texture is grey everywhere (spin not defined state by state), the P.T banner.
- mos2_bi3r: MoS2 bilayer, 3R stacking (no inversion): the pairs split, the K valley spin polarised (spin-resolved
  ARPES on 3R MoS2: Suzuki et al., Nat. Nanotech. 9, 611 (2014)).
- wse2_bi2h: WSe2 bilayer, 2H: again all degenerate pairs; ARPES sees a layer-locked "hidden" spin polarisation
  (Riley et al., Nat. Phys. 10, 835 (2014)) - the case for the hidden-spin analysis to come (ST-5b).
- bitei: bulk BiTeI (P3m1, experimental structure, Shevelkov et al. 1995), path H-A-L through A: the giant bulk Rashba
  splitting of the conduction band around A, alpha_R = 2 E_R / k_R about 3.8 eV A (ARPES: Ishizaka et al., Nat. Mater.
  10, 521 (2011)), with the in-plane spin winding around A.
- mosse_janus: Janus MoSSe monolayer (S below, Se above: no mirror plane; a, heights between MoS2 and MoSe2), path
  G-K-M-K'-G: the built-in field tilts the spin out of z - in-plane sigma appears (Rashba), unlike WSe2.

Runs inside the API container:

    docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/run_spin_examples.py api:/tmp/run_spin_examples.py
    docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/run_spin_examples.py --user you@example.org --dry-run

Options: --only wse2_mono,bitei,... (runs), --dry-run (build and check: sizes, estimated times, which QE worker),
--rerun [seeds], --project NAME, --poll. The report goes to standard output and is saved in the project as
spin_report_<time>.md, the results as spin_examples.json (export_spin_examples.py picks them up).
"""
import argparse
import datetime
import json
import math
import re
import sys
import time
import os

# Run as documented (docker compose cp into /tmp, then exec): the API image keeps the server package in its working
# directory (/app), which is not on the path of a script started from /tmp.
for _d in (os.getcwd(), "/app"):
    if os.path.isdir(os.path.join(_d, "prayoga_server")) and _d not in sys.path:
        sys.path.insert(0, _d)

T1, T2 = "0.3333333333 0.6666666667", "0.6666666667 0.3333333333"
GAMMA = "\u0393"

# experimental bulk structures: a, c (A), chalcogen height above the metal plane (A)
TMD = {"MoS2": ("Mo", "S", 3.160, 12.294, 1.586), "MoSe2": ("Mo", "Se", 3.288, 12.927, 1.667),
       "WSe2": ("W", "Se", 3.282, 12.960, 1.672)}
# the hexagonal 2D path with both valleys (crystal_b; K and K' are not equivalent without inversion x time reversal)
HEX_PATH = [[0, 0, 0, 40, "G"], [1 / 3, 1 / 3, 0, 24, "K"], [0.5, 0, 0, 24, "M"], [2 / 3, -1 / 3, 0, 40, "K'"],
            [0, 0, 0, 1, "G"]]
# BiTeI: in the k_z = pi/c plane through A, from H over A to L (fine near A: the Rashba minimum is ~0.05 1/A away)
BITEI_PATH = [[1 / 3, 1 / 3, 0.5, 60, "H"], [0, 0, 0.5, 60, "A"], [0.5, 0, 0.5, 1, "L"]]


def lattice2d(a, c):
    return f"{a} 0.0 0.0\n{-a / 2} {a * math.sqrt(3) / 2} 0.0\n0.0 0.0 {c}\n"


def monolayer(name, M, X, a, h, c=20.0):
    return (f"{name}\n1.0\n{lattice2d(a, c)}{M} {X}\n1 2\nDirect\n"
            f"{T2} 0.5\n{T1} {0.5 + h / c:.10f}\n{T1} {0.5 - h / c:.10f}\n")


def janus(name, a, h_low, h_high, c=20.0):
    """MoSSe: S h_low below the Mo plane, Se h_high above it (no mirror plane)."""
    return (f"{name}\n1.0\n{lattice2d(a, c)}Mo S Se\n1 1 1\nDirect\n"
            f"{T2} 0.5\n{T1} {0.5 - h_low / c:.10f}\n{T1} {0.5 + h_high / c:.10f}\n")


def bilayer2h(name, M, X, a, h, d, c=28.0):
    z1, z2 = (c - d) / 2, (c + d) / 2
    f = lambda z: f"{z / c:.10f}"  # noqa: E731
    return (f"{name}\n1.0\n{lattice2d(a, c)}{M} {X}\n2 4\nDirect\n{T2} {f(z1)}\n{T1} {f(z2)}\n"
            f"{T1} {f(z1 - h)}\n{T1} {f(z1 + h)}\n{T2} {f(z2 - h)}\n{T2} {f(z2 + h)}\n")


def bilayer3r(name, M, X, a, h, d, c=28.0):
    z1, z2 = (c - d) / 2, (c + d) / 2
    f = lambda z: f"{z / c:.10f}"  # noqa: E731
    return (f"{name}\n1.0\n{lattice2d(a, c)}{M} {X}\n2 4\nDirect\n{T2} {f(z1)}\n{T1} {f(z2)}\n"
            f"{T1} {f(z1 - h)}\n{T1} {f(z1 + h)}\n0.0 0.0 {f(z2 - h)}\n0.0 0.0 {f(z2 + h)}\n")


def bitei():
    """BiTeI, P3m1 (156), a 4.339, c 6.854 A: Bi (0, 0, 0), Te (1/3, 2/3, 0.2510), I (2/3, 1/3, 0.6928) - the short
    bond to Te (Bi-Te 3.04 A) and the long one to I (Bi-I 3.27 A), as measured. (The first version had Te and I
    swapped: Bi-Te 3.27 / Bi-I 3.04 A, a gap of 0.03 eV and no Rashba minimum.)"""
    return (f"BiTeI\n1.0\n{lattice2d(4.339, 6.854)}Bi Te I\n1 1 1\nDirect\n0.0 0.0 0.0\n"
            f"0.3333333333 0.6666666667 0.2510\n0.6666666667 0.3333333333 0.6928\n")


# spin maps (ST-4): the map's grid, and the run whose kept SCF it starts from (from_run: no SCF again)
MAPS = {"bitei_map": {"centre": [0, 0, 0.5], "extent": 0.4, "n": 41}}
MAP_FROM = {"bitei_map": "bitei"}


def structures():
    M, X, a, c, h = TMD["WSe2"]
    m2, x2, a2, c2, h2 = TMD["MoS2"]
    a_j = (TMD["MoS2"][2] + TMD["MoSe2"][2]) / 2
    return {
        # seed: (title, POSCAR text, cell, path, space group expected, kind)
        "wse2_mono": ("WSe2 monolayer: spin-valley locking", monolayer("WSe2", M, X, a, h), "as_given", HEX_PATH,
                      187, "valley"),
        "mos2_bi2h": ("MoS2 bilayer, 2H stacking: degenerate pairs (P.T)", bilayer2h("MoS2 2H", m2, x2, a2, h2, c2 / 2),
                      "as_given", HEX_PATH, 164, "pt"),
        "mos2_bi3r": ("MoS2 bilayer, 3R stacking: spin-polarised K valley",
                      bilayer3r("MoS2 3R", m2, x2, a2, h2, 18.37 / 3), "as_given", HEX_PATH, 156, "valley3r"),
        "wse2_bi2h": ("WSe2 bilayer, 2H stacking: hidden spin (pairs)", bilayer2h("WSe2 2H", M, X, a, h, c / 2),
                      "as_given", HEX_PATH, 164, "pt"),
        "bitei": ("BiTeI: giant bulk Rashba splitting", bitei(), "as_given", BITEI_PATH, 156, "rashba"),
        "bitei_map": ("BiTeI: spin map around A", bitei(), "as_given", None, 156, "rashba_map"),
        "mosse_janus": ("Janus MoSSe monolayer: Rashba from the built-in field",
                        janus("MoSSe", a_j, TMD["MoS2"][4], TMD["MoSe2"][4]), "as_given", HEX_PATH, 156, "janus"),
    }


CHECKS = {"valley_sz": 0.9, "wse2_split": [0.46, 0.04], "valley3r_sz": 0.8, "mirror_inplane_max": 0.02,
          "janus_inplane_min": 0.05, "rashba_alpha": [2.5, 5.5],
          # strong spin-orbit coupling mixes the spins: |<sigma>| of a BiTeI Rashba state is well below 1 (PBE about 0.4)
          "rashba_inplane": 0.3}
EXPERIMENT = {
    "wse2_mono": "spin-valley locking; valence splitting at K about 0.43 eV (A - B excitons)",
    "mos2_bi2h": "inversion-symmetric: spin-degenerate bands",
    "mos2_bi3r": "spin-polarised, spin-split valence bands at K (spin-resolved ARPES, Suzuki et al. 2014)",
    "wse2_bi2h": "degenerate bands with a layer-locked hidden spin polarisation (spin-resolved ARPES, Riley et al. 2014)",
    "bitei": "alpha_R about 3.8 eV A, E_R about 0.10 eV, k_R about 0.052 1/A (ARPES, Ishizaka et al. 2011)",
    "mosse_janus": "Rashba splitting from the out-of-plane field (predicted: Yao et al. 2017; Lu et al. 2017)",
    "bitei_map": "two concentric constant-energy circles around A with opposite in-plane spin winding (spin-resolved "
                 "ARPES: Ishizaka et al. 2011; Landolt et al. 2012)",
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


def plan(api, status, wanted):
    """[(seed, title, kind, recipe)] and notes."""
    lib = dojo_sr(status)
    if lib is None:
        raise RuntimeError("no PseudoDojo library on this server (tools/qe_pseudo/install_libraries.py)")
    out, notes = [], [f"library {lib} (its fully relativistic companion for spin-orbit coupling)"]
    for seed, (title, text, cell, path, sg, kind) in structures().items():
        if wanted and seed not in wanted:
            continue
        r = api.call("POST", "/dft/structure/read", {"text": text, "filename": "POSCAR", "cell": cell, "spin": "soc",
                                                      "source": "spin-texture examples (experimental structure)",
                                                      "protocol": "balanced", "library": lib})
        rec, info = r["recipe"], r["info"]
        rec["name"] = title
        rec["spin_texture"] = True
        if path is None:                                 # a spin map: its grid is the bands run's k-points
            rec["spin_texture"] = {"map": dict(MAPS[seed])}
        else:
            rec["bands"]["path"] = {"units": "crystal_b", "points": [list(p) for p in path]}
        got = (info.get("spacegroup") or {}).get("number")
        files = ", ".join(f"{k}: {v.get('pseudo')}" for k, v in rec["species"].items())
        notes.append(f"{seed}: {info.get('formula')} {(info.get('spacegroup') or {}).get('symbol')} ({got}), "
                     f"{info['atoms']['used']} atoms, {files}; cutoffs {rec['cutoffs'].get('ecutwfc')} / "
                     f"{rec['cutoffs'].get('ecutrho')} Ry; k-mesh {rec['scf'].get('kmesh')}"
                     + ("" if got == sg else f"  <- space group {sg} expected"))
        out.append((seed, title, kind, rec))
    return out, notes


# ------------------------------------------------------------------------------------------------ analysis
def _label(s):
    return GAMMA if str(s).upper() in ("G", "GAMMA", "\\GAMMA", GAMMA) else str(s)


def run_files(job_id, names=("qe_spin_texture.json", "qe_scf.out")):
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


def texture(job_id):
    """The run's spin texture and its number of valence bands (spinor runs: one electron per band)."""
    data = run_files(job_id)
    if "qe_spin_texture.json" not in data:
        raise RuntimeError(f"job {job_id}: no spin texture (qe_spin_texture.json)")
    m = re.search(r"number of electrons\s*=\s*([\d.]+)", data.get("qe_scf.out", b"").decode(errors="replace"))
    if not m:
        raise RuntimeError(f"job {job_id}: the number of electrons is not in the SCF output")
    t = json.loads(data["qe_spin_texture.json"])
    if int(t.get("version") or 1) == 1:                 # version 1 held bands.x's s = sigma / 2
        for c in ("sx", "sy", "sz"):
            t[c] = [[2 * v for v in row] for row in t[c]]
    return t, int(round(float(m.group(1))))


def node(t, label):
    """The k-point indices of a path node (by its tick label)."""
    xs = [x for x, lab in t["ticks"] if _label(lab) == _label(label)]
    return [min(range(len(t["x"])), key=lambda i: abs(t["x"][i] - x)) for x in xs]


def col(t, band):
    return t["band_index"].index(band)


def paired(t):
    return {(i, n) for i, row in enumerate(t["pairs"]["by_k"]) for p in row for n in p}


def inplane(t, i, j):
    return math.hypot(t["sx"][i][j], t["sy"][i][j])


def analyse(seed, kind, t, nv):
    """(ok, lines, numbers) for one run; nv = the highest valence band (pw.x number)."""
    jv, jc = col(t, nv), col(t, nv + 1)
    E, sz = t["energies_eV"], t["sz"]
    pr, nk, nb = t["pairs"], len(t["x"]), len(t["band_index"])
    res = {"rule": pr["rule"], "marked_fraction": round(pr["marked_states"] / (nk * nb), 3),
           "pt": (pr.get("symmetry") or {}).get("pt")}
    head = (f"pair rule {pr['rule']}, {100 * res['marked_fraction']:.0f} % of the states in degenerate pairs "
            f"(largest splitting inside a pair {pr.get('max_split_meV')} meV)")
    near = [j for j in (jv - 1, jv, jc, jc + 1) if 0 <= j < nb]
    grey = paired(t)
    ip_max = max((inplane(t, i, j) for i in range(nk) for j in near if (i, t["band_index"][j]) not in grey),
                 default=0.0)
    res["inplane_max_edges"] = round(ip_max, 3)
    if kind in ("valley", "valley3r"):
        (k,), (kp,) = node(t, "K")[:1], node(t, "K'")[:1]
        res.update({"sz_vbm_K": sz[k][jv], "sz_vbm_Kp": sz[kp][jv], "sz_vb2_K": sz[k][jv - 1],
                    "vb_split_K_eV": round(E[k][jv] - E[k][jv - 1], 4), "cb_split_K_meV": round(1000 * (E[k][jc + 1] - E[k][jc]), 1)})
        lim = CHECKS["valley_sz" if kind == "valley" else "valley3r_sz"]
        ok = abs(sz[k][jv]) >= lim and abs(sz[kp][jv]) >= lim and sz[k][jv] * sz[kp][jv] < 0 and pr["rule"] != "PT"
        line = (f"top valence state: sigma_z {sz[k][jv]:+.3f} at K, {sz[kp][jv]:+.3f} at K' (opposite: time reversal); "
                f"the next one at K {sz[k][jv - 1]:+.3f}; valence splitting at K {res['vb_split_K_eV']:.3f} eV, "
                f"conduction {res['cb_split_K_meV']:.0f} meV; in-plane sigma at the edges up to {ip_max:.3f}")
        if kind == "valley":
            ref, tol = CHECKS["wse2_split"]
            ok &= abs(res["vb_split_K_eV"] - ref) <= tol and ip_max <= CHECKS["mirror_inplane_max"]
        return bool(ok), [head, line + ("" if ok else "  <- CHECK")], res
    if kind == "rashba_map":                             # the winding of the in-plane spin around A, band by band
        g = t["grid"]
        nn, xs, ys = g["n"], g["kx_inv_A"], g["ky_inv_A"]
        c = (nn * nn - 1) // 2
        wind = {}
        for j in (jc, jc + 1):
            hs = []
            for q in range(nn * nn):
                kx, ky = xs[q % nn], ys[q // nn]
                k, ip = math.hypot(kx, ky), inplane(t, q, j)
                if 0.03 <= k <= 0.18 and ip >= 0.05:
                    hs.append((kx * t["sy"][q][j] - ky * t["sx"][q][j]) / (k * ip))
            wind[t["band_index"][j]] = round(sum(hs) / len(hs), 3) if hs else None
        hv = list(wind.values())
        ok = None not in hv and abs(hv[0]) >= 0.7 and abs(hv[1]) >= 0.7 and hv[0] * hv[1] < 0
        res.update({"winding": wind, "crossing_at_A_eV": round(E[c][jc] - (t.get("fermi_eV") or 0), 4),
                    "grid": {k: g[k] for k in ("n", "extent_inv_A", "centre_frac")}})
        bands = list(wind)
        return bool(ok), [head, f"{nn} x {nn} k-points, {g['extent_inv_A']} 1/A on a side around A; the conduction bands "
                          f"cross at A at E - E_F = {res['crossing_at_A_eV']:+.3f} eV; winding of the in-plane spin "
                          f"(k x sigma)_z / |k||sigma| for 0.03 - 0.18 1/A: band {bands[0]} {hv[0]}, band {bands[1]} {hv[1]} "
                          f"(opposite: the two Rashba branches)" + ("" if ok else "  <- CHECK")], res
    if kind == "pt":
        ok = pr["rule"] == "PT" and res["marked_fraction"] > 0.99
        return bool(ok), [head + ("; every state grey: spin not defined state by state - the hidden spin needs the pair's "
                                  "cross terms (ST-5b)" if ok else "  <- CHECK (2H should be P.T)")], res
    if kind == "janus":
        ok = ip_max >= CHECKS["janus_inplane_min"] and pr["rule"] != "PT"
        k = node(t, "K")[0]
        res["vb_split_K_eV"] = round(E[k][jv] - E[k][jv - 1], 4)
        i, j = max(((i, j) for i in range(nk) for j in near if (i, t["band_index"][j]) not in grey),
                   key=lambda q: inplane(t, *q), default=(0, jv))
        res["inplane_max_at"] = {"k_frac": t["k_frac"][i], "band": t["band_index"][j]}
        return bool(ok), [head, f"in-plane sigma at the band edges up to {ip_max:.3f} (band {t['band_index'][j]} at k = "
                          f"{tuple(round(v, 3) for v in t['k_frac'][i])}; no mirror plane - WSe2 keeps it near zero); "
                          f"valence splitting at K {res['vb_split_K_eV']:.3f} eV" + ("" if ok else "  <- CHECK")], res
    # rashba: the conduction band around A, each side of A on its own
    (a,) = node(t, "A")[:1]
    kc = t["k_cart_inv_A"]
    sides, lines, ok = {}, [head], True
    for name, rng in (("A-H", range(0, a)), ("A-L", range(a + 1, nk))):
        i = min(rng, key=lambda q: E[q][jc])
        kr = math.dist(kc[i], kc[a])
        er = E[a][jc] - E[i][jc]
        alpha = 2 * er / kr if kr > 0 and er > 0.002 else None     # no minimum away from A: no Rashba offset
        sides[name] = {"k_R_inv_A": round(kr, 4), "E_R_eV": round(er, 4), "alpha_eVA": round(alpha, 2) if alpha else None,
                       "inplane": round(inplane(t, i, jc), 3), "sz": round(sz[i][jc], 3)}
        lines.append((f"conduction minimum towards {name[2:]}: k_R {kr:.4f} 1/A, E_R {1000 * er:.0f} meV, alpha_R "
                      f"{alpha:.2f} eV A" if alpha else f"towards {name[2:]}: the conduction band rises from A (no "
                      f"Rashba minimum)") + f"; spin there: in-plane {sides[name]['inplane']:.2f}, sigma_z "
                     f"{sides[name]['sz']:+.2f}")
    res["rashba"] = sides
    lo, hi = CHECKS["rashba_alpha"]
    good = [s for s in sides.values() if s["alpha_eVA"] and lo <= s["alpha_eVA"] <= hi and s["inplane"] >= CHECKS["rashba_inplane"]]
    ok = bool(good)
    lines[-1] += "" if ok else "  <- CHECK"
    return ok, lines, res


def wait_all(api, ids, poll, pending=(), pid=None):
    last = {}
    pending = list(pending)
    while True:
        while pending:
            seed, rec, src_job = pending[0]
            try:
                params = {"recipe": rec, "seed": seed, **({"from_run": src_job} if src_job else {})}
                j = api.call("POST", "/jobs", {"kind": "dft.qe", "project_id": pid, "params": params})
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


def main(argv=None, app=None):
    ap = argparse.ArgumentParser(description="Spin-texture illustrative projects (ST-3)")
    ap.add_argument("--user", required=True)
    ap.add_argument("--only", default="", help="runs, comma separated: " + ",".join(structures()))
    ap.add_argument("--project", default="Spin texture examples")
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
    unknown = set(wanted) - set(structures())
    if unknown:
        raise SystemExit(f"unknown run(s): {', '.join(sorted(unknown))}")
    pid = project_id(api, args.project)
    done = {}
    for r in api.call("GET", f"/dft/projects/{pid}/runs"):
        if r["status"] == "succeeded" and r["seed"] not in done:
            done[r["seed"]] = r["job_id"]
    runs, notes = plan(api, status, wanted)
    for n in notes:
        log(f"    {n}")
    rows, todo, total = [], [], 0.0
    for seed, title, kind, rec in runs:
        chk = api.call("POST", "/dft/check", {"recipe": rec, "project_id": pid})
        if not chk.get("ok"):
            raise SystemExit(f"{seed}: " + "; ".join(i["message"] for i in chk["issues"] if i["level"] == "error"))
        for i in chk.get("issues", []):
            if i["level"] == "warning":
                log(f"    {seed} warning: {i['where']}: {i['message'][:160]}")
        src = MAP_FROM.get(seed)
        lane = KQ.route_qe({"recipe": rec, **({"scf_from": {"job_id": "-"}} if src else {})}) or KQ.QE_QUEUE
        n = s.qe_small_nprocs if lane == KQ.QE_SMALL_QUEUE else (status.get("nprocs") or 1)
        e = chk.get("estimate") or {}
        work = (e.get("work") or 0) - ((e.get("work_scf") or 0) if src else 0)   # a run from a kept SCF has no SCF
        est = Q.rough_seconds({"work": work}, n) or 0.0
        total += est
        e = chk.get("estimate") or {}
        rows.append({"seed": seed, "title": title, "kind": kind, "atoms": len(rec["structure"]["atoms"]), "queue": lane,
                     "estimate_s": round(est, 1)})
        log(f"  {seed}: {len(rec['structure']['atoms'])} atoms, {e.get('kpoints_scf_irr')} SCF / {e.get('kpoints_bands')} "
            f"path k-points, {e.get('bands')} bands; estimated {est / 60:.0f} min on {n} processes (queue {lane})")
        if src and src not in done and not args.dry_run:
            log(f"  {seed}: starts from {src}'s SCF - run the script again once {src} has finished")
            rows[-1]["status"] = f"waiting for {src}"
            continue
        todo.append((seed, rec, done.get(src) if src else None))
    if lane_main := [r["seed"] for r in rows if r["queue"] == KQ.QE_QUEUE]:
        log(f"    note: {', '.join(lane_main)} go to the main QE worker (behind a long run there); raise QE_SMALL_MINUTES "
            f"(now {s.qe_small_minutes:g}) to send them to the small one")
    results = {}
    if not args.dry_run:
        ids, pending = {}, []
        for seed, rec, src_job in todo:
            again = args.rerun == "all" or seed in args.rerun.split(",")
            if seed in done and not again:
                ids[seed] = done[seed]
            else:
                pending.append((seed, rec, src_job))
        jobs = wait_all(api, ids, args.poll, pending, pid)
        textures = {}
        for row in rows:
            j = jobs.get(row["seed"])
            if j is None:                                # a map waiting for the run it starts from
                continue
            row.update(job_id=j["id"], status=j["status"], seconds=((j.get("result") or {}).get("qe") or {}).get("seconds"))
            if j["status"] != "succeeded":
                row["error"] = (j.get("error") or "")[:300]
                continue
            try:
                t, nv = texture(j["id"])
                textures[row["seed"]] = (t, nv)
                row["ok"], row["summary"], row["numbers"] = analyse(row["seed"], row["kind"], t, nv)
                log(f"  {row['seed']}: {'OK' if row['ok'] else 'CHECK'}:\n    " + "\n    ".join(row["summary"]))
            except Exception as exc:  # noqa: BLE001
                row["status"], row["error"] = "error", str(exc)
                log(f"  {row['seed']}: error: {exc}")
        results = {"runs": rows, "experiment": EXPERIMENT, "checks": CHECKS, "notes": notes}
        if not args.no_save:
            save(pid, args.user, "spin_examples.json", json.dumps(results, indent=1).encode(), "application/json")
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# Spin-texture examples: {s.public_url or 'this site'}", "",
             f"{when}, user {args.user}, project \"{args.project}\"; estimated {total / 3600:.2f} h in all", "",
             "| Run | Check | Queue | Real / estimated (min) | Status |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        chk = "OK" if r.get("ok") else "CHECK" if r.get("summary") else "-"
        lines.append(f"| {r['title']} | {chk} | {r['queue']} | {(r.get('seconds') or 0) / 60:.1f} / {r['estimate_s'] / 60:.1f} | "
                     f"{r.get('status', 'checked')}{(': ' + r['error']) if r.get('error') else ''} |")
    for r in rows:
        if r.get("summary"):
            lines += ["", f"**{r['title']}** (experiment: {EXPERIMENT[r['seed']]})", ""] + [f"    {x}" for x in r["summary"]]
    text = "\n".join(lines) + "\n"
    print(text)
    if not args.no_save and not args.dry_run:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        save(pid, args.user, f"spin_report_{stamp}.md", text.encode(), "text/markdown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
