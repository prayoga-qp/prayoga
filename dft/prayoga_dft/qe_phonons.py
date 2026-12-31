# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons of a recipe by density-functional perturbation theory (P3, claude/dft-phonons-plan.md): the recipe's
optional ``phonons`` block, what Quantum ESPRESSO 7.5's ph.x cannot do (refused with the reason), the inputs of ph.x,
q2r.x and matdyn.x, and the size of the job (q-points after symmetry, perturbations, parts).

    phonons:
      method: dfpt                 # dfpt (ph.x) or finite_displacement (phonopy, P4: prayoga_dft.qe_phonopy)
      qmesh: [4, 4, 4]             # or qspacing: 0.5 (1/Angstrom, as kspacing; the default)
      tr2_ph: 1.0e-14              # ph.x's threshold (1e-16 for polar crystals and soft modes)
      asr: crystal                 # q2r / matdyn acoustic sum rule: no | simple | crystal | one-dim | zero-dim
      dielectric: auto             # epsilon_inf and Born charges: auto (with fixed occupations) | true | false
      path: bands                  # the dispersion along the recipe's band path, or its own list of points
      dos: {mesh: [20, 20, 20], deltaE: 1.0}     # optional phonon DOS (cm-1 bins)
      alpha_mix: 0.7               # optional, ph.x's mixing

What ph.x 7.5 refuses was read from its source (PHonon/PH/phq_readin.f90, tag qe-7.5): hybrid and meta-GGA
functionals, Tkatchenko-Scheffler, DFT+U with a projector other than 'atomic' or with V (lda_plus_u_kind 2), DFT+U
with non-collinear magnetism, PAW with non-collinear magnetism, an electric field (epsilon, Z*) for metals or with
non-collinear magnetism, real-space augmentation (tqr), two Fermi energies with smearing; external fields and
non-periodic boundary conditions are not implemented. DFT-D3 is refused until it is checked on the QE worker against
finite displacements (decision D8, 20 Dec 2026).
"""
from __future__ import annotations

import math
from typing import Mapping, Optional

QSPACING = 0.5                    # 1/Angstrom (with the 2 pi): the default q-mesh (decision D3)
TR2_PH = 1e-14
ASR = ("no", "simple", "crystal", "one-dim", "zero-dim")
METHODS = ("dfpt", "finite_displacement")
COMMON_FIELDS = ("method", "path", "dos")
DFPT_FIELDS = ("qmesh", "qspacing", "tr2_ph", "asr", "dielectric", "alpha_mix")
FD_FIELDS = ("supercell", "supercell_min_length", "displacement", "nac")
CONV_THR_MAX = 1e-12              # an SCF for phonons: conv_thr at most this (or tr2_ph x 100 if that is larger)
RELAX_FORCES_MAX = 1e-4           # Ry/bohr: a relaxation looser than this leaves soft / imaginary modes
DOS_DELTAE = 1.0                  # cm-1
META_GGA = ("scan", "r2scan", "rscan", "tpss", "m06l", "mbj", "revtpss", "r2scan01", "scan0")
D3 = ("dft-d3", "d3", "grimme-d3", "dft-d3bj")
TS = ("ts", "ts-vdw", "tkatchenko-scheffler", "mbd", "many-body dispersion", "mbd_vdw")
PH_INPUT, Q2R_INPUT, MATDYN_PATH_INPUT, MATDYN_DOS_INPUT = "ph.in", "q2r.in", "matdyn.in", "matdyn_dos.in"
# ph.x's run-time model: sum over the irreducible q of k-points(q) x modes(q) (q_work: the SCF mesh reduced by the
# small group of q, k and k+q), each costing PH_WORK_FACTOR x the SCF's work per k-point (estimate_size work_scf /
# kpoints_scf_irr), on the run-time model's scale (TIME_PER_WORK_S, n^-TIME_PARALLEL_EXP; no fixed start-up time).
# A flat cost per perturbation could not fit both Si runs (2.1 s and 6.2 s per perturbation): the k-points per q
# change with q's symmetry (56 at Gamma, 252 to 1452 elsewhere, as q_work counts them and ph.out lists them).
# Fitted (least squares through zero) to the stack's Si (21 Dec 2026; dft-si: 30 / 240 Ry, 11^3 SCF mesh, smearing, 4
# processes): q 2x2x2 37.6 s (3600 k-point-modes; the model: 41 s), q 4x4x4 296.6 s (25 680; the model: 296 s) - against
# the SCF work the Check itself estimates with the library's files (the SCF's bands = the occupied ones, 4 for Si; the
# first fit, 0.2545, had used a recipe without files - 8 bands - and the Check came out 2x low). MgO and Fe to follow
# (plan P3, part 5).
PH_WORK_FACTOR = 0.5643


def normalize(raw, out) -> Optional[dict]:
    """The phonons block normalised (None when absent or false); problems of form go to ``out`` (qe._Collector)."""
    if raw in (None, False):
        return None
    if raw is True:
        raw = {}
    if not isinstance(raw, Mapping):
        out.err("phonons.format", "phonons", "phonons is {method: dfpt, qmesh: [n1, n2, n3] or qspacing: 1/Angstrom, "
                "tr2_ph, asr, dielectric, path, dos} (or true for the defaults)")
        return None
    method = str(raw.get("method", "dfpt")).lower()
    if method not in METHODS:
        out.err("phonons.method", "phonons.method", f"method {method!r}: dfpt (or finite_displacement)")
        method = "dfpt"
    own = FD_FIELDS if method == "finite_displacement" else DFPT_FIELDS
    for k in raw:
        if k in own or k in COMMON_FIELDS:
            continue
        if k in DFPT_FIELDS or k in FD_FIELDS:
            other = "dfpt" if k in DFPT_FIELDS else "finite_displacement"
            out.err("phonons.method_field", f"phonons.{k}", f"{k} is for method {other}, not {method}")
        else:
            out.err("phonons.unknown_field", f"phonons.{k}", f"unknown field {k!r} ({', '.join(COMMON_FIELDS + own)})")
    if method == "finite_displacement":
        from . import qe_phonopy as FD
        fd = FD.normalize(raw, out)
        return {"method": method, "qmesh": None, "qspacing": None, "tr2_ph": None, "asr": None, "dielectric": False,
                "path": _path(raw, out), "dos": _dos(raw, out), "alpha_mix": None, **fd}
    qmesh = raw.get("qmesh")
    if qmesh is not None:
        if (not isinstance(qmesh, (list, tuple)) or len(qmesh) != 3
                or not all(isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 32 for x in qmesh)):
            out.err("phonons.qmesh", "phonons.qmesh", "qmesh is three whole numbers from 1 to 32, e.g. [4, 4, 4]")
            qmesh = None
        else:
            qmesh = [int(x) for x in qmesh]
        if raw.get("qspacing") is not None:
            out.err("phonons.qmesh", "phonons.qspacing", "give qmesh or qspacing, not both")
    qs = raw.get("qspacing", QSPACING if qmesh is None else None)
    if qs is not None and (not isinstance(qs, (int, float)) or isinstance(qs, bool) or not 0.05 <= float(qs) <= 5):
        out.err("phonons.qspacing", "phonons.qspacing", "qspacing is a spacing in 1/Angstrom from 0.05 to 5 (0.5 by default)")
        qs = None
    tr2 = raw.get("tr2_ph", TR2_PH)
    if not isinstance(tr2, (int, float)) or isinstance(tr2, bool) or not 0 < float(tr2) <= 1e-8:
        out.err("phonons.tr2_ph", "phonons.tr2_ph", "tr2_ph is ph.x's threshold, above 0 and at most 1e-8 (1e-14 by default, "
                "1e-16 for polar crystals and soft modes)")
        tr2 = TR2_PH
    asr = str(raw.get("asr", "crystal")).lower()
    if asr not in ASR:
        out.err("phonons.asr", "phonons.asr", f"asr {asr!r}: one of {', '.join(ASR)}")
    diel = raw.get("dielectric", "auto")
    if diel not in ("auto", True, False):
        out.err("phonons.dielectric", "phonons.dielectric", "dielectric is auto, true or false (epsilon_inf and Born charges)")
        diel = "auto"
    alpha = raw.get("alpha_mix")
    if alpha is not None and (not isinstance(alpha, (int, float)) or not 0 < float(alpha) <= 1):
        out.err("phonons.alpha_mix", "phonons.alpha_mix", "alpha_mix is ph.x's mixing, above 0 and at most 1")
        alpha = None
    return {"method": method, "qmesh": qmesh, "qspacing": float(qs) if qs is not None else None, "tr2_ph": float(tr2),
            "asr": asr, "dielectric": diel, "path": _path(raw, out), "dos": _dos(raw, out),
            "alpha_mix": float(alpha) if alpha is not None else None}


def _path(raw: Mapping, out):
    path = raw.get("path", "bands")
    if path != "bands":
        ok = isinstance(path, list) and len(path) >= 2 and all(
            isinstance(p, (list, tuple)) and len(p) in (4, 5) and all(isinstance(x, (int, float)) for x in p[:4]) for p in path)
        if not ok:
            out.err("phonons.path", "phonons.path", "path is 'bands' (the recipe's band path) or a list of points "
                    "[k1, k2, k3, n, label] in crystal coordinates (two or more)")
            path = "bands"
    return path


def _dos(raw: Mapping, out):
    dos = raw.get("dos", True)                  # on by default (the dispersion with its DOS); false switches it off
    if dos not in (None, False):
        if dos is True:
            dos = {}
        mesh = dos.get("mesh", "auto") if isinstance(dos, Mapping) else None
        if mesh == "auto":                         # DOS_MESH per periodic axis, 1 along vacuum (dos_mesh, at render)
            mesh = None
        de = dos.get("deltaE", DOS_DELTAE) if isinstance(dos, Mapping) else None
        if ((mesh is not None and (not isinstance(mesh, (list, tuple)) or len(mesh) != 3
                                   or not all(isinstance(x, int) and 1 <= x <= 200 for x in mesh)))
                or not isinstance(de, (int, float)) or not 0 < float(de) <= 100):
            out.err("phonons.dos", "phonons.dos", "dos is {mesh: [n1, n2, n3] (1-200) or 'auto', deltaE: cm-1}, true "
                    "(the default) or false")
            dos = None
        else:
            dos = {"mesh": [int(x) for x in mesh] if mesh is not None else None, "deltaE": float(de)}
    else:
        dos = None
    return dos


DOS_MESH = 20                                   # the phonon DOS's default q-mesh per periodic axis (matdyn.x)


def dos_mesh(norm: Mapping) -> list:
    """The phonon DOS's mesh: the recipe's, or DOS_MESH along each periodic axis and 1 along vacuum."""
    from . import qe as Q
    d = (norm.get("phonons") or {}).get("dos") or {}
    if d.get("mesh"):
        return list(d["mesh"])
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    vac = set(Q.vacuum_axes(cell, cart)) if cell is not None and cart is not None else set()
    return [1 if i in vac else DOS_MESH for i in range(3)]


def qmesh_of(norm: Mapping) -> Optional[list]:
    """The q-mesh: the recipe's, or from qspacing as the SCF k-mesh is from kspacing (no points along vacuum)."""
    from . import qe as Q
    ph = norm.get("phonons") or {}
    if ph.get("qmesh"):
        return list(ph["qmesh"])
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    if cell is None or cart is None:
        return None
    return Q.auto_kmesh(cell, ph.get("qspacing") or QSPACING, Q.vacuum_axes(cell, cart))


def _magnetic_noncollinear(norm: Mapping) -> bool:
    if norm.get("spin") not in ("noncollinear", "soc"):
        return False
    return any(abs(float(s.get("starting_magnetization") or 0)) > 0 for s in norm.get("species") or [])


def _paw(norm: Mapping, pseudos) -> list:
    """The species whose pseudopotential is PAW (when the library says)."""
    from . import qe as Q
    if pseudos is None:
        return []
    out = []
    for s in norm.get("species") or []:
        try:
            info = Q._pseudo_lookup(pseudos, s["pseudo"])
        except Exception:  # noqa: BLE001  (not in the library: the pseudopotential checks say so)
            info = None
        if info and str(info.get("pseudo_type") or "").upper() == "PAW":
            out.append(s["label"])
    return out


def dielectric_on(norm: Mapping) -> bool:
    """Whether ph.x computes epsilon_inf and the Born charges: dielectric true, or auto with fixed occupations (an
    insulator) and no non-collinear magnetism."""
    ph = norm.get("phonons") or {}
    d = ph.get("dielectric", "auto")
    if d == "auto":
        return norm["occupations"]["kind"] == "fixed" and not _magnetic_noncollinear(norm)
    return bool(d)


def check(norm: Mapping, out, pseudos=None, natx: Optional[int] = None) -> None:
    """What ph.x 7.5 cannot do (errors, each with the reason and what to do instead), and what makes poor phonons
    (warnings); the q-mesh and the job's size as notes. ``natx``: the QE build's most atoms with a HUBBARD card
    (finite displacements' supercells; qe.hubbard_max_atoms)."""
    ph = norm.get("phonons")
    if not ph:
        return
    instead = "use method finite_displacement (phonopy, P4)"
    if ph["method"] == "finite_displacement":
        from . import qe_phonopy as FD
        FD.check(norm, out, pseudos, natx=natx)
        return
    ex = norm.get("extra") or {}
    system, control, electrons = ex.get("system") or {}, ex.get("control") or {}, ex.get("electrons") or {}
    dft = str(system.get("input_dft", "")).lower().replace(" ", "")
    from . import qe as Q
    if dft and any(h in dft for h in Q.HYBRID_FUNCTIONALS):
        out.err("phonons.hybrid", "extra.system.input_dft", f"{dft}: ph.x 7.5 has no hybrid functionals - {instead}")
    funcs = [dft] + [str(_info(pseudos, s).get("functional") or "").lower() for s in norm.get("species") or []]
    if any(m in f.replace("-", "").replace(" ", "") for f in funcs for m in META_GGA):
        out.err("phonons.meta_gga", "species", f"a meta-GGA functional (SCAN, TPSS, ...): ph.x 7.5 has none - {instead}")
    vdw = str(system.get("vdw_corr", "")).lower()
    if vdw in TS:
        out.err("phonons.vdw_ts", "extra.system.vdw_corr", f"vdw_corr {vdw}: ph.x 7.5 has no Tkatchenko-Scheffler - {instead}")
    if vdw in D3:
        out.err("phonons.vdw_d3", "extra.system.vdw_corr", f"vdw_corr {vdw}: DFT-D3 phonons are not allowed in this version "
                "until checked against finite displacements - DFT-D2 (vdw_corr dft-d) or a vdW-DF functional work")
    hub = norm.get("hubbard")
    if hub:
        if hub.get("v"):
            out.err("phonons.hubbard_v", "hubbard.v", f"DFT+U+V: ph.x 7.5 has no Hubbard V (DFPT+U only) - {instead}")
        if hub.get("projector") != "atomic":
            out.err("phonons.hubbard_projector", "hubbard.projector", f"projector {hub.get('projector')}: ph.x 7.5 takes only "
                    f"the atomic projector for DFPT+U - {instead}, or projector atomic (a different U: values depend on the "
                    "projector)")
        if _magnetic_noncollinear(norm):
            out.err("phonons.hubbard_noncollinear", "hubbard", f"DFT+U with non-collinear magnetism: not in ph.x 7.5 - {instead}")
    if _magnetic_noncollinear(norm):
        paw = _paw(norm, pseudos)
        if paw:
            out.err("phonons.paw_noncollinear", "species", f"PAW ({', '.join(paw)}) with non-collinear magnetism: not in ph.x "
                    f"7.5 - norm-conserving or ultrasoft files, or {instead}")
        if ph["dielectric"] is True:
            out.err("phonons.dielectric", "phonons.dielectric", "epsilon_inf and Born charges with non-collinear magnetism: "
                    "not in ph.x 7.5 (dielectric: false)")
    if ph["dielectric"] is True and norm["occupations"]["kind"] != "fixed":
        out.err("phonons.dielectric", "phonons.dielectric", "epsilon_inf and Born charges need an insulator with fixed "
                "occupations (ph.x: no electric field with metals) - occupations fixed, or dielectric: auto / false")
    if electrons.get("tqr"):
        out.err("phonons.tqr", "extra.electrons.tqr", "ph.x 7.5 has no real-space augmentation (tqr): remove it")
    if "tot_magnetization" in system and norm["occupations"]["kind"] == "smearing":
        out.err("phonons.two_fermi", "extra.system.tot_magnetization", "a fixed total magnetization with smearing (two Fermi "
                "energies): not in ph.x 7.5 for metals")
    if any(control.get(k) for k in ("tefield", "dipfield", "gate", "lelfield")) or system.get("gate"):
        out.err("phonons.field", "extra.control", "an external electric field, dipole correction or gate: not implemented "
                "in ph.x 7.5")
    iso = str(system.get("assume_isolated", "")).lower()
    if iso and iso not in ("2d", "none"):
        out.err("phonons.isolated", "extra.system.assume_isolated", f"assume_isolated {iso}: ph.x 7.5 has only the 2D "
                "Coulomb cut-off (assume_isolated 2D) for non-periodic directions")
    conv = norm["scf"].get("conv_thr") or norm["electrons"]["conv_thr"]
    want = max(CONV_THR_MAX, ph["tr2_ph"] * 100)
    if conv and conv > want:
        out.warn("phonons.conv_thr", "electrons.conv_thr", f"conv_thr {conv:g} Ry is loose for phonons: {want:g} Ry or "
                 "tighter (the Relaxation tab's Phonon-grade preset; a kept SCF can be continued at it)")
    rel = norm.get("relax")
    if rel and rel["forc_conv_thr"] > RELAX_FORCES_MAX:
        out.warn("phonons.relax", "relax.forc_conv_thr", f"forc_conv_thr {rel['forc_conv_thr']:g} Ry/bohr: phonons want the "
                 f"structure at its minimum ({RELAX_FORCES_MAX:g} or tighter; Phonon-grade 1e-5), or soft and imaginary "
                 "modes appear")
    if not rel:
        out.note("phonons.structure", "phonons", "the structure is used as given: relax it first (Phonon-grade) or start "
                 "from a relaxed run, or soft and imaginary modes may appear")
    q = qmesh_of(norm)
    if q:
        src = "" if ph.get("qmesh") else f" (from qspacing {ph['qspacing']:g} 1/Angstrom)"
        est = estimate(norm, pseudos)
        out.note("phonons.qmesh", "phonons", f"q-mesh {q[0]} x {q[1]} x {q[2]}{src}: {est['q_irreducible']} q-point(s) after "
                 f"symmetry, at most {est['perturbations']} perturbations"
                 + ("; epsilon_inf and Born charges at Gamma" if dielectric_on(norm) else ""))


def _info(pseudos, s) -> dict:
    from . import qe as Q
    if pseudos is None:
        return {}
    try:
        return Q._pseudo_lookup(pseudos, s["pseudo"]) or {}
    except Exception:  # noqa: BLE001
        return {}


def estimate(norm: Mapping, pseudos=None) -> dict:
    """The phonon part's size: the q-mesh, its points after symmetry (as ph.x counts them, time reversal included), the
    perturbations (at most 3 x atoms per q-point, + 3 electric-field ones at Gamma with dielectric) and a rough time
    on one process from the recipe's SCF work (PERTURBATION_FACTOR, to be calibrated)."""
    from . import qe as Q
    q = qmesh_of(norm)
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    nat = len(norm["structure"]["atoms"])
    nq = Q.irreducible_kpoints(norm, cell, q, [0, 0, 0]) if q and cell is not None else None
    pert = (nq or 0) * 3 * nat + (3 if dielectric_on(norm) else 0)
    return {"qmesh": q, "q_irreducible": nq, "atoms": nat, "perturbations": pert, "dielectric": dielectric_on(norm)}


# ph.x on a magnet against the model's time (stack, 21-22 Dec 2026; m the SCF's absolute magnetisation per magnetic
# atom; CG steps per k-point, mode and iteration / iterations per irreducible mode, averaged over ph.out; real / model):
#     Cu  m 0     8.4 / 6.0   0.69
#     Ni  m 0.75  12.4 / 6.4  0.95
#     Co  m 1.84  13.7 / 8.6  1.06   (hcp, 4 q-points: ph.x 2149 s)
#     Fe  m 2.32  17.1 / 9.2  1.75   (bcc, 8 q-points: 4812 s)
# The linear response's work grows with the moment, but the model already runs long for metals (Cu 0.69), so only the
# large moment needs a factor: MAGNET_FACTOR from MAGNET_MOMENT up (the 1 + 0.14 m^2 fit gave Co 1.47, 39 % long).
# It rests on one large-moment case, bcc Fe. Without a finished SCF of the structure the factor is applied (an upper
# bound). (Not the bands: ph.x's "occupied" bands average 8.3 per k-point for Fe's 8.)
MAGNET_FACTOR = 1.75
MAGNET_MOMENT = 2.0                # Bohr magnetons per magnetic atom (absolute magnetisation)


def magnetic(norm: Mapping) -> bool:
    """A spin-polarised run with a moment to start from: collinear or noncollinear spin with a starting moment."""
    return (norm.get("spin") or "none") in ("collinear", "noncollinear") and magnetic_atoms(norm) > 0


def magnetic_atoms(norm: Mapping) -> int:
    """The atoms whose species starts with a moment (starting_magnetization not 0)."""
    mag = {s["label"] for s in norm.get("species") or [] if s.get("starting_magnetization")}
    return sum(1 for a in norm["structure"]["atoms"] if a["species"] in mag)


def time_factor(norm: Mapping, evidence: Optional[Mapping] = None) -> dict:
    """ph.x's time against the model's: {"factor", "moment", "source", "note"} - MAGNET_FACTOR for a moment of
    MAGNET_MOMENT or more per magnetic atom (``evidence``: a finished SCF of the same structure, {"moment", "run",
    "name"}, server.products.dft.magnetic_evidence), and for a magnet without one (an upper bound); 1 otherwise."""
    if not magnetic(norm):
        return {"factor": 1.0, "moment": None, "source": None, "note": None}
    if evidence and evidence.get("moment") is not None:
        m = abs(float(evidence["moment"]))
        who = f"run {evidence['name']}" if evidence.get("name") else "an earlier run"
        if m < MAGNET_MOMENT:
            return {"factor": 1.0, "moment": round(m, 3), "source": "earlier run", "run": evidence.get("run"),
                    "note": None}
        return {"factor": MAGNET_FACTOR, "moment": round(m, 3), "source": "earlier run", "run": evidence.get("run"),
                "note": f"ph.x's time x{MAGNET_FACTOR:g} for a moment of {m:.2f} Bohr magnetons per magnetic atom "
                        f"({who}'s SCF; {MAGNET_MOMENT:g} or more)"}
    return {"factor": MAGNET_FACTOR, "moment": None, "source": "upper bound",
            "note": f"ph.x's time x{MAGNET_FACTOR:g} for a magnet: an upper bound until a finished SCF of this structure "
                    f"in the project gives its moment (the factor is for {MAGNET_MOMENT:g} Bohr magnetons per atom or "
                    "more)"}


def same_structure(a: Mapping, b: Mapping, tol: float = 0.02) -> bool:
    """Two normalized recipes with the same crystal, for an earlier SCF's moment: the same atoms in the same
    order (elements), spin kind, starting magnetisations' signs and Hubbard U; lattice vector lengths and angles within
    ``tol`` (2 %: a relaxed cell against the experimental one); fractional positions within 0.02 (periodic)."""
    import math
    from . import qe as Q
    sa, sb = a.get("structure") or {}, b.get("structure") or {}
    at_a, at_b = sa.get("atoms") or [], sb.get("atoms") or []
    if len(at_a) != len(at_b) or not at_a:
        return False
    el = lambda n: {sp["label"]: sp.get("element") or sp["label"] for sp in n.get("species") or []}
    ea, eb = el(a), el(b)
    if [ea.get(x["species"], x["species"]) for x in at_a] != [eb.get(x["species"], x["species"]) for x in at_b]:
        return False
    if (a.get("spin") or "none") != (b.get("spin") or "none"):
        return False

    def mags(n):
        e = el(n)
        return sorted((e.get(sp["label"], sp["label"]), int(math.copysign(1, sp["starting_magnetization"]))
                       if sp.get("starting_magnetization") else 0) for sp in n.get("species") or [])
    if (a.get("spin") or "none") != "none" and mags(a) != mags(b):
        return False
    if (a.get("hubbard") or None) != (b.get("hubbard") or None):
        return False
    ca, cb = Q.cell_vectors(sa["lattice"]), Q.cell_vectors(sb["lattice"])
    if ca is None or cb is None:
        return False

    def geom(c):
        ln = [math.sqrt(sum(x * x for x in v)) for v in c]
        ang = [math.degrees(math.acos(max(-1.0, min(1.0, sum(c[i][k] * c[j][k] for k in range(3)) / (ln[i] * ln[j])))))
               for i, j in ((1, 2), (0, 2), (0, 1))]
        return ln, ang
    (la, aa), (lb, ab) = geom(ca), geom(cb)
    if any(abs(x - y) > tol * y for x, y in zip(la, lb)) or any(abs(x - y) > tol * y for x, y in zip(aa, ab)):
        return False
    import numpy as np
    pa, pb = Q.cartesian_positions(a), Q.cartesian_positions(b)
    if pa is None or pb is None:
        return False
    fa, fb = pa @ np.linalg.inv(np.asarray(ca)), pb @ np.linalg.inv(np.asarray(cb))
    for p, r in zip(fa.tolist(), fb.tolist()):
        if any(abs((x - y + 0.5) % 1.0 - 0.5) > 0.02 for x, y in zip(p, r)):
            return False
    return True


def seconds_per_q(norm: Mapping, recipe, pseudos=None, nprocs: int = 1, evidence: Optional[Mapping] = None
                  ) -> Optional[list]:
    """Rough seconds of ph.x at each irreducible q (q_work's order) on ``nprocs`` processes: k-points(q) x modes(q) x
    PH_WORK_FACTOR x the SCF's work per k-point (x time_factor for a magnet, with ``evidence``)."""
    from . import qe as Q
    qw = q_work(norm)
    size = Q.estimate_size(recipe, pseudos)
    w, nk = size.get("work_scf"), size.get("kpoints_scf_irr")
    if not qw or not w or not nk:
        return None
    scale = Q.TIME_PER_WORK_S / max(1, int(nprocs)) ** Q.TIME_PARALLEL_EXP * time_factor(norm, evidence)["factor"]
    return [PH_WORK_FACTOR * x["k_points"] * x["modes"] * (w / nk) * scale for x in qw]


# q2r.x and matdyn.x after ph.x (serial; stack, 21 Dec 2026, Si): q2r.x and matdyn.x along the path 1.5 s each, the
# phonon DOS 6.5 s on a 20^3 mesh with 6 modes - POST_S plus DOS_S_PER_POINT_MODE x mesh points x modes.
POST_S = 3.0
DOS_S_PER_POINT_MODE = 6.5 / (20 ** 3 * 6)


def post_seconds(norm: Mapping) -> float:
    """Rough seconds of q2r.x and matdyn.x (the path, and the DOS when asked for) after ph.x."""
    out = POST_S
    if (norm.get("phonons") or {}).get("dos"):
        m = dos_mesh(norm)
        out += DOS_S_PER_POINT_MODE * m[0] * m[1] * m[2] * 3 * len(norm["structure"]["atoms"])
    return out


def seconds(norm: Mapping, recipe, pseudos=None, nprocs: int = 1, evidence: Optional[Mapping] = None
            ) -> Optional[float]:
    """Rough seconds of ph.x on the whole q-mesh (seconds_per_q summed)."""
    per = seconds_per_q(norm, recipe, pseudos, nprocs, evidence)
    return sum(per) if per else None


def _f(x: float) -> str:
    from . import qe as Q
    return Q._fortran(float(x))


def render(norm: Mapping, *, prefix: str, outdir: str, start_q: Optional[int] = None, last_q: Optional[int] = None,
           max_seconds: Optional[float] = None, recover: bool = False) -> dict:
    """{file name: text}: ph.in (the whole q-mesh, or the q-points start_q..last_q of a part of the job), q2r.in,
    matdyn.in (the dispersion along the path) and matdyn_dos.in (with dos)."""
    ph = norm["phonons"]
    q = qmesh_of(norm)
    fildyn, flfrc = f"{prefix}.dyn", f"{prefix}.fc"
    lines = [f"  prefix = '{prefix}'", f"  outdir = '{outdir}'", f"  fildyn = '{fildyn}'", f"  tr2_ph = {_f(ph['tr2_ph'])}",
             "  ldisp = .true.", f"  nq1 = {q[0]}", f"  nq2 = {q[1]}", f"  nq3 = {q[2]}"]
    if dielectric_on(norm):
        lines += ["  epsil = .true.", "  zeu = .true."]
    if ph.get("alpha_mix"):
        lines.append(f"  alpha_mix(1) = {_f(ph['alpha_mix'])}")
    if start_q:
        lines.append(f"  start_q = {int(start_q)}")
    if last_q:
        lines.append(f"  last_q = {int(last_q)}")
    if max_seconds:
        lines.append(f"  max_seconds = {_f(max_seconds)}")
    if recover:
        lines.append("  recover = .true.")
    out = {PH_INPUT: f"phonons of {norm['name']}\n&INPUTPH\n" + "\n".join(lines) + "\n/\n",
           Q2R_INPUT: f"&INPUT\n  fildyn = '{fildyn}'\n  zasr = '{ph['asr']}'\n  flfrc = '{flfrc}'\n/\n"}
    pts, crystal = path_points(norm)
    body = [f"  asr = '{ph['asr']}'", f"  flfrc = '{flfrc}'", f"  flfrq = '{prefix}.freq'", "  q_in_band_form = .true."]
    if crystal:
        body.append("  q_in_cryst_coord = .true.")
    out[MATDYN_PATH_INPUT] = ("&INPUT\n" + "\n".join(body) + "\n/\n" + f"{len(pts)}\n"
                              + "".join(f"  {p[0]:.10f} {p[1]:.10f} {p[2]:.10f} {int(p[3])}\n" for p in pts))
    if ph.get("dos"):
        m = dos_mesh(norm)
        out[MATDYN_DOS_INPUT] = (f"&INPUT\n  asr = '{ph['asr']}'\n  flfrc = '{flfrc}'\n  dos = .true.\n  fldos = '{prefix}.phdos'\n"
                                 f"  nk1 = {m[0]}\n  nk2 = {m[1]}\n  nk3 = {m[2]}\n  deltaE = {_f(ph['dos']['deltaE'])}\n/\n")
    return out


def path_points(norm: Mapping) -> tuple:
    """([k1, k2, k3, n, label] ..., in crystal coordinates?) of the dispersion: the phonons block's own path, or the
    recipe's band path (crystal_b; tpiba_b points stay in 2 pi / alat)."""
    ph = norm["phonons"]
    if ph["path"] != "bands":
        return [list(p) + ([""] if len(p) == 4 else []) for p in ph["path"]], True
    path = norm["bands"]["path"]
    pts = [[*p["k"], p["n"], p.get("label", "")] if isinstance(p, Mapping) else list(p) for p in path["points"]]
    return pts, (path.get("units") or "crystal_b") == "crystal_b"


def parts(nq: int, seconds_per_q, budget_s: float) -> Optional[list]:
    """The job split into parts of whole q-points (decision D2): [(start_q, last_q), ...] with each part's estimated
    time within ``budget_s``; None when a single q-point does not fit (refused at Check). ``seconds_per_q``: one time
    for every q, or a list (one per q, in ph.x's order): consecutive q-points then fill each part in turn."""
    if not nq:
        return None
    if isinstance(seconds_per_q, (list, tuple)):
        if len(seconds_per_q) != nq or max(seconds_per_q) > budget_s:
            return None if seconds_per_q and max(seconds_per_q) > budget_s else [(1, nq)]
        out, start, acc = [], 1, 0.0
        for i, t in enumerate(seconds_per_q, 1):
            if acc + t > budget_s and i > start:
                out.append((start, i - 1))
                start, acc = i, 0.0
            acc += t
        out.append((start, nq))
        return out
    if not seconds_per_q or seconds_per_q <= 0:
        return [(1, nq)]
    per = int(budget_s // seconds_per_q)
    if per < 1:
        return None
    n = math.ceil(nq / per)
    size = math.ceil(nq / n)
    return [(i + 1, min(nq, i + size)) for i in range(0, nq, size)]


# ================================================================================================ results (part 2)
RESULT_FILE = "qe_phonons.json"           # the phonons of a run: dispersion, DOS, Gamma, epsilon, Z*
DYN_ZIP = "qe_ph_dyn.zip"                 # ph.x's dynamical matrices (and q2r.x's force constants when made)
FORMAT_RESULT = "prayoga-qe-phonons"
IMAGINARY_CM1 = -10.0                     # a mode below this away from Gamma: an instability or a structure not at
                                          # its minimum (warned)
_NUM = r"[-+]?\d+\.?\d*(?:[eEdD][-+]?\d+)?"


def _floats(line: str) -> list:
    import re
    return [float(x.replace("D", "E").replace("d", "e")) for x in re.findall(_NUM, line)]


def read_gamma(dyn_text: str) -> dict:
    """From ph.x's dynamical-matrix file at Gamma (fildyn1): the frequencies (cm-1, as ph.x prints them: without the
    long-range LO-TO part), the dielectric tensor and the Born effective charges (per atom, 3 x 3) when computed."""
    import re
    lines = dyn_text.splitlines()
    freqs = [float(m.group(2)) for m in re.finditer(r"freq\s*\(\s*\d+\)\s*=\s*(" + _NUM + r")\s*\[THz\]\s*=\s*(" + _NUM
                                                   + r")\s*\[cm-1\]", dyn_text)]
    eps, born = None, []
    for i, ln in enumerate(lines):
        if "Dielectric Tensor" in ln:
            rows = [_floats(x) for x in lines[i + 1:i + 6] if len(_floats(x)) == 3][:3]
            eps = rows if len(rows) == 3 else None
        if "Effective Charges E-U" in ln:
            j = i + 1
            while j < len(lines):
                m = re.match(r"\s*atom\s*#?\s*(\d+)", lines[j])
                if m:
                    rows = [_floats(x) for x in lines[j + 1:j + 4]]
                    if all(len(r) == 3 for r in rows):
                        born.append({"atom": int(m.group(1)), "Z": rows})
                    j += 4
                    continue
                if born and lines[j].strip() and not re.match(r"\s*atom", lines[j]):
                    break
                j += 1
    return {"frequencies_cm1": freqs, "epsilon": eps, "born": born or None}


def read_dispersion(gp_text: str, points: list) -> dict:
    """matdyn.x's <flfrq>.gp (path length, then the 3N frequencies in cm-1 per q-point) with the path's labels: the
    distance along the path, the branches (each a list over the q-points), the ticks of the labelled nodes and
    ``breaks`` - the indices where a new piece of the path starts after a jump (a node with count 1 before another, as
    K|U: no distance between the two and one label "K|U"; the curves are not joined there)."""
    rows = [_floats(ln) for ln in gp_text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    rows = [r for r in rows if len(r) >= 2]
    if not rows:
        raise ValueError("matdyn.x wrote no frequencies")
    x0 = [r[0] for r in rows]
    nb = min(len(r) for r in rows) - 1
    branches = [[r[b + 1] + 0.0 for r in rows] for b in range(nb)]          # + 0.0: matdyn's -0.0000 is 0.0
    nodes, i = [], 0
    for k, p in enumerate(points):
        nodes.append((i, str(p[4] if len(p) > 4 else ""), int(p[3])))
        i += int(p[3]) if k < len(points) - 1 else 0
    step = [x0[k + 1] - x0[k] for k in range(len(x0) - 1)]
    breaks = []
    for idx, _label, n in nodes[:-1]:                  # a jump: the segment from a node with count 1 is not walked
        if n == 1 and idx < len(step):
            step[idx] = 0.0
            breaks.append(idx + 1)
    x = [x0[0]]
    for d in step:
        x.append(x[-1] + d)
    ticks = []
    for idx, label, _n in nodes:
        if idx >= len(x):
            break
        if ticks and abs(ticks[-1]["x"] - x[idx]) < 1e-9:     # a jump: "K|U"
            if label and label != ticks[-1]["label"]:
                ticks[-1]["label"] = f"{ticks[-1]['label']}|{label}"
            continue
        ticks.append({"x": x[idx], "label": label})
    return {"x": x, "branches": branches, "ticks": ticks, "breaks": breaks}


def read_dos(dos_text: str) -> dict:
    """matdyn.x's phonon DOS file (frequency in cm-1, total DOS, then one column per atom)."""
    rows = [_floats(ln) for ln in dos_text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    rows = [r for r in rows if len(r) >= 2]
    return {"frequencies_cm1": [r[0] for r in rows], "total": [r[1] for r in rows],
            "atoms": [[r[c] for r in rows] for c in range(2, min(len(r) for r in rows))] if rows else []}


GAMMA_LABELS = ("G", "Γ", "Gamma", "\\Gamma", "GAMMA")


def _is_gamma(label) -> bool:
    return any(part in GAMMA_LABELS for part in str(label or "").split("|"))


def born_asr(born: Optional[list]) -> Optional[list]:
    """The Born charges with the charge-neutrality sum rule (sum over the atoms of Z* = 0, component by component):
    the mean subtracted from every atom, as dynmat.x / matdyn.x do. ph.x prints them without it (Si on 8^3 k-points:
    |Z*| up to 0.09 where symmetry gives 0)."""
    if not born:
        return born
    n = len(born)
    mean = [[sum(b["Z"][i][j] for b in born) / n for j in range(3)] for i in range(3)]
    return [{"atom": b["atom"], "Z": [[b["Z"][i][j] - mean[i][j] + 0.0 for j in range(3)] for i in range(3)]}
            for b in born]


def gamma_after_asr(gamma: Optional[dict], disp: dict) -> Optional[dict]:
    """Gamma with the sum rules: the Born charges with charge neutrality (born_asr; ph.x's own kept as ``born_raw``),
    and the frequencies with the acoustic sum rule: matdyn.x's at the first Gamma point of the dispersion (its
    branches, sorted). ph.x's own (dyn1, without the sum rule - Si: 3 x -14 cm-1) move to ``raw_frequencies_cm1``;
    ``frequencies_cm1`` becomes the corrected ones and ``asr_applied`` says whether they could be (no Gamma on the
    path: False, the raw values kept)."""
    if not gamma:
        return gamma
    g = dict(gamma)
    if g.get("born") and not g.get("born_raw"):        # the Born charges with the charge-neutrality sum rule too
        g["born_raw"], g["born"] = g["born"], born_asr(g["born"])
    raw = list(g.get("raw_frequencies_cm1") or g.get("frequencies_cm1") or [])
    g["raw_frequencies_cm1"] = raw
    xs, branches = disp.get("x") or [], disp.get("branches") or []
    tick = next((t for t in disp.get("ticks") or [] if _is_gamma(t.get("label"))), None)
    i = None
    if tick is not None:                         # "K|G": Gamma is the second of the two points at that distance
        at = [k for k, v in enumerate(xs) if abs(v - tick["x"]) < 1e-9]
        if at:
            i = at[0] if str(tick["label"]).split("|")[0] in GAMMA_LABELS else at[-1]
    if i is None or not branches:
        g.update(frequencies_cm1=raw, asr_applied=False)
        return g
    g.update(frequencies_cm1=sorted(b[i] + 0.0 for b in branches), asr_applied=True)    # + 0.0: no -0.0
    return g


def summarize(result: dict) -> dict:
    """The run summary's phonons line: the range, Gamma's optical frequencies, epsilon_inf (mean of the diagonal),
    imaginary modes away from Gamma."""
    disp = result.get("dispersion") or {}
    allf = [f for b in disp.get("branches") or [] for f in b]
    out = {"qmesh": result.get("qmesh"), "q_irreducible": result.get("q_irreducible"),
           "max_cm1": round(max(allf), 2) if allf else None, "min_cm1": round(min(allf), 2) if allf else None,
           "gamma_cm1": [round(f, 2) + 0.0 for f in (result.get("gamma") or {}).get("frequencies_cm1") or []],
           "gamma_raw_cm1": [round(f, 2) for f in (result.get("gamma") or {}).get("raw_frequencies_cm1") or []],
           "imaginary": result.get("imaginary")}
    eps = (result.get("gamma") or {}).get("epsilon")
    if eps:
        out["epsilon_inf"] = round(sum(eps[i][i] for i in range(3)) / 3, 4)
    return out


def imaginary_modes(disp: dict, gamma_tol: float = 1e-6) -> Optional[dict]:
    """The lowest frequency below IMAGINARY_CM1 away from Gamma (path points whose distance is not a Gamma tick):
    {min_cm1, x} or None."""
    xs, branches = disp.get("x") or [], disp.get("branches") or []
    gx = {t["x"] for t in disp.get("ticks") or [] if _is_gamma(t.get("label"))}
    worst = None
    for b in branches:
        for x, f in zip(xs, b):
            if f < IMAGINARY_CM1 and not any(abs(x - g) < gamma_tol for g in gx):
                if worst is None or f < worst["min_cm1"]:
                    worst = {"min_cm1": round(f, 2), "x": x}
    return worst


# ================================================================================================ ph.x's work per q
def _symmetry(norm: Mapping):
    """(cell, the crystal's rotations in reciprocal crystal coordinates (K = W^-T), time reversal used) or None."""
    import numpy as np
    from . import qe as Q
    cell = Q.cell_vectors(norm["structure"]["lattice"])
    cart = Q.cartesian_positions(norm)
    if cell is None or cart is None:
        return None
    frac = cart @ np.linalg.inv(cell)
    labels = [a["species"] for a in norm["structure"]["atoms"]]
    names = sorted(set(labels))
    kops = [np.round(np.linalg.inv(W).T).astype(int)
            for W in Q.crystal_rotations(cell, frac, [names.index(x) for x in labels])]
    return cell, kops, norm["spin"] != "noncollinear"


def _orbit_reps(mesh, shift, ops) -> list:
    """The indices of one point per orbit of the (shifted) mesh under ``ops`` (integer matrices acting on crystal
    coordinates), smallest index first."""
    import itertools
    import numpy as np
    mesh = np.array([int(x) for x in mesh])
    shift = np.asarray(shift, float)
    idx = np.array(list(itertools.product(*[range(n) for n in mesh])))
    k = (idx + shift) / mesh

    def index(kk):
        g = kk * mesh - shift
        gi = np.round(g).astype(int)
        on = np.all(np.abs(g - gi) < 1e-6, axis=1)
        gi %= mesh
        return np.where(on, (gi[:, 0] * mesh[1] + gi[:, 1]) * mesh[2] + gi[:, 2], -1)

    images = [index(k @ K.T) for K in ops]
    rep = np.arange(len(idx))
    for _ in range(len(ops) + 1):
        new = rep.copy()
        for img in images:
            on = img >= 0
            src = np.where(on)[0]
            np.minimum.at(new, src, rep[img[on]])
            np.minimum.at(new, img[on], rep[src])
        new = new[new]
        if np.array_equal(new, rep):
            break
        rep = new
    return sorted(set(int(r) for r in rep)), k


def q_work(norm: Mapping) -> Optional[list]:
    """ph.x's work per irreducible q-point, as ph.x counts it: [{"q": crystal coordinates, "k_points", "modes"}].
    The q-points are the q-mesh's up to the crystal's rotations and time reversal (as ph.x lists them, Gamma
    first). At Gamma ph.x uses the SCF's k-points; at any other q the SCF mesh reduced by the small group of q only
    (rotations with S q = q, no time reversal), with each k's k+q too (twice the points) - Si on an 11^3 mesh: 56 at
    Gamma, 252 to 1452 elsewhere (stack, 21 Dec 2026). "modes": 3 N (+ 3 electric fields at Gamma with dielectric)."""
    import numpy as np
    from . import qe as Q
    sym = _symmetry(norm)
    q = qmesh_of(norm)
    km = Q.scf_kmesh(norm)
    if sym is None or not q or not km:
        return None
    cell, kops, tr = sym
    qops = kops + ([-K for K in kops] if tr else [])
    reps, qpts = _orbit_reps(q, [0, 0, 0], qops)
    kshift = [0.5 if x else 0.0 for x in (norm["scf"].get("kshift") or [0, 0, 0])]
    nat = len(norm["structure"]["atoms"])
    out = []
    for r in reps:
        qq = qpts[r]
        if np.allclose(qq, 0):
            nk = Q.irreducible_kpoints(norm, cell, km)
            modes = 3 * nat + (3 if dielectric_on(norm) else 0)
        else:
            small = [K for K in kops if np.allclose(((K @ qq) - qq + 0.5) % 1.0 - 0.5, 0, atol=1e-6)]
            nk = 2 * len(_orbit_reps(km, kshift, small)[0])
            modes = 3 * nat
        out.append({"q": [round(float(x), 6) for x in qq], "k_points": int(nk), "modes": modes})
    return out
