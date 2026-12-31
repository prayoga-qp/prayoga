# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The set-up of an SKFitter fit as PRAYOGA checks it - the web form's, the server jobs' and the SKFitter recipe's
(``prayoga_sk.recipe``): the model options (``normalize_cfg``, SKFitter's workflow names: orbital_config,
n_bands_below, ...), the fit options (``fit_options``) and whether the off-path k-points are fitted
(``fits_off_path``). Moved here from the server (prayoga_server.products.skfitter), which adds the user's limits."""
from __future__ import annotations

import math
from typing import Optional

DEFAULTS = {"method": "ls", "n_starts": 8, "maxiter": 200, "popsize": 15, "refine": True, "refine_max_nfev": 300}
EXTRA_KPOINTS_DEFAULTS = {"weight": 1.0, "holdout": 0.0, "seed": 0}

# the set-up keys the web may send (the desktop's collect_cfg, and SKFitter 1.1 / 1.1.1 model options)
MAX_WINDOW_BANDS = 2000     # bands below / above E_F (a defect supercell fits hundreds);
                            # the model size limit (skfitter.max_basis) bounds the cost
CFG_KEYS = {"orbital_config", "magnetic_orbitals", "n_bands_below", "n_bands_above", "n_neighbors", "symprec", "fit_eta",
            "fixed_eta", "hopping_mode", "include_soc", "non_orthogonal", "model_states_only", "tb_nelect", "scissor",
            "onsite_mixing",
            "soc_orbitals",                                   # 1.0rc4 / 1.1: which families / subshells carry λ
            "extra_sites",                                    # 1.1: basis sites that are not atoms (vacancy orbitals)
            "site_classes", "exchange", "moment_tol", "site_moments",   # 1.1.1: magnetic site classes, Δ per class
            "stoner_orbitals",                                # 1.1.2: exchange = "stoner" for these families only
            "extra_kpoints", "spin_texture"}                  # 1.1.3: [dft.extra] weight / holdout / seed, [dft] spin



def _extra_sites(value) -> dict:
    """cfg['extra_sites'] as {label: [[f1, f2, f3], ...]} (SKFitter's normalise_extra_sites checks the labels)."""
    from skfitter import core as C
    if not value:
        return {}
    if not isinstance(value, dict):
        raise ValueError("extra sites: an object {label: [[f1, f2, f3], ...]}")
    try:
        items = C.normalise_extra_sites(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(str(exc) if "extra_sites" in str(exc) else
                         "extra sites: fractional coordinates, three numbers per site") from None
    out = {}
    for label, f in items:
        if not all(math.isfinite(x) and -2 <= x <= 2 for x in f):
            raise ValueError(f"extra site {label}: fractional coordinates between -2 and 2")
        out.setdefault(label, []).append([round(float(x), 8) for x in f])
    if sum(len(v) for v in out.values()) > 64:
        raise ValueError("extra sites: at most 64")
    return out


def normalize_cfg(cfg: dict, elements, n_sites: Optional[int] = None) -> dict:
    """A fit set-up (the desktop's ``collect_cfg`` plus SKFitter 1.1's options) from the web form, checked. Unknown
    keys are refused with their names (nothing is dropped silently). ``n_sites``: the DFT cell's atoms, to check
    site_moments when known."""
    import skfitter.workflow as J
    from skfitter import core as C
    if not isinstance(cfg, dict):
        raise ValueError("cfg must be an object")
    unknown = set(cfg) - CFG_KEYS
    if unknown:
        raise ValueError(f"unknown set-up option(s): {', '.join(sorted(unknown))}")
    SUB, FAM = J.sk_tables()
    extra = _extra_sites(cfg.get("extra_sites"))
    clash = sorted(set(extra) & set(elements))
    if clash:
        raise ValueError(f"extra sites: {', '.join(clash)} is an element of the DFT cell")
    oc = cfg.get("orbital_config") or {}
    names = set(elements) | set(extra)
    if not isinstance(oc, dict) or set(oc) - names or set(elements) - set(oc):
        raise ValueError(f"orbital_config must list orbitals for every element: {', '.join(elements)}"
                         + (f" (and the extra sites {', '.join(sorted(extra))})" if extra else ""))
    for e, subs in oc.items():
        if not isinstance(subs, list) or any(s not in SUB for s in subs):
            raise ValueError(f"unknown orbital for {e}")
    no_orb = [lab for lab in extra if not oc.get(lab)]
    if no_orb:
        raise ValueError(f"extra sites {', '.join(no_orb)}: choose their orbitals")
    mag = cfg.get("magnetic_orbitals") or {}
    if not isinstance(mag, dict) or set(mag) - set(elements):
        raise ValueError("magnetic_orbitals must be an object keyed by element")
    # a family the element has (one delta for it), or one of its symmetry subshells (its own delta, e.g. d_t2g);
    # entries that no longer fit the orbital set (orbitals unticked or regrouped) are dropped
    mag = {e: [f for f in fams if f in {FAM.get(o, o) for o in oc.get(e, [])} | set(oc.get(e, []))]
           for e, fams in mag.items() if isinstance(fams, list)}
    mag = {e: f for e, f in mag.items() if f}
    try:
        out = {"orbital_config": {e: list(v) for e, v in oc.items()}, "magnetic_orbitals": mag,
               "n_bands_below": int(cfg.get("n_bands_below", 6)), "n_bands_above": int(cfg.get("n_bands_above", 5)),
               "n_neighbors": int(cfg.get("n_neighbors", 2)), "symprec": float(cfg.get("symprec", 1e-3)),
               "fit_eta": bool(cfg.get("fit_eta", True)), "fixed_eta": float(cfg.get("fixed_eta", 2.5)),
               "hopping_mode": str(cfg.get("hopping_mode") or "decay"),
               "include_soc": bool(cfg.get("include_soc", False)),
               "non_orthogonal": bool(cfg.get("non_orthogonal", False)),
               "model_states_only": bool(cfg.get("model_states_only", False)),
               "tb_nelect": None if cfg.get("tb_nelect") in (None, "", 0) else float(cfg["tb_nelect"]),
               "scissor": float(cfg.get("scissor") or 0.0),
               # elements that get the on-site terms their site symmetry allows beyond one energy per group (or [])
               "onsite_mixing": _mixing_elements(cfg.get("onsite_mixing"), {e: v for e, v in oc.items() if e in elements})}
    except (TypeError, ValueError):
        raise ValueError("the set-up values must be numbers") from None
    if not (0 <= out["n_bands_below"] <= MAX_WINDOW_BANDS and 0 <= out["n_bands_above"] <= MAX_WINDOW_BANDS):
        raise ValueError(f"bands below / above E_F: 0 to {MAX_WINDOW_BANDS}")
    if not 1 <= out["n_neighbors"] <= 16:
        raise ValueError("neighbour shells: 1 to 16")
    if not 1e-6 <= out["symprec"] <= 0.1:
        raise ValueError("symmetry tolerance: 1e-6 to 0.1")
    if not 0.5 <= out["fixed_eta"] <= 8:
        raise ValueError("fixed η: 0.5 to 8")
    if not -5.0 <= out["scissor"] <= 5.0:
        raise ValueError("scissor: -5 to 5 eV")
    if out["hopping_mode"] not in ("decay", "shell"):
        raise ValueError("hopping integrals: 'decay' (decay law) or 'shell' (per neighbour shell)")
    # spin-orbit coupling per family / symmetry subshell (None or {}: every p, d, f family carries λ)
    soc = cfg.get("soc_orbitals")
    if soc:
        if not out["include_soc"]:
            raise ValueError("Spin-orbit orbitals are chosen but spin-orbit coupling is off.")
        if not isinstance(soc, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v)
                                                for v in soc.values()):
            raise ValueError("soc_orbitals: an object {element: [families or subshells]}")
        soc = {e: list(dict.fromkeys(v)) for e, v in soc.items() if v}
        errs = C.check_soc_orbitals(soc, out["orbital_config"], C.SKFitter.FAMILY_MAP)
        if errs:
            raise ValueError("spin-orbit orbitals: " + "; ".join(errs))
        if soc:
            out["soc_orbitals"] = soc
    if extra:
        out["extra_sites"] = extra
    # 1.1.1: site classes from the moments, exchange splitting per class (only stored when not the default)
    try:
        sc = C.normalise_site_classes(cfg.get("site_classes"))
        ex = C.normalise_exchange(cfg.get("exchange"))
    except ValueError as exc:
        raise ValueError(str(exc)) from None
    if sc != "structure":
        out["site_classes"] = sc
    if ex != "global":
        out["exchange"] = ex
    so = cfg.get("stoner_orbitals")
    if so not in (None, "", {}):
        if ex != "stoner":
            raise ValueError("Stoner orbitals are chosen but the exchange is not 'stoner'.")
        if not isinstance(so, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v)
                                               for v in so.values()):
            raise ValueError("stoner_orbitals: an object {element: [families or subshells of its magnetic orbitals]}")
        bad = [f"{e} {x}" for e, xs in so.items() for x in xs if x not in (mag.get(e) or [])]
        if bad:
            raise ValueError("Stoner orbitals must be magnetic orbitals: " + ", ".join(bad))
        so = {e: list(dict.fromkeys(v)) for e, v in so.items() if v}
        if so:
            out["stoner_orbitals"] = so
    if cfg.get("moment_tol") not in (None, ""):
        try:
            tol = float(cfg["moment_tol"])
        except (TypeError, ValueError):
            raise ValueError("moment tolerance must be a number (μB)") from None
        if not 0 < tol <= 5:
            raise ValueError("moment tolerance: above 0, at most 5 μB")
        if sc == "magnetic" and tol != C.DEFAULT_MOMENT_TOL:
            out["moment_tol"] = tol
    sm = cfg.get("site_moments")
    if sm not in (None, "", []):
        if sc != "magnetic":
            raise ValueError("site moments are used only with magnetic site classes")
        try:
            sm = [float(v) for v in sm]
        except (TypeError, ValueError):
            raise ValueError("site moments: one number (μB) per atom of the DFT cell") from None
        if not all(math.isfinite(v) and abs(v) <= 20 for v in sm):
            raise ValueError("site moments: numbers between -20 and 20 μB")
        if n_sites is not None and len(sm) != n_sites:
            raise ValueError(f"site moments: {len(sm)} given, the DFT cell has {n_sites} atoms")
        out["site_moments"] = sm
    # SKFitter 1.1.3: band data off the k-path ([dft.extra]: weight, holdout share, seed of the split) and the DFT
    # spin texture ([dft] spin); the files come from the DFT step (engine_cfg)
    ek = cfg.get("extra_kpoints")
    if "extra_kpoints" in cfg and ek is None:
        out["extra_kpoints"] = None                  # read, not fitted (missing key: fitted, see fits_off_path)
    elif ek not in (None, {}):
        if not isinstance(ek, dict) or set(ek) - set(EXTRA_KPOINTS_DEFAULTS):
            raise ValueError("extra_kpoints: an object {weight, holdout, seed}")
        try:
            ek = {"weight": float(ek.get("weight", 1.0)), "holdout": float(ek.get("holdout", 0.0)),
                  "seed": int(ek.get("seed", 0))}
        except (TypeError, ValueError):
            raise ValueError("off-path k-points: weight, held-out share and seed must be numbers") from None
        if not (math.isfinite(ek["weight"]) and 0 <= ek["weight"] <= 1000):
            raise ValueError("off-path k-points: weight 0 (only reported) to 1000")
        if not (math.isfinite(ek["holdout"]) and 0 <= ek["holdout"] <= 0.9):
            raise ValueError("off-path k-points: held-out share 0 to 0.9")
        if not 0 <= ek["seed"] < 2 ** 31:
            raise ValueError("off-path k-points: seed 0 to 2^31 - 1")
        out["extra_kpoints"] = ek
    if cfg.get("spin_texture"):
        out["spin_texture"] = True
    return out


def _mixing_elements(value, orbital_config) -> list:
    """cfg['onsite_mixing']: True (every element of the model), a list of elements, or False / None / []."""
    if value is True:
        return sorted(e for e, subs in orbital_config.items() if subs)
    if not value:
        return []
    if not isinstance(value, (list, tuple)):
        raise ValueError("on-site mixing: a list of elements")
    unknown = [str(e) for e in value if str(e) not in orbital_config]
    if unknown:
        raise ValueError(f"on-site mixing: {', '.join(unknown)} not in the model")
    return sorted({str(e) for e in value})


EXTRA_FIT_OPTS = ("tolerance", "overlap_floor")
FIT_FLOATS = ("symmetry_weight", "fermi_weight", "fermi_window", "gap_weight", "gap_scale", "gap_min", "gap_max",
              "gap_window", "spin_weight", "spin_window", "spin_scale")


def fit_options(opts: dict) -> dict:
    """SKFitter fit options (the GUI's DEFAULT_FIT_OPTS keys, plus tolerance and overlap_floor), checked and filled
    with the defaults; unknown keys are refused with their names. The server adds the user's limits
    (prayoga_server.products.skfitter.check_fit_options)."""
    import skfitter.workflow as J
    o = {**J.DEFAULT_FIT_OPTS, **DEFAULTS, **(opts or {})}
    unknown = set(o) - set(J.DEFAULT_FIT_OPTS) - set(EXTRA_FIT_OPTS)
    if unknown:
        raise ValueError(f"unknown fit option(s): {', '.join(sorted(unknown))}")
    method = o["method"]
    if method not in ("ls", "de"):
        raise ValueError("method must be 'ls' (least squares) or 'de' (differential evolution)")
    try:
        for k in ("n_starts", "maxiter", "popsize", "k_stride", "refine_max_nfev", "symmetry_width"):
            o[k] = int(o[k])
        for k in FIT_FLOATS:
            if k in o:
                o[k] = float(o[k])
        o["seed"] = None if o.get("seed") in (None, "") else int(o["seed"])
        for k in EXTRA_FIT_OPTS:
            if k in o:
                o[k] = None if o[k] in (None, "") else float(o[k])
    except (TypeError, ValueError):
        raise ValueError("the optimiser settings must be numbers") from None
    if not all(math.isfinite(v) for v in (o[k] for k in FIT_FLOATS if k in o)):
        raise ValueError("the optimiser settings must be finite numbers")
    for k in ("refine", "add_weight_at_symmetry_points", "add_weight_at_fermi_bands"):
        o[k] = bool(o[k])
    if min(o["n_starts"], o["maxiter"], o["popsize"], o["k_stride"], o["refine_max_nfev"]) < 1:
        raise ValueError("starts, generations, population, k-point stride and evaluations must be at least 1")
    # weighting of the gaps near E_F (1.1): weight >= 0; scale, window > 0; 0 <= min < max
    if o["gap_weight"] < 0 or o["gap_weight"] > 1000:
        raise ValueError("gap weight: 0 (off) to 1000")
    if o["gap_weight"] > 0:
        if not (0 < o["gap_scale"] <= 5 and 0 < o["gap_window"] <= 10):
            raise ValueError("gap weighting: scale 0 to 5 eV and window 0 to 10 eV (both above 0)")
        if not 0 <= o["gap_min"] < o["gap_max"] <= 10:
            raise ValueError("gap weighting: 0 <= smallest gap < largest gap <= 10 eV")
    if o["spin_weight"] < 0:
        raise ValueError("spin weight: 0 (off) or more")
    if o["spin_weight"] > 0 and not (0 < o["spin_window"] <= 10 and 0 < o["spin_scale"] <= 10):
        raise ValueError("spin weighting: window and scale above 0, at most 10 eV")
    if o.get("tolerance") is not None and not 1e-15 <= o["tolerance"] <= 1e-2:
        raise ValueError("tolerance: 1e-15 to 1e-2")
    if o.get("overlap_floor") is not None and not 0 <= o["overlap_floor"] < 1:
        raise ValueError("overlap floor: 0 (off) to below 1 (smallest eigenvalue of S(k)); empty: SKFitter's 0.05")
    return o


def fits_off_path(cfg: dict) -> bool:
    """Whether the set-up fits the off-path run (when the DFT step has one): extra_kpoints {weight, holdout, seed} -
    yes; extra_kpoints null - no, the run is only checked (C3: the confidence checks' unseen points); no extra_kpoints
    key at all - yes, with the defaults: the rule of C0, so set-ups and saved fits from before C3 that had the
    off-path file keep fitting it (a rerun or "use saved parameters" never drops the points silently)."""
    return "extra_kpoints" not in cfg or cfg["extra_kpoints"] is not None
