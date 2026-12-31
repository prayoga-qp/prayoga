# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Command line of the Wannier engine.

    python -m prayoga_wannier check  recipe.yaml                    # the issues (structure from source.qe_recipe)
    python -m prayoga_wannier win    recipe.yaml --efermi 6.2       # the .win it would write
    python -m prayoga_wannier run    recipe.yaml --out run1 --library ~/qe/pseudo --np 4      # route A
    python -m prayoga_wannier files  si.win --amn si.amn.gz --mmn si.mmn.gz --eig si.eig.gz --efermi 6.5 --out run2
    python -m prayoga_wannier restart run1 --localise 1000         # more iterations from the .chk
    python -m prayoga_wannier report run1                           # the summary and the warnings
    python -m prayoga_wannier import-check fe_wannier_export.zip    # can this run be imported? (importer.py)
    python -m prayoga_wannier import-check fe_wannier_run.zip fe_postw90_files.zip --efermi 18.0 --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def _structure(norm):
    q = norm["source"].get("qe_recipe")
    if q is None:
        return None
    import prayoga_dft.qe as Q
    from .runner import qe_structure
    return qe_structure(Q.load_template(q) if isinstance(q, str) else q)


def _print_issues(issues) -> int:
    for i in issues:
        print(f"{i.level:7s} {i.where}: {i.message}")
    n = sum(1 for i in issues if i.level == "error")
    print("OK" if not n else f"{n} error(s)")
    return 1 if n else 0


def _report(summary: dict) -> None:
    print(f"route {summary.get('route')}, Wannier90 {summary.get('wannier90_version')}, E_F {summary.get('efermi_eV')}"
          f" eV, {summary.get('num_wann')} Wannier functions per channel, {summary.get('total_s')} s")
    for s in summary["seeds"]:
        q, w = summary["quality"][s], summary["wout"][s]
        sp = q["spreads"]
        print(f"  {s}: Omega {sp.get('Total', float('nan')):.4f} Å² (I {sp.get('I', float('nan')):.4f}, "
              f"D {sp.get('D', float('nan')):.4f}, OD {sp.get('OD', float('nan')):.4f}); converged: "
              f"localisation {w.get('converged')}, disentanglement {w.get('dis_converged')}")
        for name in ("band_error_path", "band_error_mesh"):
            e = q.get(name)
            if e and e.get("max") is not None:
                print(f"    {name}: largest {e['max'] * 1000:.2f} meV, RMS {e['rms'] * 1000:.2f} meV ({e['states']} states)")
        loc = q["locality"]
        print(f"    hoppings above {loc['cutoff'] * 1000:g} meV reach {loc['range_for_cutoff']:.2f} Å; at the edge "
              f"{loc['edge_hopping'] * 1000:.2f} meV")
    for w in summary.get("warnings", []):
        print("  warning:", w)


def main(argv=None) -> int:
    try:                                                   # σ, Å, ... on a Windows console (cp1252)
        from prayoga_tb.console import utf8_stdio
        utf8_stdio()
    except ImportError:
        pass
    from . import recipe as RC
    ap = argparse.ArgumentParser(prog="python -m prayoga_wannier", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check"); p.add_argument("recipe")
    p = sub.add_parser("win"); p.add_argument("recipe"); p.add_argument("--efermi", type=float, default=0.0)
    p = sub.add_parser("run"); p.add_argument("recipe"); p.add_argument("--out", required=True)
    p.add_argument("--library", nargs="+", required=True); p.add_argument("--np", type=int, default=1)
    p.add_argument("--timeout", type=float); p.add_argument("--keep-interface", action="store_true")
    p = sub.add_parser("files"); p.add_argument("win"); p.add_argument("--amn", required=True)
    p.add_argument("--mmn", required=True); p.add_argument("--eig", required=True)
    p.add_argument("--efermi", type=float, default=0.0); p.add_argument("--seed", default="wannier")
    p.add_argument("--out", required=True)
    p = sub.add_parser("restart"); p.add_argument("workdir"); p.add_argument("--localise", type=int, default=500)
    p = sub.add_parser("report"); p.add_argument("workdir")
    p = sub.add_parser("import-check", help="check zips of a Wannier run made elsewhere before importing them")
    p.add_argument("files", nargs="+"); p.add_argument("--efermi", type=float); p.add_argument("--seed")
    p.add_argument("--json", action="store_true", help="the whole report as JSON")
    p.add_argument("--keep", help="write the files an import keeps to this folder")
    a = ap.parse_args(argv)

    progress = lambda f, m: print(f"[{f * 100:5.1f} %] {m}", flush=True)  # noqa: E731
    if a.cmd == "check":
        norm, _ = RC.normalize(RC.load_recipe(a.recipe))
        return _print_issues(RC.check_recipe(RC.load_recipe(a.recipe), structure=_structure(norm)))
    if a.cmd == "win":
        from .win import write_win
        rec = RC.load_recipe(a.recipe)
        norm, issues = RC.normalize(rec)
        st = _structure(norm)
        if st is None:
            print("the .win needs the structure: give source.qe_recipe", file=sys.stderr)
            return 2
        sys.stdout.write(write_win(norm, st, efermi=a.efermi))
        return 0
    if a.cmd == "run":
        from prayoga_dft.qe_library import PseudoLibrary
        from .runner import run
        r = run(RC.load_recipe(a.recipe), a.out, library=PseudoLibrary(a.library), nprocs=a.np, timeout_s=a.timeout,
                progress=progress, log=print, keep_interface=a.keep_interface)
        _report(r.summary)
        return 0
    if a.cmd == "files":
        from .runner import run_files
        with open(a.win, encoding="utf-8") as fh:
            win = fh.read()
        r = run_files(win, {"amn": a.amn, "mmn": a.mmn, "eig": a.eig}, a.out, seed=a.seed, efermi=a.efermi,
                      progress=progress, log=print)
        _report(r.summary)
        return 0
    if a.cmd == "restart":
        from .runner import restart
        _report(restart(a.workdir, more_iterations={"localise": a.localise}, progress=progress, log=print).summary)
        return 0
    if a.cmd == "import-check":
        import tempfile
        from . import importer as IM
        with tempfile.TemporaryDirectory(prefix="prayoga-import-") as tmp:
            rep = IM.inspect(a.files, workdir=tmp, efermi=a.efermi, seed=a.seed)
            try:
                if a.keep and rep["verdict"] != "refuse":
                    IM.materialise(rep, a.keep)
                if a.json:
                    print(json.dumps(IM.public(rep), indent=1, default=str))
                else:
                    print("\n".join(IM.report_lines(rep)))
            finally:
                IM.close(rep)
        return 1 if rep["verdict"] == "refuse" else 0
    if a.cmd == "report":
        with open(os.path.join(a.workdir, "wannier_summary.json"), encoding="utf-8") as fh:
            _report(json.load(fh))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
