# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""DFT+U+V: the inter-site V of a QE recipe as rules, written to pw.x's HUBBARD card as V lines.

A recipe stores rules, never atom indices:

    hubbard:
      projector: ortho-atomic
      u: {Ni1-3d: 7.65, Ni2-3d: 7.65, O-2p: 2.52}
      v:
        - {pair: [Ni1-3d, O-2p], shell: 1, value: 3.15}     # the first shell of O around each Ni1
        - {pair: [Ni2-3d, O-2p], cutoff: 2.2, value: 3.15}  # or every O within 2.2 A
      source: "arXiv 2205.02972, table 1"

and PRAYOGA writes the V lines from the structure each time it writes pw.x's input, so a species split (Ni1 / Ni2), a
supercell or a defect cell gets its own indices. What QE 7.5 does with them (its source, Modules/read_cards.f90
card_hubbard and PW/src/intersite_V.f90, and pw.x runs; docs/QE_RECIPES.md "DFT+U+V"):

* `V <species_i>-<nl> <species_j>-<nl> i j value`: i an atom of the cell (1..nat), j an atom of QE's 3x3x3 supercell
  (sc_size = 1): the cell's atoms first (1..nat), then one block of nat atoms per cell (nx, ny, nz) in -1..1, nx the
  outer loop, then ny, then nz, the origin cell left out; position = tau_j + nx a1 + ny a2 + nz a3. A pair beyond that
  supercell cannot be written: refused.
* both directions are written (i -> j and the image of j -> i), as hp.x writes them; QE gives the same table with one
  direction for the pairs it can map by symmetry, both always work.
* the second manifold needs no U: a V pair makes it Hubbard-active (QE prints U = 0 for it).
* projectors atomic, ortho-atomic and norm-atomic run; forces and stress (relax, vc-relax) only with atomic and
  ortho-atomic.
* noncollinear and spin-orbit runs accept V (scf checked with QE 7.6 in the cloud; the same code path in 7.5).
* pw.x prints its neighbour table ("i j dist (Bohr) V = ..."); the run's summary compares it with the pairs written.
"""
from __future__ import annotations

import itertools
import re
from typing import Mapping, Optional

import numpy as np

SC = 1                                    # QE's sc_size (Modules/parameters.f90)
TOL = 1e-3                                # Angstrom: one shell
BOHR = 0.529177210903
_MANIFOLD = re.compile(r"^([A-Za-z0-9_\-]+?)-([1-7])([spdf])$")


def supercell_order(nat: int, sc: int = SC) -> list:
    """[(atom index in the cell (0-based), (nx, ny, nz))] in QE's order: the cell, then the other cells."""
    out = [(i, (0, 0, 0)) for i in range(nat)]
    for n in itertools.product(range(-sc, sc + 1), repeat=3):
        if n != (0, 0, 0):
            out += [(i, n) for i in range(nat)]
    return out


def _species(manifold: str) -> str:
    m = _MANIFOLD.match(manifold)
    return m.group(1) if m else manifold


def _cart(cell, cart, order):
    return np.array([cart[i] + np.array(n) @ cell for i, n in order])


def rule_pairs(cell, cart, labels, rule: Mapping) -> dict:
    """{(i, j): distance (A)} for one rule in one direction (species of pair[0] in the cell -> species of pair[1] in
    the 3x3x3 supercell, 1-based QE indices), plus "beyond" (pairs within the rule's reach that lie outside the 3x3x3
    supercell) and "nearest" (the nearest distance of that species pair, for messages)."""
    cell, cart = np.asarray(cell, float), np.asarray(cart, float)
    a, b = _species(rule["pair"][0]), _species(rule["pair"][1])
    order = supercell_order(len(cart))
    sc = _cart(cell, cart, order)
    big = _cart(cell, cart, supercell_order(len(cart), SC + 1))
    pairs, beyond, nearest = {}, 0, None
    for i, lab in enumerate(labels):
        if lab != a:
            continue
        d = np.linalg.norm(sc - cart[i], axis=1)
        dj = [(float(d[j]), j) for j, (ja, _) in enumerate(order) if labels[ja] == b and d[j] > TOL]
        db = np.linalg.norm(big - cart[i], axis=1)
        far = [float(x) for (ja, _), x in zip(supercell_order(len(cart), SC + 1), db) if labels[ja] == b and x > TOL]
        if not far:
            continue
        nearest = min(far) if nearest is None else min(nearest, min(far))
        if rule.get("shell") is not None:
            shells = []
            for x in sorted(far):
                if not shells or x - shells[-1] > TOL:
                    shells.append(x)
            k = int(rule["shell"])
            if k > len(shells):
                continue
            reach = shells[k - 1] + TOL
            lo = shells[k - 2] + TOL if k > 1 else TOL
        else:
            reach, lo = float(rule["cutoff"]) + TOL, TOL
        for x, j in dj:
            if lo < x <= reach:
                pairs[(i + 1, j + 1)] = x
        beyond += sum(1 for x in far if lo < x <= reach) - sum(1 for x, _ in dj if lo < x <= reach)
    return {"pairs": pairs, "beyond": beyond, "nearest": nearest}


def _reverse(i: int, j: int, nat: int) -> tuple:
    """The pair (j's atom in the cell -> the image of i) in QE's numbering."""
    order = supercell_order(nat)
    ja, n = order[j - 1]
    back = tuple(-x for x in n)
    return ja + 1, order.index((i - 1, back)) + 1


def v_pairs(norm: Mapping, cell=None, cart=None) -> list:
    """[(manifold_i, manifold_j, i, j, value, distance)] of every V rule of a normalised QE recipe, both directions
    (sorted, no duplicates). Raises ValueError for a rule that finds no pair or reaches beyond QE's supercell."""
    from .qe import cartesian_positions, cell_vectors
    hub = norm.get("hubbard") or {}
    rules = hub.get("v") or []
    if not rules:
        return []
    cell = cell_vectors(norm["structure"]["lattice"]) if cell is None else cell
    cart = cartesian_positions(norm) if cart is None else cart
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    nat = len(labels)
    out = {}
    for n, r in enumerate(rules):
        got = rule_pairs(cell, cart, labels, r)
        if got["beyond"]:
            raise ValueError(f"hubbard.v[{n}]: {r['pair'][0]} - {r['pair'][1]}: {got['beyond']} pair(s) of this "
                             "shell lie beyond the 3x3x3 supercell QE takes V pairs from (sc_size = 1): a smaller "
                             "shell or cutoff, or a larger cell")
        if not got["pairs"]:
            near = f"; the nearest is {got['nearest']:.3f} A" if got["nearest"] is not None else ""
            raise ValueError(f"hubbard.v[{n}]: no {_species(r['pair'][1])} atom in this shell / cutoff of a "
                             f"{_species(r['pair'][0])} atom{near}")
        for (i, j), d in got["pairs"].items():
            out[(r["pair"][0], r["pair"][1], i, j)] = (float(r["value"]), d)
            ri, rj = _reverse(i, j, nat)
            out.setdefault((r["pair"][1], r["pair"][0], ri, rj), (float(r["value"]), d))
    return sorted(((mi, mj, i, j, v, d) for (mi, mj, i, j), (v, d) in out.items()), key=lambda t: (t[2], t[3], t[0]))


def v_lines(norm: Mapping, fmt) -> list:
    """pw.x's V lines ("  V Ni1-3d O-2p 1 3 3.15")."""
    return [f"  V {mi} {mj} {i} {j} {fmt(float(v))}" for mi, mj, i, j, v, _ in v_pairs(norm)]


def relabel_rules(rules, origin: Mapping) -> list:
    """V rules after species were split or renamed: origin {label now: the label it came from (itself if unchanged)}.
    A rule naming a source label is repeated for every label that came from it (Ni -> Ni1, Ni2: both get the rule);
    rules naming labels that no longer exist are dropped."""
    out = []
    for r in rules or []:
        if not isinstance(r, Mapping) or not isinstance(r.get("pair"), (list, tuple)) or len(r["pair"]) != 2:
            continue
        choices = []
        for m in r["pair"]:
            lab, _, orb = str(m).rpartition("-")
            choices.append([f"{new}-{orb}" for new, src in origin.items() if src == lab])
        for a in choices[0]:
            for b in choices[1]:
                rule = dict(r, pair=[a, b])
                if rule not in out:
                    out.append(rule)
    return out


def rule_summary(norm: Mapping) -> list:
    """Per rule of a normalised recipe, for the web form: {pairs (both directions), distances (A, distinct), error}."""
    from .qe import cartesian_positions, cell_vectors
    cell, cart = cell_vectors(norm["structure"]["lattice"]), cartesian_positions(norm)
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    out = []
    for n, r in enumerate((norm.get("hubbard") or {}).get("v") or []):
        if cell is None or cart is None:
            out.append({"pairs": 0, "distances": [], "error": "the cell is not known"})
            continue
        got = rule_pairs(cell, cart, labels, r)
        err = None
        if got["beyond"]:
            err = f"{got['beyond']} pair(s) beyond QE's 3x3x3 supercell: a smaller shell or cutoff"
        elif not got["pairs"]:
            err = "no pair" + (f"; the nearest is {got['nearest']:.3f} A" if got["nearest"] is not None else "")
        both = _both(cell, cart, labels, r) if got["pairs"] else set()
        out.append({"pairs": len(both), "distances": sorted({round(d, 4) for d in got["pairs"].values()}),
                    "error": err})
    return out


def read_v_table(pw_out: str) -> dict:
    """pw.x's neighbour table: {(i, j): (distance in A, [V stan-stan, stan-bac, bac-bac, bac-stan] in eV)}, the
    on-site rows (i == j) left out."""
    out = {}
    for m in re.finditer(r"^\s*(\d+)\s+(\d+)\s+([0-9.]+)\s+V\s*=\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)",
                         pw_out, re.M):
        i, j = int(m.group(1)), int(m.group(2))
        if i != j:
            out[(i, j)] = (float(m.group(3)) * BOHR, [float(m.group(k)) for k in range(4, 8)])
    return out


def compare_with_run(norm: Mapping, pw_out: str, tol_ev: float = 1e-3) -> list:
    """The run's own V table against the pairs written: messages for pairs missing in the run, extra pairs with a
    non-zero V (QE adds pairs it maps by symmetry - the same V at the same distance is fine) and different values."""
    want = {(i, j): (v, d) for _, _, i, j, v, d in v_pairs(norm)}
    got = read_v_table(pw_out)
    msgs = []
    for k, (v, d) in want.items():
        if k not in got:
            msgs.append(f"V pair {k[0]}-{k[1]} ({d:.3f} A) is not in pw.x's table")
        elif abs(got[k][1][0] - v) > tol_ev:
            msgs.append(f"V pair {k[0]}-{k[1]}: pw.x has {got[k][1][0]} eV, the recipe {v} eV")
    known = [d for v, d in want.values()]
    for k, (d, vs) in got.items():
        if k not in want and abs(vs[0]) > tol_ev and not any(abs(d - x) < 0.05 for x in known):
            msgs.append(f"pw.x has a V pair {k[0]}-{k[1]} ({d:.3f} A, {vs[0]} eV) that the recipe did not write")
    return msgs


def rules_from_lines(lines, labels, cell, cart) -> tuple:
    """V lines read from a pw.x input -> (rules, warnings): the lines grouped by manifold pair and value, each group
    written as the shell it is when it is exactly one (both directions), else a cutoff rule at its largest distance."""
    groups: dict = {}
    for mi, mj, i, j, v in lines:
        groups.setdefault((mi, mj, v), set()).add((i, j))
    rules, notes, done = [], [], set()
    for (mi, mj, v), got in groups.items():
        if (mj, mi, v) in done:
            continue
        both = got | groups.get((mj, mi, v), set())
        found = None
        for k in range(1, 7):
            rule = {"pair": [mi, mj], "shell": k, "value": v}
            one = set(rule_pairs(cell, cart, labels, rule)["pairs"])
            if both == _both(cell, cart, labels, rule) or got == one:
                found = rule
                break
        if found is None:
            order = supercell_order(len(labels))
            sc = _cart(cell, cart, order)
            dmax = max(float(np.linalg.norm(sc[j - 1] - cart[i - 1])) for i, j in got)
            found = {"pair": [mi, mj], "cutoff": round(dmax + 0.01, 3), "value": v}
            notes.append(f"V {mi} {mj} {v}: the pairs are not one shell; read as every pair within {found['cutoff']} A")
        rules.append(found)
        done.add((mi, mj, v))
    return rules, notes


def _both(cell, cart, labels, rule) -> set:
    nat = len(labels)
    got = rule_pairs(cell, cart, labels, rule)["pairs"]
    out = set(got)
    out |= {_reverse(i, j, nat) for i, j in got}
    return out
