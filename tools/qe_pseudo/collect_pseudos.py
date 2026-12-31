# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Fill the server's pseudopotential library (deploy/pseudo by default) for "Generate with Quantum ESPRESSO".

Copies the UPF files the ready-made recipes use (dft/prayoga_dft/qe_recipes) from folders you already have, and,
with --download, fetches those that the Quantum ESPRESSO site hosts. --all copies every UPF file of the --from
folders (your whole collection), not only the recipes' files. Each file is checked (it must be a UPF file whose
element, valence and atomic wavefunctions can be read) before it is added; nothing in the library is overwritten.

    # in WSL, from the repository folder (files from your earlier Quantum ESPRESSO runs):
    python3 tools/qe_pseudo/collect_pseudos.py --from ~/qe/pseudo ~/qe_2d/pseudo
    # on a server with internet:
    python3 tools/qe_pseudo/collect_pseudos.py --download

Needs Python 3.8+ with numpy and pyyaml (prayoga_dft.qe reads the recipes).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "dft"))
import prayoga_dft.qe as Q  # noqa: E402

QE_SITE = "https://pseudopotentials.quantum-espresso.org/upf_files/"
# files that are not on the Quantum ESPRESSO site: where they come from
ELSEWHERE = {
    "Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf": "the SSSP library (Materials Cloud, SSSP efficiency / "
                                                            "precision PBE: https://www.materialscloud.org/discover/sssp)",
    "O.paw.pbe.z_6.ld1.psl.v0.1.upf": "the SSSP library (Materials Cloud, SSSP efficiency PBE: "
                                      "https://www.materialscloud.org/discover/sssp)",
}


def recipe_files() -> dict:
    """{pseudopotential file: [ready-made recipes using it]}."""
    out = {}
    for t in Q.list_templates():
        r = Q.load_template(t["id"])
        species = r.get("species") or {}
        items = species.values() if isinstance(species, dict) else species
        for sp in items:
            fn = sp.get("pseudo") if isinstance(sp, dict) else sp
            if fn:
                out.setdefault(fn, []).append(t["id"])
    return out


def usable(path: str) -> str:
    """'' if the file is a readable UPF file with atomic wavefunctions, else what is wrong with it."""
    try:
        info = Q.read_upf_info(path)
    except (OSError, ValueError) as exc:
        return f"cannot read it ({exc})"
    if not info.get("format"):
        return "not a UPF file"
    if not info.get("element") or info.get("z_valence") is None:
        return "no element / valence in its header"
    if not info.get("wavefunctions"):
        return "no atomic wavefunctions (projwfc.x cannot project with it) - added, but SKFitter gets no projections"
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fill the Quantum ESPRESSO pseudopotential library of the server.")
    ap.add_argument("--to", default=os.path.join(ROOT, "deploy", "pseudo"), help="the library (default deploy/pseudo)")
    ap.add_argument("--from", dest="sources", nargs="*", default=[], help="folders with UPF files you have")
    ap.add_argument("--download", action="store_true", help="download missing files from the Quantum ESPRESSO site")
    ap.add_argument("--all", action="store_true", help="copy every UPF file of the --from folders")
    a = ap.parse_args(argv)
    os.makedirs(a.to, exist_ok=True)
    have = {fn for fn in os.listdir(a.to) if fn.lower().endswith(".upf")}
    found = {}
    for d in a.sources:
        d = os.path.expanduser(d)
        if not os.path.isdir(d):
            print(f"no such folder: {d}")
            continue
        for fn in sorted(os.listdir(d)):
            if fn.lower().endswith(".upf") and fn not in found:
                found[fn] = os.path.join(d, fn)
    wanted = recipe_files()
    todo = sorted(set(wanted) | (set(found) if a.all else set()))
    added = 0
    print(f"library: {a.to}\n")
    for fn in todo:
        uses = ", ".join(wanted.get(fn, [])) or "your collection"
        if fn in have:
            print(f"  ok        {fn}  ({uses})")
            continue
        src, how = found.get(fn), "copied"
        tmp = None
        if src is None and a.download and fn not in ELSEWHERE:
            tmp = os.path.join(tempfile.mkdtemp(), fn)
            try:
                urllib.request.urlretrieve(QE_SITE + fn, tmp)
                src, how = tmp, "downloaded"
            except OSError as exc:
                print(f"  MISSING   {fn}  ({uses}): download failed ({exc})")
                continue
        if src is None:
            where = ELSEWHERE.get(fn, f"the Quantum ESPRESSO site ({QE_SITE}{fn}; or run with --download)")
            print(f"  MISSING   {fn}  ({uses}): get it from {where}, or give the folder that has it with --from")
            continue
        problem = usable(src)
        if problem and not problem.startswith("no atomic wavefunctions"):
            print(f"  SKIPPED   {fn}: {problem}")
            continue
        shutil.copyfile(src, os.path.join(a.to, fn))
        added += 1
        print(f"  {how:9s} {fn}  ({uses})" + (f"  - note: {problem}" if problem else ""))
        if tmp:
            shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    missing = [fn for fn in wanted if not os.path.isfile(os.path.join(a.to, fn))]
    print(f"\n{added} file(s) added; {len(wanted) - len(missing)} of {len(wanted)} files of the ready-made recipes "
          "are in the library." + (" The page picks them up at once (no restart)." if added else ""))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
