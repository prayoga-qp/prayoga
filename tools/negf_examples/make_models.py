# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Make the SK / TB model files of the NEGF illustrative projects (examples/negf/<id>/<seed>_model.json).

    PYTHONPATH=skfitter:negf python tools/negf_examples/make_models.py [name ...]

Every model comes from data in this repository, so it can be made again:
  graphene_pz      the bundled textbook model (negf/examples/models/graphene_pz_model.json; t = -2.7 eV)
  graphene_nonorth a non-orthogonal p_z fit of the Graphene-Basic illustrative project (VASP; overlap S, 3 shells)
  diamond          an s p fit of the DFT illustrative run dft-c (Quantum ESPRESSO, diamond)
  iron             a collinear magnetic s d fit of the DFT illustrative run dft-fe (Quantum ESPRESSO, bcc Fe)
  silicon_w90      the Wannier90 silicon of tests/data/wannier90 (8 sp3 functions; TBmodels samples, Apache-2.0)
  bismuth_w90      the Wannier90 bismuth with spin-orbit coupling of tests/data/wannier90 (10 spinor functions)
It prints each fit's RMSE (the numbers in the guides) and puts each model into the example folders that use it
(examples/negf/<id>/, gzipped where example.json names a .gz file); a copy stays in tools/negf_examples/models/.
After a change, run server/tests/test_negf_examples.py: it checks that every example still shows what its guide says.
"""
import gzip
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "tools", "negf_examples", "models")
OPTS = {"method": "ls", "n_starts": 8, "refine_max_nfev": 400, "seed": 0}


def unpack(src_dir, name, dst_dir):
    for cand in (name, name + ".gz"):
        p = os.path.join(src_dir, cand)
        if os.path.isfile(p):
            dst = os.path.join(dst_dir, name)
            if cand.endswith(".gz"):
                with gzip.open(p, "rb") as a, open(dst, "wb") as b:
                    shutil.copyfileobj(a, b)
            else:
                shutil.copyfile(p, dst)
            return dst
    return ""


def fit(code, folder, files, cfg, seed, opts=OPTS, start_set=None):
    import skfitter.workflow as J
    from prayoga_negf import SKModel
    tmp = tempfile.mkdtemp(prefix="negf-ex-")
    src = tempfile.mkdtemp(prefix="negf-src-")
    sources = {role: unpack(folder, name, src) for role, name in files.items()}
    if code == "espresso":
        unpack(folder, "qe_projwfc_down", src)          # LSDA: the spin-down projections next to the up file
    quiet = lambda *a, **k: None                          # noqa: E731
    dft = J.prepare_project(tmp, code, sources, quiet, quiet)
    initial, bounds = {}, {}
    if start_set:                                       # starting values from a bundled parameter set (as the web)
        import skfitter.params as SP
        with J.captured(quiet):
            fitter = J.build_fitter(cfg, tmp)
        sv = J.starting_values(fitter, cfg, SP.bundled_sets()[start_set], dft)     # SKFitter's bundled sets
        initial, bounds = sv["initial"], {k: tuple(v) for k, v in sv["bounds"].items()}
    job = J.run_fit_job(cfg, opts, initial, bounds, tmp, seed, quiet, lambda n, r: None, lambda: False, log=quiet, dft=dft)
    f = job["fitter"]
    rmse = 1000 * J.fit_rmse(f)
    model = SKModel.from_fitter(f, source={"made_by": "tools/negf_examples/make_models.py", "seed": seed,
                                           "fit_rmse_meV": round(float(rmse), 2), "cfg": cfg})
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(src, ignore_errors=True)
    return model.to_dict(), rmse


def wannier(prefix, spin, vbm_band=None):
    """A Wannier90 TB model; with ``vbm_band`` the energies are shifted so that the top of that band at Gamma (the
    valence-band maximum) is E = 0 (Wannier90 files do not carry the Fermi energy)."""
    from prayoga_negf.wannier import from_wannier, hr_bands
    d = os.path.join(ROOT, "tests", "data", "wannier90")
    rd = lambda n: (gzip.open(os.path.join(d, n + ".gz"), "rt").read() if os.path.isfile(os.path.join(d, n + ".gz"))  # noqa
                    else open(os.path.join(d, n)).read())
    efermi = 0.0
    if vbm_band is not None:
        efermi = float(hr_bands(rd(f"{prefix}_hr.dat"), [[0, 0, 0]], wsvec=rd(f"{prefix}_wsvec.dat"))[0][vbm_band])
    m = from_wannier(rd(f"{prefix}_hr.dat"), win=rd(f"{prefix}.win"), centres=rd(f"{prefix}_centres.xyz"),
                     wsvec=rd(f"{prefix}_wsvec.dat"), spin=spin, hop_cutoff=1e-2, efermi=efermi,
                     source={"made_by": "tools/negf_examples/make_models.py",
                             "data": f"tests/data/wannier90/{prefix}_* (TBmodels samples, Apache-2.0)"})
    return m.to_dict(), None


QE = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_projwfc": "qe_projwfc_up"}
MAKERS = {
    "graphene_pz": lambda: (json.load(open(os.path.join(ROOT, "negf", "examples", "models", "graphene_pz_model.json"))), None),
    "graphene_nonorth": lambda: fit("vasp", os.path.join(ROOT, "examples", "skfitter", "graphene-basic"),
                                    {"vasprun": "vasprun.xml", "kpoints": "KPOINTS"},
                                    {"orbital_config": {"C": ["pz"]}, "magnetic_orbitals": {}, "n_bands_below": 1,
                                     "n_bands_above": 1, "n_neighbors": 3, "symprec": 1e-3, "fit_eta": False,
                                     "fixed_eta": 2.5, "include_soc": False, "non_orthogonal": True,
                                     "model_states_only": True, "tb_nelect": None}, "graphene_nonorth"),
    "diamond": lambda: fit("espresso", os.path.join(ROOT, "examples", "dft", "dft-c"), QE,
                           {"orbital_config": {"C": ["s", "p", "d"]}, "magnetic_orbitals": {}, "n_bands_below": 4,
                            "n_bands_above": 4, "n_neighbors": 2, "symprec": 1e-3, "fit_eta": False, "fixed_eta": 2.5,
                            "include_soc": False, "non_orthogonal": False, "tb_nelect": None}, "diamond",
                           {**OPTS, "n_starts": 8, "refine_max_nfev": 1500}),
    "iron": lambda: fit("espresso", os.path.join(ROOT, "examples", "dft", "dft-fe"), QE,
                        {"orbital_config": {"Fe": ["s", "d"]}, "magnetic_orbitals": {"Fe": ["s", "d"]},
                         "n_bands_below": 5, "n_bands_above": 1, "n_neighbors": 2, "symprec": 1e-3, "fit_eta": False,
                         "fixed_eta": 2.5, "include_soc": False, "non_orthogonal": False, "tb_nelect": None}, "iron"),
    "silicon_w90": lambda: wannier("silicon", "none", vbm_band=3),
    "bismuth_w90": lambda: wannier("bi", "spinor"),
}

def install(name, path):
    """Copy the model into every NEGF example folder whose example.json names it."""
    base = os.path.join(ROOT, "examples", "negf")
    for d in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        spec = os.path.join(base, d, "example.json")
        if not os.path.isfile(spec):
            continue
        model = json.load(open(spec, encoding="utf-8"))["model"]
        if model.replace(".gz", "") != f"{name}_model.json":
            continue
        dst = os.path.join(base, d, model)
        if model.endswith(".gz"):
            with open(path, "rb") as a, gzip.open(dst, "wb") as b:
                shutil.copyfileobj(a, b)
        else:
            shutil.copyfile(path, dst)
        print(f"   -> {os.path.relpath(dst, ROOT)}")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name in sys.argv[1:] or MAKERS:
        d, rmse = MAKERS[name]()
        path = os.path.join(OUT, f"{name}_model.json")
        with open(path, "w") as fh:
            json.dump(d, fh, indent=1)
        print(f"{name}: {path}" + (f"  RMSE {rmse:.1f} meV" if rmse is not None else ""), flush=True)
        install(name, path)
