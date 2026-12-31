# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Make the Wannier functions illustrative projects (Tight Binding → Wannier functions, examples/wannier/):

    wannier-graphene-pz   graphene, the two p_z functions of the π bands (disentangled from the σ bands)
    wannier-silicon-sp3   silicon, eight sp³ functions of the valence and the lowest conduction bands
    wannier-copper-ds     copper, five d functions on the atom and two s functions in the tetrahedral holes (a metal:
                          the frozen window up to E_F + 2 eV; Wannier90's example 04)
    wannier-bilayer-graphene  AB bilayer graphene, the four p_z functions with their position matrices: a gate field
                          across the layers opens a gap at K (the efield modifier; tools/wannier_efield compares it
                          with DFT in a field)
    wannier-gaas-sp       GaAs, s and p functions on Ga and As (eight), the Ga 3d bands left out
    wannier-iron-spd      bcc Fe, ferromagnetic: s, p and d functions per spin (collinear, nine per channel)
    wannier-iron-soc      bcc Fe with spin-orbit coupling: eighteen s, p, d spinors with their spin matrices

Each one is a finished chain run in PRAYOGA's own way: the DFT run (as the DFT module runs it, its charge density
kept) and route A from that run (nscf on the full mesh, pw2wannier90.x, wannier90.x). The folders hold the DFT
run (dft/: what a DFT project keeps, so "try this" can start from it without a new SCF) and the Wannier run
(wannier/: what a Wannier project keeps), with example.json and GUIDE.md.

    python3 tools/wannier_examples/make_examples.py run  --pseudo <folder> --qe-bin <folder> [--np 4] [--only si]
    python3 tools/wannier_examples/make_examples.py import --src tools/wannier_examples/server_runs [--only gaas]
    python3 tools/wannier_examples/make_examples.py pack [--out examples] [--only gaas]

`import` takes runs made on a PRAYOGA server instead (the QE worker; exported with export_server_runs.py, see
there) for the examples that name a `server_run`: GaAs and Fe were made on the local docker stack (QE 7.5, Wannier90
3.1.0, 12 processes). `run` writes the runs into tools/wannier_examples/runs/<id>/ (not in git); `pack` makes the example folders from them.
The pseudopotentials are the DFT module's (SSSP); wannier90.x is found on PATH or in --qe-bin.
"""
import argparse
import copy
import gzip
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in ("wannier", "tb", "dft", "negf"):
    sys.path.insert(0, os.path.join(ROOT, p))
RUNS = os.path.join(HERE, "runs")


def dft_example_recipe(name):
    with open(os.path.join(ROOT, "examples", "dft", name, "recipe.json"), encoding="utf-8") as fh:
        r = json.load(fh)
    r.pop("dos", None)                       # the Wannier example needs the bands and projections only
    return r


def graphene_recipe():
    import prayoga_dft.qe as Q
    r = copy.deepcopy(Q.load_template("graphene_quick"))
    r["name"] = "Graphene for Wannier90"
    r.setdefault("bands", {})["nbnd"] = 12
    r["scf"]["nbnd"] = 12
    return r


EXAMPLES = {
    "wannier-graphene-pz": dict(
        seed="graphene", order=1, qe=graphene_recipe,
        recipe={"mesh": [18, 18, 1], "projections": {"C": ["pz"]}, "num_bands": 12,
                "windows": {"outer": [-25.0, 15.0], "frozen": [-2.5, 2.5]},
                "iterations": {"disentangle": 4000, "localise": 1000}}),
    "wannier-silicon-sp3": dict(
        seed="silicon", order=2, qe=lambda: dft_example_recipe("dft-si"), dft_example="dft-si",
        recipe={"mesh": [6, 6, 6], "projections": {"Si": ["sp3"]}, "num_bands": 12,
                "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]},
                "iterations": {"disentangle": 1000, "localise": 200}}),
    "wannier-copper-ds": dict(
        seed="copper", order=3, qe=lambda: dft_example_recipe("dft-cu"), dft_example="dft-cu",
        recipe={"mesh": [6, 6, 6], "num_wann": 7, "num_bands": 12,
                "projections": {"Cu": ["d"], "expert": ["f=0.25,0.25,0.25:s", "f=-0.25,-0.25,-0.25:s"]},
                "windows": {"outer": [-12.0, 25.0], "frozen": [-12.0, 2.0]},
                "iterations": {"disentangle": 2000, "localise": 1000}}),
}


def bilayer_recipe():
    """AB bilayer graphene as tools/wannier_efield/compare_bilayer.py makes it (d = 3.35 Å, 20 Å cell)."""
    sys.path.insert(0, os.path.join(ROOT, "tools", "wannier_efield"))
    import compare_bilayer as CB
    r = copy.deepcopy(CB.QE)
    r["name"] = "AB bilayer graphene for Wannier90"
    return r


EXAMPLES["wannier-bilayer-graphene"] = dict(
    seed="bilayer", order=4, qe=bilayer_recipe,
    recipe={"mesh": [18, 18, 1], "projections": {"C": ["pz"]}, "num_bands": 24,
            "windows": {"outer": [-25.0, 15.0], "frozen": [-2.5, 2.5]},
            "iterations": {"disentangle": 4000, "localise": 1000}})


# made on the local docker stack (10 Oct 2026) and brought in with `import`; the DFT runs are the recipes of the DFT
# illustrative projects (examples/dft/dft-gaas, dft-fe, dft-fe-soc), run again so that their charge densities are kept
EXAMPLES["wannier-gaas-sp"] = dict(
    seed="gaas", order=5, qe=lambda: dft_example_recipe("dft-gaas"), dft_example="dft-gaas", server_run="gaas",
    recipe={"mesh": [8, 8, 8], "spin": "none", "projections": {"Ga": ["s", "p"], "As": ["s", "p"]},
            "exclude_bands": "1-5", "num_bands": 14,
            "windows": {"outer": [-14.0, 14.5], "frozen": [-14.0, 1.0]},
            "iterations": {"disentangle": 2000, "localise": 1000}})
EXAMPLES["wannier-iron-spd"] = dict(
    seed="fe", order=6, qe=lambda: dft_example_recipe("dft-fe"), dft_example="dft-fe", server_run="fe",
    recipe={"mesh": [10, 10, 10], "spin": "collinear", "projections": {"Fe": ["s", "p", "d"]},
            "exclude_bands": "1-4", "num_bands": 16,
            "windows": {"outer": [-10.0, 32.0], "frozen": [-10.0, 6.0]},
            "iterations": {"disentangle": 10000, "localise": 5000}, "extra": {"dis_conv_tol": 1e-9}}, lean=True)
EXAMPLES["wannier-iron-soc"] = dict(
    seed="fe_soc", order=7, qe=lambda: dft_example_recipe("dft-fe-soc"), dft_example="dft-fe-soc",
    server_run="fe_soc",
    recipe={"mesh": [8, 8, 8], "spin": "spinor", "projections": {"Fe": ["s", "p", "d"]},
            "exclude_bands": "1-8", "num_bands": 32,
            "windows": {"outer": [-10.0, 32.0], "frozen": [-10.0, 6.0]},
            "iterations": {"disentangle": 6000, "localise": 3000}, "extra": {"dis_conv_tol": 1e-9}}, lean=True)


def full_recipe(ex_id):
    e = EXAMPLES[ex_id]
    return {"format": "prayoga-wannier-recipe", "version": 1, "seed": e["seed"], **copy.deepcopy(e["recipe"])}


# == run ============================================================================================================
def run(args):
    import prayoga_wannier as W
    import prayoga_dft.qe_run as QR
    from prayoga_dft.qe_library import PseudoLibrary
    lib = PseudoLibrary([args.pseudo])
    bin_ = lambda p: [os.path.join(args.qe_bin, p)] if args.qe_bin and os.path.exists(os.path.join(args.qe_bin, p)) else [p]  # noqa: E731
    progs = {p: bin_(p) for p in ("pw.x", "projwfc.x", "pw2wannier90.x", "wannier90.x")}
    for ex_id, e in EXAMPLES.items():
        if args.only and args.only not in ex_id:
            continue
        out = os.path.join(RUNS, ex_id)
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        qe = e["qe"]()
        t0 = time.time()
        d = QR.run_recipe(qe, os.path.join(out, "dft"), lib, nprocs=args.np,
                          programs={k: progs[k] for k in ("pw.x", "projwfc.x")}, keep_density=True, prefix=e["seed"],
                          progress=lambda f, m: print(f"  dft {f:4.2f} {m}", flush=True))
        t_dft = time.time() - t0
        rec = {**full_recipe(ex_id), "source": {"dft_run": "example"}}
        t1 = time.time()
        r = W.run(rec, os.path.join(out, "wannier"), library=lib, qe_recipe=qe, nprocs=args.np, programs=progs,
                  dft_run={"density_zip": d.files[QR.DENSITY_FILE], "qe_bands_xml": d.files["qe_bands.xml"],
                           "qe_scf_out": d.files["qe_scf.out"], "efermi": d.summary.get("fermi_energy_eV"),
                           "prefix": d.summary.get("density_prefix")},
                  progress=lambda f, m: print(f"  w90 {f:4.2f} {m}", flush=True))
        meta = {"qe": qe, "dft_summary": d.summary, "dft_files": {k: os.path.relpath(v, out) for k, v in d.files.items()},
                "wannier_files": {k: os.path.relpath(v, out) for k, v in r.files.items()},
                "seconds": {"dft": round(t_dft, 1), "wannier": round(time.time() - t1, 1)}}
        with open(os.path.join(out, "run.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=1, default=str)
        q = r.summary["quality"][r.summary["seeds"][0]]
        print(ex_id, "Ω", round(q["spreads"]["Total"], 4), "Å²; band error path",
              (q.get("band_error_path") or {}).get("max"), "; warnings", r.summary["warnings"], meta["seconds"])


# == import (runs made on a server) ==================================================================================
def _seconds(job: dict) -> float:
    import datetime
    a, b = job.get("started_at"), job.get("finished_at")
    if not (a and b):
        return 0.0
    return round((datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds(), 1)


def import_runs(args):
    """runs/<example>/ (as `run` writes it) from an export of a server's DFT and Wannier jobs (export_server_runs.py):
    the DFT run's files under their DFT-module names, the Wannier run's kept files, and run.json."""
    for ex_id, e in EXAMPLES.items():
        name = e.get("server_run")
        if not name or (args.only and args.only not in ex_id):
            continue
        src = os.path.join(args.src, name)
        if not os.path.isdir(src):
            print("no export for", ex_id, "-", src, "missing")
            continue
        with open(os.path.join(src, "dft_job.json"), encoding="utf-8") as fh:
            dj = json.load(fh)
        with open(os.path.join(src, "wannier_job.json"), encoding="utf-8") as fh:
            wj = json.load(fh)
        out = os.path.join(RUNS, ex_id)
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(os.path.join(out, "dft"))
        os.makedirs(os.path.join(out, "wannier"))
        dft_files = {}
        for role, fid in (dj["result"].get("qe_files") or {}).items():
            stored = dj["files"].get(fid)
            if stored and os.path.isfile(os.path.join(src, "dft", stored)):
                shutil.copyfile(os.path.join(src, "dft", stored), os.path.join(out, "dft", role))
                dft_files[role] = os.path.join("dft", role)
        if "qe_density.zip" not in dft_files:
            raise SystemExit(f"{ex_id}: the DFT run has no charge density (qe_density.zip) - it cannot seed 'try this'")
        w_files = {}
        for fn in sorted(os.listdir(os.path.join(src, "wannier"))):
            if fn.endswith("_wannier_run.zip") or fn == "wannier_run.zip":
                continue
            shutil.copyfile(os.path.join(src, "wannier", fn), os.path.join(out, "wannier", fn))
            w_files[fn] = os.path.join("wannier", fn)
        if f"{e['seed']}_model.json" not in w_files or "wannier_summary.json" not in w_files:
            raise SystemExit(f"{ex_id}: the Wannier run lacks {e['seed']}_model.json or wannier_summary.json")
        used = (wj.get("params") or {}).get("recipe") or {}
        mine = full_recipe(ex_id)
        diff = {k: (used.get(k), v) for k, v in mine.items() if k not in ("source",) and used.get(k, v) != v}
        if diff:
            print(f"  note {ex_id}: the server run's recipe differs from EXAMPLES in {sorted(diff)}")
        meta = {"qe": (dj.get("params") or {}).get("recipe"), "dft_summary": dj["result"].get("qe") or {},
                "dft_files": dft_files, "wannier_files": w_files,
                "seconds": {"dft": _seconds(dj), "wannier": _seconds(wj)},
                "server": {"dft_job": dj["id"], "wannier_job": wj["id"]}}
        with open(os.path.join(out, "run.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=1, default=str)
        print(ex_id, "imported:", len(dft_files), "DFT files,", len(w_files), "Wannier files", meta["seconds"])


# == pack ===========================================================================================================
GZ = (".xml", "_projwfc_up", "_projwfc_down", "_hr.dat", "_wsvec.dat", "_tb.dat", ".chk", ".eig", "_band.dat", "_model.json", ".wout")
DFT_NAMES = ("qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up", "qe_projwfc_down", "qe_density.zip")
W_KEEP = (".win", ".wout", "_hr.dat", "_wsvec.dat", "_tb.dat", "_centres.xyz", "_band.dat", ".chk", ".eig",
          "_model.json", "_spin_subspace.npz")  # _tb.dat: the position matrices (W4d); the npz: spinors' σ(R)


# lean examples (the Fe ones: 1000 or 512 k-points, 9-18 functions) leave out the files that make them large: the
# .chk (16-34 MB; only "more iterations" needs it, and the page hides that without one), the spinors' subspace spin
# and the _tb.dat - the model file already holds sigma(R) and r(R), and "the model again" takes them from it
LEAN_DROP = (".chk", "_spin_subspace.npz", "_tb.dat")


def put(src, dst_dir, name):
    """Copy src to dst_dir/name, gzipped (name.gz) when it is a large text file; returns the stored name."""
    os.makedirs(dst_dir, exist_ok=True)
    if name.endswith(GZ):
        with open(src, "rb") as fi, gzip.GzipFile(os.path.join(dst_dir, name + ".gz"), "wb", mtime=0) as fo:
            shutil.copyfileobj(fi, fo)
        return name + ".gz"
    shutil.copyfile(src, os.path.join(dst_dir, name))
    return name


def pack(args):
    for ex_id, e in EXAMPLES.items():
        if args.only and args.only not in ex_id:
            continue
        src = os.path.join(RUNS, ex_id)
        if not os.path.isfile(os.path.join(src, "run.json")):
            print("no run for", ex_id, "- skipped")
            continue
        with open(os.path.join(src, "run.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        out = os.path.join(args.out, "wannier", ex_id)
        keep = {f for f in ("example.json", "GUIDE.md") if os.path.exists(os.path.join(out, f))}
        old = {f: open(os.path.join(out, f), encoding="utf-8").read() for f in keep}
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        for f, text in old.items():
            with open(os.path.join(out, f), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        dft_files = [put(os.path.join(src, meta["dft_files"][n]), os.path.join(out, "dft"), n)
                     for n in DFT_NAMES if n in meta["dft_files"]]
        wdir = os.path.join(src, "wannier")
        w_files = [put(os.path.join(wdir, fn), os.path.join(out, "wannier"), fn) for fn in sorted(os.listdir(wdir))
                   if fn.endswith(W_KEEP) and not (e.get("lean") and fn.endswith(LEAN_DROP))]
        for fn in ("wannier_summary.json", "wannier_bands.json"):
            shutil.copyfile(os.path.join(wdir, fn), os.path.join(out, "wannier", fn))
        with open(os.path.join(out, "dft", "recipe.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta["qe"], fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "dft", "summary.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"qe": meta["dft_summary"]}, fh, indent=1, ensure_ascii=False, default=str)
        with open(os.path.join(out, "recipe.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(full_recipe(ex_id), fh, indent=1, ensure_ascii=False)
        with open(os.path.join(out, "run.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"seconds": meta["seconds"], "dft_files": dft_files, "wannier_files": sorted(w_files)}, fh, indent=1)
        print(ex_id, "packed:", len(dft_files), "DFT files,", len(w_files) + 2, "Wannier files")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--pseudo", required=True)
    p.add_argument("--qe-bin", default="")
    p.add_argument("--np", type=int, default=1)
    p.add_argument("--only", default="")
    p = sub.add_parser("import")
    p.add_argument("--src", default=os.path.join(HERE, "server_runs"))
    p.add_argument("--only", default="")
    p = sub.add_parser("pack")
    p.add_argument("--out", default=os.path.join(ROOT, "examples"))
    p.add_argument("--only", default="")
    a = ap.parse_args()
    {"run": run, "import": import_runs, "pack": pack}[a.cmd](a)


if __name__ == "__main__":
    main()
