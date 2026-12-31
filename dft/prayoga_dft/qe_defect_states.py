# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The states of a defect supercell (the DFT module's Defect levels, D-2; docs/QE_RECIPES.md, "Defect levels"), read
from a run's files - pw.x's bands (qe_bands.xml), projwfc.x's projections onto the atoms' orbitals along the same path
(qe_projwfc_up [, qe_projwfc_down]) and the SCF output (Fermi energy, the moments per site):

    st = defect_states(folder, recipe)       # every band: energies, occupation, how much of it sits on the defect;
                                             # the localised ones near the gap (levels); the moments on the defect
    lv = align_levels(st, host_st)           # the levels against the host's band edges (the perfect supercell)

The defect's region is its own atoms and its first neighbour shell (the recipe's defect field, from the defect
builder; worked out from the structure for older recipes). A band's localisation is the share of its projected
weight on that region, averaged over the path; a delocalised (bulk-like) band has about the region's share of the
atoms. A vacancy's bands are judged by their enrichment on its neighbour shell (see defect_states). The host and the defect runs are aligned on the occupied states of the atoms far from the defect (their
centroid per element, matched to the host's: like a potential alignment far from the defect; D-2 pilot, hBN C_B:
the defect cell's own band edges then agree with the host's within 0.1 eV, against 0.3 eV for the bottom of the
valence bands, which a substituted atom's own deep state perturbs); an electrostatic alignment comes with the
formation energies.

numpy only (no Qt, no SKFitter).
"""
from __future__ import annotations

import math
import os
import re
import xml.etree.ElementTree as ET
from itertools import islice
from typing import Mapping, Optional

import numpy as np

import prayoga_dft.qe as Q

FORMAT = "prayoga-qe-defect-states"
VERSION = 5                    # 2: the far atoms' occupied states (the alignment), pw.x's smearing functions;
                               # 3: the moments per atom (Lowdin, from projwfc.x on the SCF; else from the band path)
                               # 4: the far atoms one by one (the potential alignment of charged defects, D-3)
                               # 5: vacancies: localisation by enrichment on the neighbour shell ("enrich" per band)
MOMENTS_OUT = "moments_projwfc.out"   # projwfc.x on the SCF's k-mesh (prayoga_dft.qe_run, spin-polarised defects)
HARTREE_EV = 27.211386245988
RY_EV = HARTREE_EV / 2
LOC_MIN = 0.25                 # a band is localised when this share of it (at least) is on the defect's region ...
LOC_FACTOR = 3.0               # ... and at least this many times the region's share of the atoms
ENRICH_MIN = 1.4               # vacancies: a band is localised when (at least LOC_MIN on the shell and) its weight on
                               # the shell's element(s) sits on the shell this many times the shell's share of them
DENSE_SHELL = 0.5              # vacancies whose shells hold this share of their element's atoms: localisation is weak
WINDOW_EV = 1.0                # levels are looked for from this far below the valence top to as far above the bottom
                               # of the conduction band (of the cell's own bulk-like bands)
MAX_LEVELS = 24                # per spin channel
EDGE_TOL_EV = 0.25             # the defect cell's own band edges this far from the host's (after the alignment): said
L_NAMES = "spdf"
_NUM = r"[-+]?\d+\.?\d*(?:[eEdD][-+]?\d+)?"


class StatesError(ValueError):
    """The files cannot be read as a defect's states (the message says why)."""


# ================================================================================================ reading files
def read_projwfc(path: str, nat: Optional[int] = None) -> dict:
    """projwfc.x's projections (filproj.projwfc_up / _down): {"nks", "nbnd", "nstates", "states": [{atom (1-based),
    species, label, l}], "atom": array (nat, nks, nbnd) - the weight of each band on each atom (its orbitals summed),
    "atom_l": array (nat, 4, nks, nbnd) by angular momentum}. Read in one pass, block by block."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = None
        for line in fh:                                    # the header ends with "nstates nks nbnd" and "F F"
            t = line.split()
            if head is not None and len(t) == 2 and all(x.upper().strip(".") in ("T", "F", "TRUE", "FALSE")
                                                        for x in t):
                break
            head = tuple(int(x) for x in t) if len(t) == 3 and all(x.isdigit() for x in t) else None
        else:
            raise StatesError(f"{os.path.basename(path)} is not a projwfc.x projections file")
        nstates, nks, nbnd = head
        states = []
        rows = nks * nbnd
        atom_of = []
        blocks = []
        for _ in range(nstates):
            line = fh.readline()
            t = line.split()
            if len(t) < 4:
                raise StatesError(f"{os.path.basename(path)}: state {len(states) + 1} has no header")
            label = t[3]
            lq = label[-1].lower() if label[-1].lower() in L_NAMES else None
            if lq is None and len(t) >= 6:                 # "n l m" after the label
                try:
                    lq = L_NAMES[int(t[5])]
                except (ValueError, IndexError):
                    lq = "s"
            states.append({"atom": int(t[1]), "species": t[2], "label": label, "l": lq or "s"})
            text = "".join(islice(fh, rows))
            w = np.array(text.split(), dtype=float)
            if w.size != 3 * rows:
                raise StatesError(f"{os.path.basename(path)}: state {len(states)} is cut short")
            blocks.append(w[2::3].reshape(nks, nbnd).astype(np.float32))
            atom_of.append(int(t[1]))
    n = max(nat or 0, max(atom_of) if atom_of else 0)
    atom = np.zeros((n, nks, nbnd), np.float32)
    atom_l = np.zeros((n, 4, nks, nbnd), np.float32)
    for st, w in zip(states, blocks):
        atom[st["atom"] - 1] += w
        atom_l[st["atom"] - 1, L_NAMES.index(st["l"])] += w
    return {"nks": nks, "nbnd": nbnd, "nstates": nstates, "states": states, "atom": atom, "atom_l": atom_l,
            "natoms": max(atom_of) if atom_of else 0}


def _bands_xml(path: str) -> dict:
    """Eigenvalues (eV; per spin channel: array nk x nbnd), electrons and spins of pw.x's XML file."""
    root = ET.parse(path).getroot()
    bs = root.find("output/band_structure")
    if bs is None:
        raise StatesError(f"{os.path.basename(path)} has no band structure")
    lsda = (bs.findtext("lsda") or "false").strip().lower() == "true"
    ks = bs.findall("ks_energies")
    eig = np.array([[float(x) for x in k.find("eigenvalues").text.split()] for k in ks]) * HARTREE_EV
    out = {"lsda": lsda, "nelec": float(bs.findtext("nelec") or 0), "nk": len(ks),
           "noncolin": (bs.findtext("noncolin") or "false").strip().lower() == "true"}
    if lsda:
        nup = int(bs.findtext("nbnd_up") or eig.shape[1] // 2)
        out["channels"] = {"up": eig[:, :nup], "down": eig[:, nup:]}
    else:
        out["channels"] = {"all": eig}
    for tag in ("fermi_energy", "highestOccupiedLevel", "lowestUnoccupiedLevel"):
        v = bs.findtext(tag)
        if v:
            out[tag] = float(v) * HARTREE_EV
    two = bs.findtext("two_fermi_energies")
    if two:
        out["two_fermi_energies"] = [float(x) * HARTREE_EV for x in two.split()]
    return out


def scf_fermi(text: str) -> dict:
    """The Fermi energies of pw.x's SCF output (eV): {"fermi"} or {"up", "down"} (a fixed total moment), or the
    highest occupied (and lowest empty) level for fixed occupations."""
    out = {}
    m = list(re.finditer(rf"the spin up/dw Fermi energies are\s+({_NUM})\s+({_NUM})", text, re.I))
    if m:
        out["up"], out["down"] = float(m[-1].group(1)), float(m[-1].group(2))
    m = list(re.finditer(rf"the Fermi energy is\s+({_NUM})\s*ev", text, re.I))
    if m:
        out["fermi"] = float(m[-1].group(1))
    m = list(re.finditer(rf"highest occupied, lowest unoccupied level \(ev\):\s+({_NUM})\s+({_NUM})", text, re.I))
    if m:
        out["homo"], out["lumo"] = float(m[-1].group(1)), float(m[-1].group(2))
    m = list(re.finditer(rf"highest occupied level \(ev\):\s+({_NUM})", text, re.I))
    if m and "homo" not in out:
        out["homo"] = float(m[-1].group(1))
    return out


def _site_moments(text: str) -> list:
    blocks = [m.end() for m in re.finditer(r"Magnetic moment per site", text)]
    if not blocks:
        return []
    sites = []
    for line in text[blocks[-1]:].splitlines()[1:]:
        m = re.search(rf"atom\s*:?\s*(\d+).*?magn\s*[=:]\s*((?:{_NUM}\s*){{1,3}})", line)
        if not m:
            if sites:
                break
            continue
        sites.append(float(m.group(2).split()[-1]))
    return sites


# ================================================================================================ the region
def defect_region(recipe: Mapping) -> dict:
    """{"defect": its atoms, "shell1", "shell2": the neighbour shells} (1-based) of a defect supercell recipe: from
    the defect field (the builder's shells), or worked out from the structure and the defect's atoms / vacancies
    when the field has none (missing or empty: recipes written by hand or by scripts often carry "shells": []).
    A vacancy has no atoms of its own: its region is its neighbour shells, where its states are localised."""
    norm, _ = Q.normalize(recipe)
    info = norm.get("defect") or {}
    atoms = [int(a) for a in info.get("atoms") or []]
    shells = info.get("shells")
    if not shells and (atoms or info.get("vacancies")):
        import prayoga_dft.qe_defects as D                       # spglib / scipy only when needed
        import prayoga_dft.qe_edit as E
        try:
            cell, frac = E._cell_and_frac(norm)
        except E.EditError:                                     # no complete cell: the defect's own atoms only
            cell = frac = None
        if cell is not None:
            sites = [frac[a - 1] for a in atoms if 0 < a <= len(frac)] + [np.asarray(v, float)
                                                                           for v in info.get("vacancies") or []]
            shells = [[i + 1 for i in sh]
                      for sh in D.neighbour_shells(cell, frac, sites, exclude=[a - 1 for a in atoms])]
    shells = shells or []
    return {"defect": atoms, "shell1": list(shells[0]) if shells else [],
            "shell2": list(shells[1]) if len(shells) > 1 else []}


# ================================================================================================ the analysis
def _occupation(e: np.ndarray, ef: Optional[float], sigma: float, kind: str = "mv") -> np.ndarray:
    """The occupation of states at energies ``e`` (eV) as pw.x smears them (its wgauss): Gaussian,
    Marzari-Vanderbilt (cold), Methfessel-Paxton (first order) or Fermi-Dirac, of width ``sigma`` (eV); clipped to
    0 ... 1 (MP and MV overshoot a little)."""
    if ef is None:
        return np.full(e.shape, np.nan)
    from scipy.special import erf
    x = np.clip((ef - e) / max(sigma, 1e-5), -60, 60)
    k = (kind or "mv").lower()
    if k in ("fd", "f-d", "fermi-dirac"):
        f = 1.0 / (1.0 + np.exp(-x))
    elif k in ("mp", "m-p", "methfessel-paxton"):
        f = 0.5 * (1 + erf(x)) + x * np.exp(-x * x) / (2 * math.sqrt(math.pi))
    elif k in ("gaussian", "gauss"):
        f = 0.5 * (1 + erf(x))
    else:                                                  # mv, m-v, marzari-vanderbilt, cold
        xp = x - 1 / math.sqrt(2)
        f = 0.5 * erf(xp) + np.exp(-np.minimum(xp * xp, 200)) / math.sqrt(2 * math.pi) + 0.5
    return np.clip(f, 0.0, 1.0)


FULL_OCC = 0.95      # a band at least this occupied (k-averaged) is filled, at most 1 - this empty; between: partly filled
EF_TOL = 1e-3        # eV: a band whose top (bottom) is this close to E_F still lies below (above) it


def _channel_fermi(fermi, ch):
    if isinstance(fermi, Mapping):
        v = fermi.get(ch, fermi.get("fermi"))
    else:
        v = fermi
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)


def frontier(bands: Mapping, fermi=None) -> dict:
    """The highest occupied and the lowest empty state of the cell, whatever their character (defect or host):
    {"homo_eV", "lumo_eV", "gap_eV", "homo": {band, channel}, "lumo": {...}} from the bands' (JSON) min / max / occ
    per channel. Only filled and empty bands set the two states. A band is filled with occ >= FULL_OCC, or when it
    lies below E_F along the band path (its top at most E_F); empty with occ <= 1 - FULL_OCC, or when it lies
    above E_F along the band path. A band below (above) E_F that the smearing leaves partly occupied is listed in
    "smeared" ({band, channel, occupation, side}): a band at 0.7 that lies 0.02 eV below E_F everywhere (cold
    smearing of 0.136 eV) is filled, and the path gap is taken above it. ``fermi``: E_F (eV), one number
    or per channel ({"up": .., "down": .., "fermi": ..}); without it, the occupations alone.
    A band that crosses E_F is partly filled: it holds the Fermi level, so the cell has no gap - "partly_filled"
    lists those bands ({band, channel, occupation}), "no_gap" is true and gap_eV is 0 (also when a filled band's
    top lies above an empty band's bottom). {} without occupations."""
    homo = lumo = None
    partly, smeared = [], []
    for ch, b in (bands or {}).items():
        ef = _channel_fermi(fermi, ch)
        for i, o in enumerate(b.get("occ") or []):
            if o is None or (isinstance(o, float) and math.isnan(o)):
                continue
            top, bottom = b["max"][i], b["min"][i]
            below = ef is not None and top is not None and top <= ef + EF_TOL
            above = ef is not None and bottom is not None and bottom >= ef - EF_TOL
            if o >= FULL_OCC or below:
                if below and o < FULL_OCC:
                    smeared.append({"band": i + 1, "channel": ch, "occupation": round(float(o), 3), "side": "below"})
                if top is not None and (homo is None or top > homo[0]):
                    homo = (float(top), i + 1, ch)
            elif o <= 1 - FULL_OCC or above:
                if above and o > 1 - FULL_OCC:
                    smeared.append({"band": i + 1, "channel": ch, "occupation": round(float(o), 3), "side": "above"})
                if bottom is not None and (lumo is None or bottom < lumo[0]):
                    lumo = (float(bottom), i + 1, ch)
            else:
                partly.append({"band": i + 1, "channel": ch, "occupation": round(float(o), 3)})
    out = {}
    if homo:
        out.update(homo_eV=round(homo[0], 4), homo={"band": homo[1], "channel": homo[2]})
    if lumo:
        out.update(lumo_eV=round(lumo[0], 4), lumo={"band": lumo[1], "channel": lumo[2]})
    if partly:
        out["partly_filled"] = partly
    if smeared:
        out["smeared"] = smeared
    if partly or (homo and lumo and lumo[0] <= homo[0]):
        out.update(gap_eV=0.0, no_gap=True)
    elif homo and lumo:
        out["gap_eV"] = round(lumo[0] - homo[0], 4)
    return out


def far_atoms(norm: Mapping, region: Mapping) -> list:
    """The atoms (0-based) far from the defect - not the defect's own, not in its first two shells - whose states
    are those of the host; all atoms of a host reference."""
    nat = len(norm["structure"]["atoms"])
    near = set(a - 1 for a in region.get("defect", []) + region.get("shell1", []) + region.get("shell2", []))
    far = [i for i in range(nat) if i not in near]
    if len(far) < 4:
        near = set(a - 1 for a in region.get("defect", []) + region.get("shell1", []))
        far = [i for i in range(nat) if i not in near]
    return far


def defect_states(folder: str, recipe: Mapping, *, summary: Optional[Mapping] = None,
                  enrichment_min: float = ENRICH_MIN) -> dict:
    """The states of a defect (or host reference) supercell run in ``folder`` (qe_bands.xml, qe_projwfc_up
    [, qe_projwfc_down], qe_scf.out). See the module's description; the result is JSON-ready.

    A vacancy (no atoms of its own; its region is its neighbour shells) has its bands judged by enrichment: the
    share of a band's weight on the shell's element(s) that sits on the shell, divided by the shell's fraction of
    those atoms (host bands about 1). A band is localised with at least ``enrichment_min`` and at least LOC_MIN of it
    on the shell. Other defects: at least max(LOC_MIN, LOC_FACTOR x the region's share of the atoms) on the region."""
    norm, _ = Q.normalize(recipe)
    info = norm.get("defect") or {}
    reference = bool(info.get("reference"))
    nat = len(norm["structure"]["atoms"])
    elements = [Q.element_of(a["species"]) for a in norm["structure"]["atoms"]]
    xml = _bands_xml(os.path.join(folder, "qe_bands.xml"))
    if xml["noncolin"]:
        raise StatesError("non-collinear spins: the defect levels are for runs without spin or with collinear spins")
    scf_path = os.path.join(folder, "qe_scf.out")
    scf_text = open(scf_path, encoding="utf-8", errors="replace").read() if os.path.isfile(scf_path) else ""
    fermi = scf_fermi(scf_text)
    occ = norm["occupations"]
    sigma = (occ.get("degauss") or 0.005) * RY_EV if occ["kind"] == "smearing" else 0.01
    smear = occ.get("smearing") if occ["kind"] == "smearing" else "fd"
    notes = []
    region = defect_region(norm) if not reference else {"defect": [], "shell1": [], "shell2": []}
    reg1 = [a - 1 for a in region["defect"] + region["shell1"] if 0 < a <= nat]
    reg2 = reg1 + [a - 1 for a in region["shell2"] if 0 < a <= nat]
    share = len(reg1) / nat if nat else 0.0
    loc_cut = max(LOC_MIN, LOC_FACTOR * share)
    vacancy = bool(reg1) and not region["defect"] and not reference
    shell_el = sorted({elements[a] for a in reg1})
    el_atoms = [i for i in range(nat) if elements[i] in shell_el]
    el_frac = len(reg1) / len(el_atoms) if el_atoms else 0.0         # the shell's fraction of its element's atoms
    far = far_atoms(norm, region)
    far_sum: dict = {}                                  # element -> [sum of weight, sum of weight x energy]
    far_atom: dict = {}                                 # far atom -> [sum of weight, sum of weight x energy]
    occ_atom: dict = {}                                 # channel -> the occupied weight on each atom (path average)

    # projections: one file per spin channel
    proj = {}
    names = {"all": "qe_projwfc_up", "up": "qe_projwfc_up", "down": "qe_projwfc_down"}
    for ch in xml["channels"]:
        p = os.path.join(folder, names[ch])
        if not os.path.isfile(p):
            continue
        pr = read_projwfc(p, nat)
        e = xml["channels"][ch]
        if pr["nks"] == 2 * e.shape[0] and ch in ("up", "down"):     # both spins in one file
            half = e.shape[0]
            sl = slice(0, half) if ch == "up" else slice(half, 2 * half)
            pr = dict(pr, atom=pr["atom"][:, sl], atom_l=pr["atom_l"][:, :, sl], nks=half)
        if pr["nks"] != e.shape[0] or pr["nbnd"] != e.shape[1] or pr["natoms"] != nat:
            notes.append(f"{names[ch]} has {pr['nks']} k-points x {pr['nbnd']} bands on {pr['natoms']} "
                         f"atoms, the run {e.shape[0]} x {e.shape[1]} on {nat}: no localisation")
            continue
        proj[ch] = pr
    if not proj:
        notes.append("no orbital projections: the levels are not told apart from the bands")

    channels = {}
    ef_used = {}                                        # channel -> the E_F its occupations were taken at
    spin = xml["lsda"]
    for ch, e in xml["channels"].items():
        ef = fermi.get(ch) if ch in ("up", "down") and ch in fermi else fermi.get("fermi")
        if ef is None and "homo" in fermi:              # fixed occupations: between the highest and lowest levels
            ef = (fermi["homo"] + fermi["lumo"]) / 2 if "lumo" in fermi else fermi["homo"] + 5 * sigma
        o = _occupation(e, ef, sigma, smear)
        ef_used[ch] = ef
        band = {"min": e.min(axis=0), "max": e.max(axis=0), "mean": e.mean(axis=0), "occ": np.nanmean(o, axis=0)
                if ef is not None else np.full(e.shape[1], np.nan)}
        pr = proj.get(ch)
        if pr is not None:
            W = pr["atom"].astype(float)                                  # nat x nk x nb
            T = W.sum(axis=0)
            safe = np.where(T > 1e-8, T, np.nan)
            r1 = W[reg1].sum(axis=0) / safe if reg1 else np.zeros_like(T)
            r2 = W[reg2].sum(axis=0) / safe if reg2 else np.zeros_like(T)
            p = W / safe
            with np.errstate(divide="ignore", invalid="ignore"):
                pr_ratio = 1.0 / np.nansum(p * p, axis=0)
            if ef is not None:                  # the occupied states on the far atoms, per element (the alignment)
                occw = W * o[None, :, :]
                occ_atom[ch] = occw.sum(axis=2).mean(axis=1)
                for i in far:
                    el = elements[i]
                    acc = far_sum.setdefault(el, [0.0, 0.0])
                    w_i, we_i = float(occw[i].sum()), float((occw[i] * e).sum())
                    acc[0] += w_i
                    acc[1] += we_i
                    fa = far_atom.setdefault(i, [0.0, 0.0])
                    fa[0] += w_i
                    fa[1] += we_i
            if vacancy and el_frac > 0:                  # k-summed weights: the shell's part of its element's
                wel = W[el_atoms].sum(axis=0).sum(axis=0)
                with np.errstate(divide="ignore", invalid="ignore"):
                    band["enrich"] = np.where(wel > 1e-8, W[reg1].sum(axis=0).sum(axis=0) / wel, np.nan) / el_frac
            band.update({"loc": np.nanmean(r1, axis=0), "loc2": np.nanmean(r2, axis=0),
                         "participation": np.nanmean(pr_ratio, axis=0), "projected": np.nanmean(T, axis=0),
                         "_W": W, "_T": safe, "_L": pr["atom_l"].astype(float)})
        band["fermi"] = ef
        channels[ch] = band

    # bulk-like band edges of the cell itself and the bottom of its valence band (the alignment)
    def localised(b, i):
        if "loc" not in b or reference or not reg1:
            return False
        if "enrich" in b:
            return bool(b["loc"][i] >= LOC_MIN and b["enrich"][i] >= enrichment_min)
        return bool(b["loc"][i] >= loc_cut)

    def bulk(b, i):
        return not localised(b, i)
    if vacancy and el_frac >= DENSE_SHELL:
        notes.append(f"the vacancies' neighbour shells hold {len(reg1)} of the {len(el_atoms)} "
                     f"{'/'.join(shell_el)} atoms ({100 * el_frac:.0f}%): localisation is weak at this concentration "
                     f"(levels by enrichment on the shell, at least {enrichment_min:g}; compare with a host reference)")
    edges = {}
    vbm, cbm, bottoms = None, None, []
    for ch, b in channels.items():
        nb = len(b["mean"])
        occd = [i for i in range(nb) if b["occ"][i] > 0.5]
        empty = [i for i in range(nb) if b["occ"][i] <= 0.5]
        bl = [i for i in range(nb) if bulk(b, i)]
        if bl:
            bottoms.append(float(b["min"][bl[0]]))
        v = [b["max"][i] for i in occd if bulk(b, i)]
        c = [b["min"][i] for i in empty if bulk(b, i)]
        if v:
            vbm = max(vbm, max(v)) if vbm is not None else max(v)
        if c:
            cbm = min(cbm, min(c)) if cbm is not None else min(c)
    if vbm is not None:
        edges["vbm_eV"] = round(float(vbm), 4)
    if cbm is not None:
        edges["cbm_eV"] = round(float(cbm), 4)
    if vbm is not None and cbm is not None:
        edges["gap_eV"] = round(float(cbm - vbm), 4)
    edges["from"] = "occupation" if reference or not proj else "bulk-like (delocalised) bands"
    bottom = round(float(np.mean(bottoms)), 4) if bottoms else None

    # the levels: localised bands near the gap
    levels = []
    lo = (vbm - WINDOW_EV) if vbm is not None else None
    hi = (cbm + WINDOW_EV) if cbm is not None else None
    if not reference and proj:
        for ch, b in channels.items():
            if "loc" not in b:
                continue
            for i in range(len(b["mean"])):
                m = float(b["mean"][i])
                if not localised(b, i) or (lo is not None and m < lo) or (hi is not None and m > hi):
                    continue
                if lo is None and hi is None and b["fermi"] is not None and abs(m - b["fermi"]) > 3.0:
                    continue
                levels.append(_level(ch, i, b, elements, spin))
        kept = []
        for ch in channels:                             # at most MAX_LEVELS per spin channel, nearest its Fermi energy
            mine = [lv for lv in levels if lv["channel"] == ch]
            if len(mine) > MAX_LEVELS:
                ef0 = channels[ch]["fermi"] if channels[ch]["fermi"] is not None else (fermi.get("fermi") or 0.0)
                notes.append(f"{len(mine)} localised bands near the gap{f' ({ch})' if spin else ''}: the {MAX_LEVELS} "
                             "nearest the Fermi energy kept")
                mine = sorted(mine, key=lambda x: abs(x["mean_eV"] - ef0))[:MAX_LEVELS]
            kept += mine
        levels = sorted(kept, key=lambda x: (x["mean_eV"], x["channel"]))

    # the moments on the defect
    moments = {}
    sm = _site_moments(scf_text)
    s = summary or {}
    for k in ("total_magnetization", "absolute_magnetization"):
        if s.get(k) is not None:
            moments[k.split("_")[0]] = s[k]
    if not moments and spin:
        m = re.findall(rf"total magnetization\s*=\s*({_NUM})\s+Bohr", scf_text)
        a = re.findall(rf"absolute magnetization\s*=\s*({_NUM})\s+Bohr", scf_text)
        if m:
            moments["total"] = float(m[-1])
        if a:
            moments["absolute"] = float(a[-1])
    per_atom, method = None, None
    mom_path = os.path.join(folder, MOMENTS_OUT)
    if (spin or norm["spin"] == "collinear") and os.path.isfile(mom_path):
        low = lowdin_moments(open(mom_path, encoding="utf-8", errors="replace").read())
        if len(low) == nat:
            per_atom, method = low, "lowdin"
        elif low:
            notes.append(f"{MOMENTS_OUT} has {len(low)} atoms, the run {nat}: its moments are not used")
    if spin and per_atom is None and "up" in occ_atom and "down" in occ_atom:
        per_atom = [float(x) for x in occ_atom["up"] - occ_atom["down"]]
        method = "band path"
    if per_atom is not None:
        moments["method"] = method
        moments["per_atom_sum"] = round(sum(per_atom), 3)
        moments["region"] = round(sum(per_atom[i] for i in reg1), 4) if reg1 else None
        moments["region_2"] = round(sum(per_atom[i] for i in reg2), 4) if reg2 else None
    elif sm and len(sm) == nat:
        moments["method"] = "spheres"
        moments["region"] = round(sum(sm[i] for i in reg1), 4) if reg1 else None
    if sm and len(sm) == nat:
        moments["region_spheres"] = round(sum(sm[i] for i in reg1), 4) if reg1 else None
    ref = per_atom if per_atom is not None else (sm if sm and len(sm) == nat else None)
    if ref is not None:
        top = sorted(range(nat), key=lambda i: -abs(ref[i]))[:12]
        moments["sites"] = [dict({"atom": i + 1, "element": elements[i], "where": _where(i + 1, region),
                                  "moment": round(ref[i], 4)},
                                 **({"sphere": round(sm[i], 4)} if sm and len(sm) == nat else {}))
                            for i in top if abs(ref[i]) >= 0.01]

    def rnd(a, d=4):
        return [None if (x is None or (isinstance(x, float) and math.isnan(x))) else round(float(x), d) for x in a]
    bands_out = {}
    for ch, b in channels.items():
        bands_out[ch] = {k: rnd(b[k], 3 if k != "occ" else 3) for k in ("min", "max", "mean", "occ", "loc", "loc2",
                                                                         "enrich") if k in b}
        if "loc" in b:
            bands_out[ch]["localised"] = [localised(b, i) for i in range(len(b["mean"]))]
    far_out = {"atoms": [i + 1 for i in far],
               "elements": {el: {"weight": round(w, 4), "energy_eV": round(we / w, 5)}
                            for el, (w, we) in sorted(far_sum.items()) if w > 1e-6},
               "per_atom": [{"atom": i + 1, "element": elements[i], "weight": round(w, 4), "energy_eV": round(we / w, 5)}
                            for i, (w, we) in sorted(far_atom.items()) if w > 1e-6]}
    return {"format": FORMAT, "version": VERSION, "far": far_out, "label": info.get("label") or ("host" if reference else None),
            "reference": reference, "host": info.get("host"), "supercell": info.get("supercell"), "atoms": nat,
            "region": region, "region_share": round(share, 4),
            "localised_above": round(LOC_MIN if vacancy else loc_cut, 3),
            "localised_by": "enrichment" if vacancy else "share",
            **({"enrichment_above": enrichment_min, "shell_fraction": round(el_frac, 4), "shell_elements": shell_el}
               if vacancy else {}),
            "spin": spin, "channels": list(channels), "electrons": xml["nelec"],
            "fermi_eV": fermi.get("fermi", (fermi.get("homo") if "homo" in fermi else None)),
            **({"fermi_up_eV": fermi["up"], "fermi_down_eV": fermi["down"]} if "up" in fermi else {}),
            "smearing_eV": round(sigma, 4), "bottom_eV": bottom, "edges": edges, "frontier": frontier(bands_out, ef_used),
            "levels": levels,
            "moments": moments, "projected": bool(proj), "bands": bands_out, "notes": notes}


def lowdin_moments(text: str) -> list:
    """The moment of each atom (Bohr magnetons) from projwfc.x's Lowdin charges of a spin-polarised run: its
    'polarization' (spin up - spin down; from the two when the line is missing). [] without them."""
    blocks = [m.end() for m in re.finditer(r"Lowdin Charges", text)]
    if not blocks:
        return []
    out, cur = {}, None
    up = None
    for line in text[blocks[-1]:].splitlines():
        m = re.search(rf"Atom\s*#\s*(\d+)\s*:\s*total charge\s*=\s*({_NUM})", line)
        if m:
            cur, up = int(m.group(1)), None
            continue
        if cur is None:
            if re.search(r"Spilling", line):
                break
            continue
        m = re.search(rf"polarization\s*=\s*({_NUM})", line)
        if m:
            out[cur] = float(m.group(1))
            continue
        m = re.search(rf"spin up\s*=\s*({_NUM})", line)
        if m:
            up = float(m.group(1))
            continue
        m = re.search(rf"spin down\s*=\s*({_NUM})", line)
        if m and up is not None and cur not in out:
            out[cur] = up - float(m.group(1))
        if re.search(r"Spilling", line):
            break
    if not out:
        return []
    n = max(out)
    return [round(out.get(i, 0.0), 4) for i in range(1, n + 1)]


def _where(atom: int, region: Mapping) -> str:
    if atom in region.get("defect", []):
        return "defect"
    if atom in region.get("shell1", []):
        return "shell 1"
    if atom in region.get("shell2", []):
        return "shell 2"
    return "farther"


def _level(ch: str, i: int, b: Mapping, elements: list, spin: bool) -> dict:
    W, T, L = b["_W"][:, :, i], b["_T"][:, i], b["_L"][:, :, :, i]       # nat x nk, nk, nat x 4 x nk
    share_atom = np.nanmean(W / T, axis=1)                               # per atom, averaged over k
    share_l = np.nanmean(L / T, axis=2)                                  # nat x 4
    by = {}
    for a in range(share_l.shape[0]):
        for li in range(4):
            if share_l[a, li] > 0:
                key = (elements[a], L_NAMES[li])
                by[key] = by.get(key, 0.0) + float(share_l[a, li])
    char = [{"element": el, "l": lq, "share": round(v, 3)} for (el, lq), v in
            sorted(by.items(), key=lambda kv: -kv[1]) if v >= 0.05][:4]
    top = np.argsort(-share_atom)[:4]
    occ = b["occ"][i]
    occ = None if occ is None or math.isnan(float(occ)) else float(occ)
    return {"band": i + 1, "channel": ch, "mean_eV": round(float(b["mean"][i]), 4),
            "min_eV": round(float(b["min"][i]), 4), "max_eV": round(float(b["max"][i]), 4),
            "width_eV": round(float(b["max"][i] - b["min"][i]), 4),
            "occupation": None if occ is None else round(occ, 3),
            "electrons": None if occ is None else round(occ * (1 if spin else 2), 3),
            "localisation": round(float(b["loc"][i]), 3), "localisation_2": round(float(b["loc2"][i]), 3),
            **({"enrichment": round(float(b["enrich"][i]), 3)} if "enrich" in b else {}),
            "participation": round(float(b["participation"][i]), 2), "projected": round(float(b["projected"][i]), 3),
            "character": char,
            "atoms": [{"atom": int(a) + 1, "element": elements[a], "share": round(float(share_atom[a]), 3)}
                      for a in top if share_atom[a] >= 0.03]}


def summary_of(states: Mapping) -> dict:
    """A few numbers of defect_states for the run's summary."""
    lv = states.get("levels") or []
    return {"label": states.get("label"), "reference": states.get("reference"), "levels": len(lv),
            "edges": states.get("edges"), "bottom_eV": states.get("bottom_eV"),
            "moment_region": (states.get("moments") or {}).get("region"),
            "first": [{k: x[k] for k in ("band", "channel", "mean_eV", "occupation", "localisation")} for x in lv[:8]]}


# ================================================================================================ against the host
def align_levels(defect: Mapping, host: Optional[Mapping] = None, *, window_eV: float = 2.0) -> dict:
    """The defect's levels against the host's band edges: energies relative to the host's valence top (0), the
    two runs aligned on the far atoms' occupied states (far_shift; else the valence band bottoms). Without ``host``
    the defect cell's own bulk-like edges stand in for the host's (less exact: they are perturbed by the defect);
    ``alignment.edge_check_eV``: the cell's own edges against the host's after the alignment. Also every band of the cell
    from ``window_eV`` below the valence top to as far above the conduction bottom, for the level diagram.
    With a host reference, a band of the defect cell that lies wholly inside the host's gap is a level too (a second
    criterion, beside the localisation): every level says how it was found ("criteria": "localised", "host gap")."""
    warn, notes_extra = [], []
    method, per, check = "none (the defect cell's own edges)", {}, {}
    if host is not None:
        if not host.get("reference"):
            raise StatesError("the host run is not a host reference (make it with \"Host reference\")")
        if defect.get("supercell") and host.get("supercell") and defect["supercell"] != host["supercell"]:
            raise StatesError(f"the host reference's supercell is {host['supercell']}, the defect's "
                              f"{defect['supercell']}")
        if defect.get("host") and host.get("host") and defect["host"] != host["host"]:
            warn.append(f"the host reference is of {host['host']!r}, the defect of {defect['host']!r}")
        he = host.get("edges") or {}
        if he.get("vbm_eV") is None or he.get("cbm_eV") is None or (he.get("gap_eV") or 0) <= 0:
            raise StatesError("the host reference has no gap along the path")
        shift, method, per = far_shift(defect, host)
        if shift is None:
            if defect.get("bottom_eV") is None or host.get("bottom_eV") is None:
                raise StatesError("nothing to align the two runs on (no projections and no valence band bottom)")
            shift = float(host["bottom_eV"]) - float(defect["bottom_eV"])
            method = "the bottom of the valence bands"
            warn.append("aligned on the bottom of the valence bands (no far atoms' projections): less exact")
        vbm, cbm = float(he["vbm_eV"]) - shift, float(he["cbm_eV"]) - shift    # in the defect run's energies
        source = "host reference"
        own = defect.get("edges") or {}
        check = {}
        if own.get("vbm_eV") is not None:
            check["vbm_eV"] = round(float(own["vbm_eV"]) - vbm, 3)
        if own.get("cbm_eV") is not None:
            check["cbm_eV"] = round(float(own["cbm_eV"]) - cbm, 3)
        dv, dc = check.get("vbm_eV"), check.get("cbm_eV")
        if dv is not None and dc is not None and abs(dv) > EDGE_TOL_EV and abs(dc) > EDGE_TOL_EV and dv * dc > 0:
            warn.append(f"both band edges of the defect cell are {dv:+.2f} / {dc:+.2f} eV from the host's after the "
                        "alignment: the alignment may be off (a larger supercell helps)")
        else:
            for name, d in (("valence top", dv), ("conduction bottom", dc)):
                if d is not None and abs(d) > EDGE_TOL_EV:
                    notes_extra.append(f"the defect cell's bulk-like {name} is {d:+.2f} eV from the host's: the "
                                       "defect's states take weight from that band edge (usual in small supercells)")
    else:
        own = defect.get("edges") or {}
        if own.get("vbm_eV") is None or own.get("cbm_eV") is None:
            raise StatesError("the defect cell has no bulk-like band edges: run the host reference")
        shift, vbm, cbm = 0.0, float(own["vbm_eV"]), float(own["cbm_eV"])
        source = "the defect cell's own bulk-like bands"
        warn.append("no host reference: the band edges are the defect cell's own bulk-like bands")
    gap = cbm - vbm

    def rel(e):
        return None if e is None else round(float(e) - vbm, 4)
    def in_host_gap(lo, hi):
        return host is not None and lo is not None and hi is not None and lo > 0 and hi < gap

    levels = []
    for lv in defect.get("levels") or []:
        e = rel(lv["mean_eV"])
        where = "gap" if 0 < e < gap else ("valence band" if e <= 0 else "conduction band")
        lo, hi = rel(lv["min_eV"]), rel(lv["max_eV"])
        crit = ["localised"] + (["host gap"] if in_host_gap(lo, hi) else [])
        levels.append(dict(lv, energy_eV=e, min_rel_eV=lo, max_rel_eV=hi, where=where, to_cbm_eV=round(gap - e, 4),
                           criteria=crit))
    listed = {(lv["channel"], lv["band"]) for lv in levels}
    states = {}
    loc_cut = defect.get("localised_above") or LOC_MIN
    for ch, b in (defect.get("bands") or {}).items():
        rows = []
        flags = b.get("localised")
        for i, m in enumerate(b.get("mean") or []):
            e = rel(m)
            if e is None or e < -window_eV or e > gap + window_eV:
                continue
            loc = (b.get("loc") or [None] * (i + 1))[i]
            enr = (b.get("enrich") or [None] * (i + 1))[i]
            lo, hi = rel(b["min"][i]), rel(b["max"][i])
            row = {"band": i + 1, "energy_eV": e, "min_rel_eV": lo, "max_rel_eV": hi, "occupation": b["occ"][i],
                   "localisation": loc, "localised": bool(flags[i]) if flags else (loc is not None and loc >= loc_cut)}
            if enr is not None:
                row["enrichment"] = enr
            if host is not None:
                row["in_host_gap"] = in_host_gap(lo, hi)
                if row["in_host_gap"] and (ch, i + 1) not in listed and not defect.get("reference"):
                    occ = b["occ"][i]
                    loc2 = (b.get("loc2") or [None] * (i + 1))[i]
                    levels.append({"band": i + 1, "channel": ch, "mean_eV": m, "min_eV": b["min"][i],
                                   "max_eV": b["max"][i], "width_eV": round(b["max"][i] - b["min"][i], 4),
                                   "occupation": occ, "electrons": None if occ is None else
                                   round(occ * (1 if defect.get("spin") else 2), 3),
                                   "localisation": loc if loc is not None else 0.0,
                                   "localisation_2": loc2 if loc2 is not None else 0.0, "participation": None,
                                   "projected": None, "character": [], "atoms": [],
                                   **({"enrichment": enr} if enr is not None else {}), "energy_eV": e,
                                   "min_rel_eV": lo, "max_rel_eV": hi, "where": "gap", "to_cbm_eV": round(gap - e, 4),
                                   "criteria": ["host gap"]})
            rows.append(row)
        states[ch] = rows
    levels.sort(key=lambda x: (x["energy_eV"], x["channel"]))
    fermi = {k: rel(defect.get(f"{k}_eV")) for k in ("fermi", "fermi_up", "fermi_down") if defect.get(f"{k}_eV")
             is not None}
    fr = frontier(defect.get("bands") or {}, {k: defect.get(f"fermi_{k}_eV") for k in ("up", "down")
                                               if defect.get(f"fermi_{k}_eV") is not None}
                  | {"fermi": defect.get("fermi_eV")})    # the highest occupied / lowest empty state, any character
    front = dict(fr, homo_eV=rel(fr.get("homo_eV")), lumo_eV=rel(fr.get("lumo_eV"))) if fr else {}
    return {"label": defect.get("label"), "edges_from": source, "shift_eV": round(shift, 4),
            "vbm_eV": 0.0, "cbm_eV": round(gap, 4), "gap_eV": round(gap, 4), "fermi": fermi, "frontier": front,
            "levels": levels,
            "in_gap": sum(1 for x in levels if x["where"] == "gap"), "states": states, "spin": defect.get("spin"),
            "moments": defect.get("moments") or {}, "region": defect.get("region"), "warnings": warn,
            "alignment": {"method": method, "per_element_eV": per, "edge_check_eV": check},
            "notes": list(defect.get("notes") or []) + notes_extra}


def far_shift(defect: Mapping, host: Mapping) -> tuple:
    """(shift (eV, added to the defect run's energies to put them on the host's), method, per element): the
    centroid of the occupied states on the far atoms of each element in the defect cell matched to the same in the
    host - like an electrostatic potential alignment far from the defect, and window-free. (None, ..) without
    the projections of both runs."""
    fd = (defect.get("far") or {}).get("elements") or {}
    fh = (host.get("far") or {}).get("elements") or {}
    common = [el for el in fd if el in fh]
    if not common:
        return None, None, {}
    per = {el: round(fh[el]["energy_eV"] - fd[el]["energy_eV"], 4) for el in common}
    w = {el: fd[el]["weight"] for el in common}
    shift = sum(per[el] * w[el] for el in common) / sum(w.values())
    return shift, "the occupied states of the atoms far from the defect", per
