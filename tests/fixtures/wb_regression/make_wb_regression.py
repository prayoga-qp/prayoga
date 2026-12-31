# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Write the recorded WannierBerri numbers of tests/test_wb_regression.py (wb_regression.json) and the small w90
system cache it reads (haldane_w90_cache/).

Recorded on 28 Nov 2026 at PRAYOGA main 39b4a3b (WannierBerri 26.11 in prayoga-wb), where the in-process engine and
the driver still agreed bit for bit (tests/test_wb_engine_port.py, tests/test_wb_backend.py of that commit; step 6 of
wannierberri-separate-process-plan.md then removed the in-process engine). Run from the repository root:

    python tests/fixtures/wb_regression/make_wb_regression.py [--fe <folder with Fe.win, Fe.chk, ...>]

Every case runs through the driver (PRAYOGA_WB_EINSUM=wannierberri, this process's threads): the Properties
calculators (P.run: data, the route and mesh) and the driver's own requests (arrays). With --fe also bcc Fe from
WannierBerri's tests/data/Fe_Wannier90 (AHC, SHC Qiao, Berry and spin Berry curvature). Rewriting the file is a
decision: the tests compare with it."""
import json
import os
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))                  # tests/: _paths
import _paths  # noqa: E402,F401

OUT = os.path.join(HERE, "wb_regression.json")
CACHE = os.path.join(HERE, "haldane_w90_cache")

# -- the cases (also imported by tests/test_wb_regression.py) -------------------------------------------------------
PROPERTIES = {       # name: (model, calculator, inputs, run keywords)
    "ahc_haldane_refined": ("haldane", "geometric.ahc",
                            {"mesh": [24, 24, 1], "energies": {"min": -1, "max": 0.5, "n": 4}, "smearing": 0.05,
                             "refine": True, "wb_compare": "native"}, {}),
    "berry_haldane_path": ("haldane", "geometric.berry_curvature", {"mode": "path", "nk": 16, "dk": 0.02}, {}),
    "berry_haldane_map": ("haldane", "geometric.berry_curvature", {"mode": "map", "nk": 16, "dk": 0.02}, {}),
    "ahc_haldane_kT0_uneven": ("haldane", "geometric.ahc",
                               {"mesh": [24, 24, 1], "energies": {"min": -1, "max": 1, "n": 4}, "smearing": 0,
                                "refine": False}, {}),
    "w90_fallback_shc": ("spinor", "geometric.shc",
                         {"mesh": [8, 8, 1], "energies": {"min": 0, "max": 0, "n": 1}, "refine": False,
                          "wb_symmetrize": "auto"},
                         {"w90": {"zip": "nowhere.zip", "seed": "x", "spin": True,
                                  "unusable": "the project's model is not the Wannier run's own"}}),
}
for _s in ("x", "z"):
    PROPERTIES[f"shc_spinor_{_s}"] = ("spinor", "geometric.shc",
                                      {"mesh": [12, 12, 1], "energies": {"min": -0.3, "max": 0.3, "n": 3},
                                       "refine": False, "spin": _s, "smearing": 0.02, "wb_compare": "native"}, {})
    PROPERTIES[f"spin_berry_spinor_{_s}"] = ("spinor", "geometric.spin_berry", {"spin": _s, "dk": 0.05}, {})

DRIVER = {           # name: (model, op, request); k-points from a seeded generator
    "ahc_haldane_kT0": ("haldane", "static", {"name": "AHC", "nk": [24, 24, 1], "efermi": [-1.0, -0.5, 0.0, 0.5],
                                              "degen": 1e-4, "kT": 0.0, "refine": 0}),
    "ahc_haldane_kT005_refine3": ("haldane", "static", {"name": "AHC", "nk": [24, 24, 1],
                                                        "efermi": [-1.0, -0.5, 0.0, 0.5], "degen": 1e-4, "kT": 0.05,
                                                        "refine": 3}),
    "berry_haldane_chunks": ("haldane", "tabulate", {"name": "BerryCurvature", "shape": [3], "k": (0, 150)}),
    "shc_spinor_simple_kT0": ("spinor", "static", {"name": "SHC", "nk": [12, 12, 1], "efermi": [-0.3, 0.0, 0.3],
                                                   "spin_current": "simple", "degen": 1e-4, "kT": 0.0, "refine": 0}),
    "shc_spinor_simple_kT005": ("spinor", "static", {"name": "SHC", "nk": [12, 12, 1], "efermi": [-0.3, 0.0, 0.3],
                                                     "spin_current": "simple", "degen": 1e-4, "kT": 0.05,
                                                     "refine": 0}),
    "spin_berry_spinor": ("spinor", "tabulate", {"name": "SpinBerry", "shape": [3, 3, 3], "k": (2, 40),
                                                 "kwargs_formula": {"spin_current_type": "simple"}, "degen": 1e-4}),
    "ahc_nonorthogonal_graphene": ("graphene_nonortho", "static", {"name": "AHC", "nk": [12, 12, 1],
                                                                   "efermi": [0.0, 1.0]}),
    "ahc_haldane_w90_cache": ("w90_cache", "static", {"name": "AHC", "nk": [16, 16, 1], "efermi": [-0.5, 0.0]}),
}
FE = {               # name: (matrices' spin current, op, request)
    "fe_ahc_refine1": (None, "static", {"name": "AHC", "nk": [8, 8, 8], "efermi": [-0.2, 0.0, 0.2], "refine": 1}),
    "fe_berry": (None, "tabulate", {"name": "BerryCurvature", "shape": [3], "k": (3, 70)}),
    "fe_shc_qiao": ("qiao", "static", {"name": "SHC", "nk": [6, 6, 6], "efermi": [-0.2, 0.0, 0.2],
                                       "spin_current": "qiao"}),
    "fe_spin_berry_qiao": ("qiao", "tabulate", {"name": "SpinBerry", "shape": [3, 3, 3], "k": (4, 20),
                                                "kwargs_formula": {"spin_current_type": "qiao"}, "degen": 1e-4}),
}
FE_EFERMI = 17.6255
R_MATRICES = {None: ["Ham", "AA"], "qiao": ["Ham", "AA", "SS", "SR", "SH", "SHR"]}


def model(name):
    if name == "haldane":
        from prayoga_tb.textbook import haldane
        return haldane(t2=0.1, M=0.1)
    if name == "spinor":
        sys.path.insert(0, os.path.join(HERE, "..", ".."))
        import test_properties_wannierberri as T
        return T._spinor_model_with_offsite_spin()
    if name == "graphene_nonortho":
        from test_properties import GRAPHENE
        from prayoga_tb import SKModel
        d = SKModel.load(GRAPHENE).to_dict()
        d["settings"]["non_orthogonal"] = True
        d["params"].update({"s_pzpzp_0": 0.1, "s_pzpzs_0": 0.0, "eta_s_pzpzp": 2.5, "eta_s_pzpzs": 2.5})
        return SKModel.from_dict(d)
    raise KeyError(name)


def kpoints(spec):
    seed, n = spec
    return np.random.default_rng(seed).uniform(size=(n, 3)) * ([1, 1, 0] if seed in (0, 2) else 1)


def driver(**env):
    from prayoga_properties.engines import wbclient as W
    return W.Driver(log_path=os.path.join(tempfile.mkdtemp(prefix="wbreg-"), "wb.log"),
                    env={"PRAYOGA_WB_EINSUM": "wannierberri", "PRAYOGA_WB_THREADS": "0", **env}, grace_s=10.0)


def load(d, name, folder):
    from prayoga_properties.engines import wbclient as W
    from prayoga_properties.services.bloch import Kernel
    if name == "w90_cache":
        return d.request("load", route="w90", w90={"cache": CACHE, "seed": "toy", "efermi": 0.25},
                         matrices=R_MATRICES[None])
    os.makedirs(folder, exist_ok=True)
    f = W.write_tb_inputs(Kernel(model(name)), folder, spin=name == "spinor")
    return d.request("load", route="tb", tb=f["tb"], centres=f["centres"], spin=f["spin"])


def run(d, key, op, req, folder):
    req = dict(req)
    out = os.path.join(folder, f"out_{time.monotonic_ns()}.npy")
    if op == "tabulate":
        kf = os.path.join(folder, f"k_{time.monotonic_ns()}.npy")
        np.save(kf, kpoints(req.pop("k")))
        r = d.request("tabulate", key=key, k=kf, out=out, **req)
    else:
        r = d.request("static", key=key, out=out, **req)
    return np.load(out), r


def properties_case(name):
    import prayoga_properties as P
    m, calc, inp, kw = PROPERTIES[name]
    return P.run(model(m), calc, inp, engine="wannierberri", **kw)


def plain(res):
    """What is recorded of a Properties result: the data (JSON) and the route / mesh / batch / refinement."""
    i = res["engine_info"]
    mem = i.get("memory") or {}
    return {"data": json.loads(json.dumps(res["data"], default=str)),
            "info": {"route": i.get("route"), "mesh": i.get("mesh"), "refinement": i.get("refinement"),
                     "nkfft": mem.get("nkfft"), "nkdiv": mem.get("nkdiv")}}


def array(a, r):
    a = np.asarray(a)
    return {"shape": list(a.shape), "values": a.ravel().tolist(), "mesh": r.get("mesh"),
            "nkfft": (r.get("memory") or {}).get("nkfft")}


def main(argv):
    fe = argv[argv.index("--fe") + 1] if "--fe" in argv else None
    os.environ["PRAYOGA_WB_EINSUM"] = "wannierberri"                # the Properties' driver: as the recorded runs
    os.environ["PRAYOGA_WB_THREADS"] = "0"
    out = {"recorded": "28 Nov 2026, PRAYOGA main 39b4a3b, WannierBerri 26.11 (prayoga-wb), einsum: WannierBerri's "
                       "own, BLAS threads inherited", "properties": {}, "driver": {}, "fe": {}}
    from prayoga_properties.engines import wbclient
    for name in PROPERTIES:
        out["properties"][name] = plain(properties_case(name))
    wbclient.shutdown()
    tmp = tempfile.mkdtemp(prefix="wbreg-")
    d = driver()
    try:
        for name, (m, op, req) in DRIVER.items():
            r = load(d, m, os.path.join(tmp, m))
            a, info = run(d, r["key"], op, req, tmp)
            out["driver"][name] = array(a, info)
        if fe:
            for name, (sct, op, req) in FE.items():
                r = d.request("load", route="w90", w90={"dir": fe, "seed": "Fe", "efermi": FE_EFERMI,
                                                         "cache": os.path.join(tmp, f"fe-{sct}")},
                              matrices=R_MATRICES[sct])
                a, info = run(d, r["key"], op, req, tmp)
                out["fe"][name] = array(a, info)
                d.request("unload", key=r["key"])
    finally:
        d.kill()
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=0)
        fh.write("\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main(sys.argv[1:])
