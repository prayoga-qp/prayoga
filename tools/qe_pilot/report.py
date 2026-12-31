# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""QE-5 pilot: compare Quantum ESPRESSO runs with the illustrative projects and calibrate the run-time estimate.

Give it the runs to look at - "Download the run" zips from the web page (<seed>_qe_run.zip) and/or work folders of
the command line (python -m prayoga_dft.qe_run ... --out qe_hbn) - or folders holding them:

    python3 tools/qe_pilot/report.py ~/qe5-results/*.zip qe_hbn --out build/qe5-results

For each run: the recipe, Quantum ESPRESSO's version, MPI processes (and whether MPI fell back to one process),
the seconds per step, the size estimate (prayoga_dft.qe.estimate_size) with the run-time model's time
(prayoga_dft.qe.rough_seconds, shown on the web page) next to the real time, the Fermi energy and gap, and - for the
ready-made recipes of the illustrative projects - the bands against the project's own qe_bands.xml (E - E_F, same
k-points and band index). At the end: how far the model is off (a factor for TIME_PER_WORK_S) and, for recipes run
on different numbers of processes, the parallel speed-up (TIME_PARALLEL_EXP). With --out it also writes report.md
and report.json there.

Needs Python 3.8+ with numpy and pyyaml.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "dft"))
import prayoga_dft.qe as Q  # noqa: E402

HARTREE_EV = 27.211386245988
EXAMPLES = os.path.join(ROOT, "examples", "skfitter")
# ready-made recipe -> illustrative project made with the same settings (tools/qe_2d, tools/qe_f_material)
REFERENCE = {"hbn": "hbn-valley", "graphene_soc": "graphene-soc", "graphene_hbn": "graphene-on-hbn",
             "ce": "cerium-f", "ceo2": "ceria-f"}
WINDOW_EV = 5.0                     # bands compared within E_F +- this


# ---------------------------------------------------------------------------------------------- reading a run
class Run:
    """The files of one run, from a zip or a folder: name -> text (or bytes for nothing)."""

    def __init__(self, path: str):
        self.path = path
        self.files = {}
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    base = os.path.basename(n)
                    if base:
                        self.files[base] = z.read(n).decode("utf-8", errors="replace")
        else:
            for n in os.listdir(path):
                p = os.path.join(path, n)
                if os.path.isfile(p) and os.path.getsize(p) < 200e6:
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        self.files[n] = fh.read()

    def get(self, *names):
        for n in names:
            for k, v in self.files.items():
                if k == n or k.endswith("_" + n):          # <seed>_qe_bands.xml from the project's files
                    return v
        return None


def find_runs(paths) -> list:
    out = []
    for p in paths:
        p = os.path.expanduser(p)
        if os.path.isfile(p) and zipfile.is_zipfile(p):
            out.append(p)
        elif os.path.isdir(p):
            if os.path.isfile(os.path.join(p, "qe_run.json")):
                out.append(p)
            else:
                for n in sorted(os.listdir(p)):
                    q = os.path.join(p, n)
                    if (os.path.isfile(q) and n.endswith(".zip") and zipfile.is_zipfile(q)) or \
                            os.path.isfile(os.path.join(q, "qe_run.json")):
                        out.append(q)
        else:
            print(f"skipped (not a run zip or folder): {p}", file=sys.stderr)
    return out


def fermi(text: str):
    num = r"([-+]?\d+\.\d*)"
    best = None
    for pat in (rf"the Fermi energy is\s+{num}\s*ev", rf"the spin up/dw Fermi energies are\s+{num}\s+{num}",
                rf"highest occupied, lowest unoccupied level \(ev\):\s+{num}\s+{num}",
                rf"highest occupied level \(ev\):\s+{num}"):
        for m in re.finditer(pat, text or "", flags=re.I):
            vals = [float(g) for g in m.groups()]
            v = sum(vals) / len(vals) if "up/dw" in pat else vals[0]
            if best is None or m.start() > best[0]:
                best = (m.start(), v)
    return best[1] if best else None


def bands_from_xml(text: str):
    """(eigenvalues (nk, nb) in eV, lsda, noncolin) of a data-file-schema.xml."""
    root = ET.fromstring(text)
    bs = root.find("output/band_structure")
    eig = np.array([[float(x) for x in k.find("eigenvalues").text.split()] for k in bs.findall("ks_energies")])
    flag = lambda tag: (bs.findtext(tag) or "false").strip().lower() == "true"
    return eig * HARTREE_EV, flag("lsda"), flag("noncolin")


def bands_from_out(text: str):
    """Eigenvalues (nk, nb) in eV from pw.x's bands output (no spin-polarised runs)."""
    if not text or "SPIN UP" in text:
        return None
    part = text.split("End of band structure calculation")[-1]
    chunks = part.split("bands (ev):")[1:]
    rows = []
    for c in chunks:
        vals = []
        for line in c.splitlines():
            if re.search(r"[A-Za-z]", line):
                if vals:
                    break
                continue
            vals += [float(x) for x in re.findall(r"-?\d+\.\d+", line)]
        rows.append(vals)
    if not rows or len({len(r) for r in rows}) != 1:
        return None
    return np.array(rows)


def template_of(recipe, name):
    names = {t["name"]: t["id"] for t in Q.list_templates()}
    tid = names.get((recipe or {}).get("name") or name)
    if tid is None:
        return None, False
    same = recipe is None or Q.normalize(recipe)[0] == Q.normalize(Q.load_template(tid))[0]
    return tid, same


# ---------------------------------------------------------------------------------------------- one run
def look_at(path: str, library=None, window=WINDOW_EV) -> dict:
    run = Run(path)
    r = {"run": os.path.basename(path.rstrip("/\\")), "path": path, "notes": []}
    summary = json.loads(run.get("qe_run.json") or "{}")
    recipe_text = run.get("recipe.yaml")
    recipe = Q.load_recipe(recipe_text, "yaml") if recipe_text else None
    tid, same = template_of(recipe, summary.get("recipe"))
    if recipe is None and tid:
        recipe = Q.load_template(tid)
    r.update({"recipe": (recipe or {}).get("name") or summary.get("recipe"), "template": tid,
              "template_unchanged": same, "qe_version": summary.get("qe_version"),
              "nprocs": summary.get("nprocs"), "mpi_fallback": summary.get("mpi_fallback"),
              "steps_s": {k: v.get("seconds") for k, v in (summary.get("steps") or {}).items()},
              "scf_iterations": (summary.get("steps") or {}).get("scf", {}).get("iterations"),
              "seconds": summary.get("seconds"), "warnings": summary.get("warnings") or []})
    if not summary:
        r["notes"].append("no qe_run.json: not a finished run")
    if tid and not same:
        r["notes"].append(f"the recipe differs from the ready-made '{tid}': bands compared anyway")
    if recipe is not None:
        try:
            est = Q.estimate_size(recipe, library)
            r["estimate"] = {k: est.get(k) for k in ("atoms", "plane_waves", "kpoints_scf", "kpoints_scf_irr",
                                                     "kpoints_bands", "bands", "fft_smooth", "memory_mb", "work",
                                                     "serial_seconds")}
            rough = Q.rough_seconds(est, r["nprocs"] or 1)
            if rough and r["seconds"]:
                r["rough_s"] = round(rough, 1)
                r["actual_over_rough"] = round(r["seconds"] / r["rough_s"], 2)
        except Exception as exc:  # noqa: BLE001 - a report, not a check
            r["notes"].append(f"no size estimate: {exc}")
    # bands of this run
    xml = run.get("qe_bands.xml")
    eig = None
    if xml:
        eig, lsda, _ = bands_from_xml(xml)
    else:
        eig = bands_from_out(run.get("bands.out"))
        if eig is None:
            r["notes"].append("no qe_bands.xml and bands.out could not be read: bands not compared")
    ef = fermi(run.get("qe_scf.out"))
    r["fermi_eV"] = ef
    if eig is not None:
        r["kpoints"], r["nbands"] = eig.shape
        r["gap_eV"] = summary.get("gap_eV")
    ref_dir = os.path.join(EXAMPLES, REFERENCE.get(tid or "", "-"))
    if eig is not None and ef is not None and os.path.isfile(os.path.join(ref_dir, "qe_bands.xml")):
        with open(os.path.join(ref_dir, "qe_bands.xml"), encoding="utf-8") as fh:
            ref, _, _ = bands_from_xml(fh.read())
        with open(os.path.join(ref_dir, "qe_scf.out"), encoding="utf-8", errors="replace") as fh:
            ref_ef = fermi(fh.read())
        cmp = {"project": os.path.basename(ref_dir), "project_fermi_eV": ref_ef}
        if ref.shape[0] != eig.shape[0]:
            cmp["problem"] = f"different k-paths: {eig.shape[0]} k-points here, {ref.shape[0]} in the project"
        else:
            nb = min(ref.shape[1], eig.shape[1])
            a, b = eig[:, :nb] - ef, ref[:, :nb] - ref_ef
            inwin = np.abs(b) <= window
            d = np.abs(a - b)
            cmp.update({"bands_compared": nb, "window_eV": window,
                        "max_diff_eV": float(d[inwin].max()) if inwin.any() else None,
                        "mean_diff_eV": float(d[inwin].mean()) if inwin.any() else None,
                        "max_diff_all_eV": float(d.max()),
                        "fermi_shift_eV": float(ef - ref_ef) if ref_ef is not None else None})
        r["reference"] = cmp
    return r


# ---------------------------------------------------------------------------------------------- the report
def fit_rough(results):
    """How far the run-time model is off: the geometric mean of real / model over the runs (multiply
    prayoga_dft.qe.TIME_PER_WORK_S by it), the spread, and - from recipes run on different numbers of processes - the
    parallel exponent p in time ~ 1 / nprocs ** p (prayoga_dft.qe.TIME_PARALLEL_EXP)."""
    ok = [r for r in results if r.get("actual_over_rough") and not r.get("mpi_fallback")]
    if not ok:
        return None
    ratios = np.array([r["actual_over_rough"] for r in ok])
    out = {"runs": len(ok), "factor": float(np.exp(np.log(ratios).mean())), "spread_min": float(ratios.min()),
           "spread_max": float(ratios.max()), "TIME_PER_WORK_S": Q.TIME_PER_WORK_S,
           "TIME_PARALLEL_EXP": Q.TIME_PARALLEL_EXP, "speedup": []}
    by_recipe = {}
    for r in ok:
        if r.get("template_unchanged") is not False:
            by_recipe.setdefault(r["recipe"], {}).setdefault(int(r["nprocs"] or 1), []).append(
                r["seconds"] - Q.TIME_BASE_S)
    exps = []
    for name, d in by_recipe.items():
        if len(d) < 2:
            continue
        n = np.array(sorted(d))
        t = np.array([min(d[k]) for k in n])
        slope = float(np.polyfit(np.log(n), np.log(np.maximum(t, 1e-3)), 1)[0])
        exps.append(-slope)
        out["speedup"].append({"recipe": name, "seconds": {int(k): round(float(v), 1) for k, v in zip(n, t)},
                               "exponent": round(-slope, 2)})
    if exps:
        out["parallel_exp"] = float(np.mean(exps))
    return out


def fmt(v, f="{:.4f}"):
    return "-" if v is None else (f.format(v) if isinstance(v, (int, float)) else str(v))


def markdown(results, fit, tol) -> str:
    L = ["# QE-5 pilot: runs", "", "| run | recipe | QE | procs | scf / bands / projwfc (s) | total (s) | rough (s) | "
         "real / rough | E_F (eV) | gap (eV) | bands vs project |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        st = r["steps_s"]
        procs = fmt(r["nprocs"], "{}") + (" (MPI fell back to 1)" if r.get("mpi_fallback") else "")
        ref = r.get("reference")
        if not ref:
            verdict = "-"
        elif ref.get("problem"):
            verdict = "PROBLEM: " + ref["problem"]
        else:
            ok = ref["max_diff_eV"] is not None and ref["max_diff_eV"] <= tol
            verdict = (f"{'OK' if ok else 'DIFFERENT'}: max {ref['max_diff_eV']:.4f} eV, mean {ref['mean_diff_eV']:.5f}"
                       f" eV within E_F +-{ref['window_eV']:g} eV ({ref['project']})")
        L.append(f"| {r['run']} | {r['recipe']} | {fmt(r['qe_version'], '{}')} | {procs} | "
                 f"{fmt(st.get('scf'), '{}')} / {fmt(st.get('bands'), '{}')} / {fmt(st.get('projwfc'), '{}')} | "
                 f"{fmt(r['seconds'], '{}')} | {fmt(r.get('rough_s'), '{}')} | {fmt(r.get('actual_over_rough'), '{}')} | "
                 f"{fmt(r.get('fermi_eV'))} | {fmt(r.get('gap_eV'))} | {verdict} |")
    L += ["", "## Notes and warnings", ""]
    for r in results:
        for n in r["notes"] + [f"QE: {w}" for w in r["warnings"]]:
            L.append(f"- {r['run']}: {n}")
    L += ["", "## Run-time model (prayoga_dft.qe.rough_seconds)", ""]
    if fit:
        L.append(f"Real / model: {fit['factor']:.2f} on average over {fit['runs']} run(s), between "
                 f"{fit['spread_min']:.2f} and {fit['spread_max']:.2f}. A calibrated TIME_PER_WORK_S would be "
                 f"{fit['TIME_PER_WORK_S'] * fit['factor']:.3g} (now {fit['TIME_PER_WORK_S']:.3g}).")
        for sp in fit["speedup"]:
            times = ", ".join(f"{k} proc: {v:g} s" for k, v in sp["seconds"].items())
            L.append(f"- {sp['recipe']}: {times} -> time ~ 1 / nprocs^{sp['exponent']}")
        if "parallel_exp" in fit:
            L.append(f"Parallel exponent from these runs: {fit['parallel_exp']:.2f} (TIME_PARALLEL_EXP now "
                     f"{fit['TIME_PARALLEL_EXP']}).")
        else:
            L.append("No recipe was run on different numbers of processes (checklist A8): the parallel exponent is "
                     "not measured.")
    else:
        L.append("No run with both a time and a size estimate (runs where MPI fell back are left out).")
    L += ["", "## Sizes", "", "| run | atoms | plane waves | SCF k (mesh / after symmetry) | path k | bands | smooth FFT | "
          "memory (MB) | 1-process time (model, s) |", "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        e = r.get("estimate") or {}
        L.append(f"| {r['run']} | {fmt(e.get('atoms'), '{}')} | {fmt(e.get('plane_waves'), '{}')} | "
                 f"{fmt(e.get('kpoints_scf'), '{}')} / {fmt(e.get('kpoints_scf_irr'), '{}')} | "
                 f"{fmt(e.get('kpoints_bands'), '{}')} | {fmt(e.get('bands'), '{}')} | "
                 f"{'x'.join(map(str, e['fft_smooth'])) if e.get('fft_smooth') else '-'} | "
                 f"{fmt(e.get('memory_mb'), '{}')} | {fmt(e.get('serial_seconds'), '{}')} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 tools/qe_pilot/report.py", description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+", help="run zips (<seed>_qe_run.zip), work folders, or folders holding them")
    ap.add_argument("--library", nargs="*", default=[os.path.join(ROOT, "deploy", "pseudo")],
                    help="pseudopotential folder(s), for the size estimate when a recipe leaves nbnd to the server")
    ap.add_argument("--tolerance", type=float, default=0.01, help="bands agree within this (eV, default 0.01)")
    ap.add_argument("--window", type=float, default=WINDOW_EV, help="compare bands within E_F +- this (eV)")
    ap.add_argument("--out", help="folder for report.md and report.json")
    a = ap.parse_args(argv)
    lib = None
    try:
        from prayoga_dft.qe_library import PseudoLibrary
        folders = [f for f in a.library if os.path.isdir(os.path.expanduser(f))]
        lib = PseudoLibrary(folders) if folders else None
        if lib is not None and len(lib) == 0:
            lib = None
    except Exception:  # noqa: BLE001
        lib = None
    paths = find_runs(a.runs)
    if not paths:
        print("no runs found", file=sys.stderr)
        return 2
    results = [look_at(p, lib, a.window) for p in paths]
    fit = fit_rough(results)
    md = markdown(results, fit, a.tolerance)
    print(md)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "report.md"), "w", encoding="utf-8") as fh:
            fh.write(md)
        with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as fh:
            json.dump({"runs": results, "rough_time_fit": fit}, fh, indent=1, default=str)
        print(f"written: {os.path.join(a.out, 'report.md')}, report.json")
    bad = [r for r in results if (r.get("reference") or {}).get("problem")
           or ((r.get("reference") or {}).get("max_diff_eV") or 0) > a.tolerance]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
