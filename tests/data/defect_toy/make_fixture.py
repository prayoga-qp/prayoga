# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Writes the synthetic defect-states fixtures of tests/test_qe_defect_states.py (class ToyVacancy).

A toy rock-salt crystal (KCl-like, a = 6.29 Å) with anion vacancies. The bands and projections are made up here,
not computed: smooth cosine bands near a gap, with weights per atom and l (s, p, d) chosen so that the vacancy
bands sit on the cations around the vacancies. Nothing comes from a DFT run. Three fixtures:

- toy_v3:      one vacancy in the 2 x 2 x 2 conventional cell (63 atoms, 3 % of the anions): one filled level, two
               empty levels on the six neighbours and a weaker fourth one;
- toy_v10:     six vacancies in the 4 x 2 x 2 conventional cell (122 atoms, 9 %): their shells hold 36 of the 64
               cations (dense: localisation by enrichment is weak), six filled vacancy bands per spin;
- toy_v10_nou: the same cell with the top filled vacancy band just below E_F, so the smearing leaves it partly
               occupied (as a run without a Hubbard U would).

Each fixture is <name>.json (the recipe, "shells": [] so the region is worked out from the structure) and
<name>_gap_bands.npz: E_up / E_down (float32, k x bands, eV), W_up / W_down (float16, atoms x (s, p, d) x k x bands),
first_band (the run's number of the first band kept), fermi_line (pw.x's line), nelec, down_from_up.

    PYTHONPATH=dft python tests/data/defect_toy/make_fixture.py
"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
A = 6.29                     # Å, the toy rock-salt's conventional cell
NK = 13
CATION, ANION = "K", "Cl"


def rocksalt(n):
    """(lattice vectors, [(element, frac)]) of n[0] x n[1] x n[2] conventional cells: the cations first."""
    base = [(0, 0, 0), (0.5, 0.5, 0), (0.5, 0, 0.5), (0, 0.5, 0.5)]
    cat, an = [], []
    for i in range(n[0]):
        for j in range(n[1]):
            for k in range(n[2]):
                for b in base:
                    cat.append(((i + b[0]) / n[0], (j + b[1]) / n[1], (k + b[2]) / n[2]))
                    an.append(((i + (b[0] + 0.5) % 1) / n[0], (j + b[1]) / n[1], (k + b[2]) / n[2]))
    vec = np.diag([A * x for x in n])
    return vec, [(CATION, p) for p in cat] + [(ANION, p) for p in an]


def neighbours(vec, sites, p, cut):
    out = []
    for i, (el, q) in enumerate(sites):
        d = np.asarray(q) - np.asarray(p)
        d -= np.round(d)
        if np.linalg.norm(d @ vec) < cut:
            out.append(i)
    return out


def pick_vacancies(vec, sites, count):
    """Anion sites whose six cation neighbours are disjoint (greedy, in site order)."""
    taken, chosen = set(), []
    for i, (el, q) in enumerate(sites):
        if el != ANION:
            continue
        nb = neighbours(vec, sites, q, 0.51 * A + 1e-6)
        nb = [j for j in nb if sites[j][0] == CATION]
        if len(nb) == 6 and not taken & set(nb):
            chosen.append(i)
            taken |= set(nb)
            if len(chosen) == count:
                return chosen
    raise RuntimeError("not enough disjoint vacancies")


def recipe(name, title, n, vac_idx, vec, sites):
    kept = [s for i, s in enumerate(sites) if i not in vac_idx]
    vacancies = [[round(float(x), 6) for x in sites[i][1]] for i in vac_idx]
    return {
        "format": "prayog-qe-recipe", "version": 1, "name": title,
        "description": "Synthetic test fixture: a toy rock-salt crystal with anion vacancies; the bands and "
                       "projections are made up (tests/data/defect_toy/make_fixture.py), not computed.",
        "structure": {"lattice": {"ibrav": 0, "vectors": vec.tolist()}, "positions": "crystal",
                      "atoms": [[el, *[round(float(x), 6) for x in p]] for el, p in kept]},
        "species": {CATION: {"pseudo": "K.pbe-spn-kjpaw_psl.1.0.0.UPF", "starting_magnetization": 0.1},
                    ANION: {"pseudo": "cl_pbe_v1.4.uspp.F.UPF"}},
        "spin": "collinear", "cutoffs": {"ecutwfc": 45, "ecutrho": 360},
        "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
        "scf": {"kmesh": [2, 2, 2]}, "electrons": {"conv_thr": 1e-08},
        "defect": {"label": f"V_{ANION}\u00d7{len(vac_idx)}", "host": f"{CATION}{ANION} (Fm-3m, toy)", "host_atoms": 2,
                   "supercell": [[n[0], 0, 0], [0, n[1], 0], [0, 0, n[2]]], "cells": 4 * n[0] * n[1] * n[2],
                   "operations": [{"kind": "vacancy", "element": None, "host_element": ANION, "position": v,
                                   "label": f"V_{ANION}"} for v in vacancies],
                   "center": vacancies[0], "atoms": [], "vacancies": vacancies, "atoms_total": len(kept),
                   "shells": [], "charge": 0},
    }, kept


def bands(spec, rng, ef):
    """spec: [(kind, min, max, shell share)] from E_F -> E (NK x nb, absolute eV)."""
    t = np.linspace(0, np.pi, NK)
    E = np.empty((NK, len(spec)))
    for b, (_, lo, hi, _) in enumerate(spec):
        phase = rng.uniform(0, 1)
        shape = 0.5 * (1 - np.cos(t + phase * np.pi))     # 0 ... 1 along the path
        shape = (shape - shape.min()) / (shape.max() - shape.min())
        E[:, b] = ef + lo + (hi - lo) * shape
    return E


def weights(spec, kept, shell, rng):
    """atoms x (s, p, d) x k x bands: about 0.9 of each state projected."""
    nat = len(kept)
    cat = np.array([el == CATION for el, _ in kept])
    sh = np.zeros(nat, bool)
    sh[list(shell)] = True
    W = np.zeros((nat, 3, NK, len(spec)))
    for b, (kind, _, _, share) in enumerate(spec):
        noise = 1 + 0.05 * rng.standard_normal((nat, NK))
        if kind == "valence":                     # anion p, a little cation d
            per = np.where(cat, 0.15 / cat.sum(), 0.75 / (~cat).sum())
            lw = np.where(cat[:, None], [0.2, 0.0, 0.8], [0.05, 0.95, 0.0])
        elif kind == "conduction":                # cation s and d
            per = np.where(cat, 0.75 / cat.sum(), 0.15 / (~cat).sum())
            lw = np.where(cat[:, None], [0.4, 0.1, 0.5], [0.3, 0.7, 0.0])
        else:                                     # a vacancy band: `share` on the shell's cations
            other_cat = cat & ~sh
            rest = 0.9 - share
            per = np.where(sh, share / sh.sum(), np.where(other_cat, 0.35 * rest / other_cat.sum(),
                                                          0.65 * rest / (~cat).sum()))
            per = per / 0.9
            lw = np.where(cat[:, None], [0.35, 0.05, 0.6], [0.1, 0.9, 0.0])
        w = 0.9 * per[:, None] * noise                                   # atoms x k
        W[:, :, :, b] = w[:, None, :] * lw[:, :, None]
    return W


def write(name, title, n, nvac, ef, first, spec_up, spec_down, seed):
    vec, sites = rocksalt(n)
    vac = pick_vacancies(vec, sites, nvac)
    r, kept = recipe(name, title, n, vac, vec, sites)
    import prayoga_dft.qe_defect_states as S
    reg = S.defect_region(r)
    shell = [a - 1 for a in reg["shell1"]]
    rng = np.random.default_rng(seed)
    out = {}
    for ch, spec in (("up", spec_up), ("down", spec_down)):
        out[f"E_{ch}"] = bands(spec, rng, ef).astype(np.float32)
        out[f"W_{ch}"] = weights(spec, kept, shell, rng).astype(np.float16)
    nocc = sum(1 for s in spec_up if s[2] < 0)
    np.savez_compressed(os.path.join(HERE, f"{name}_gap_bands.npz"), **out, first_band=np.int64(first),
                        fermi_line=np.str_(f"     the Fermi energy is {ef:10.4f} ev"), nelec=np.float64(2.0 * nocc),
                        down_from_up=np.bool_(False))
    with open(os.path.join(HERE, f"{name}.json"), "w", encoding="utf-8") as fh:
        json.dump(r, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print(name, len(kept), "atoms, shell", len(shell))


def valence(n, top):
    return [("valence", top - 0.35 * (n - i) - 0.3, top - 0.35 * (n - 1 - i), 0) for i in range(n)]


def conduction(n, bottom):
    return [("conduction", bottom + 0.4 * i, bottom + 0.4 * i + 0.55, 0) for i in range(n)]


def main():
    one = valence(8, -2.62) + [("vacancy", -1.54, -1.36, 0.72), ("vacancy", 0.58, 0.68, 0.70),
                               ("vacancy", 0.70, 0.82, 0.69), ("vacancy", 0.74, 1.40, 0.42)] + conduction(8, 0.91)
    one_dn = [(k, lo + 0.01, hi + 0.01, s) for k, lo, hi, s in one]
    write("toy_v3", "Toy rock-salt, 1 anion vacancy (synthetic fixture)", (2, 2, 2), 1, 6.1234, 151, one, one_dn, 3)

    six = (valence(10, -2.47) + [("vacancy", -1.75 + 0.18 * i, -1.55 + 0.15 * i, 0.70) for i in range(6)]
           + [("vacancy", 0.70, 0.84, 0.66), ("vacancy", 0.86, 1.02, 0.66)] + conduction(12, 1.25))
    write("toy_v10", "Toy rock-salt, 6 anion vacancies (synthetic fixture)", (4, 2, 2), 6, 5.4321, 301, six, six, 10)

    nou = (valence(10, -1.95) + [("vacancy", -1.25 + 0.18 * i, -1.05 + 0.15 * i, 0.70) for i in range(4)]
           + [("vacancy", -0.48, -0.30, 0.70), ("vacancy", -0.13, -0.025, 0.70)]
           + [("vacancy", 0.285, 0.40, 0.66), ("vacancy", 0.42, 0.60, 0.66)] + conduction(12, 0.95))
    write("toy_v10_nou", "Toy rock-salt, 6 anion vacancies, top band at E_F (synthetic fixture)", (4, 2, 2), 6,
          4.8765, 301, nou, nou, 11)


if __name__ == "__main__":
    main()
