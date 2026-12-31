# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Run an NEGF Transport job from the command line.

    python -m prayoga_negf spec.json [-o results]        # writes results/<run id>/ (see prayoga_negf.jobs)
    python -m prayoga_negf --check spec.json             # validate only, print the device size
"""
import argparse
import json
import sys


def main(argv=None) -> int:
    try:                                                   # σ, Å, ... on a Windows console (cp1252)
        from prayoga_tb.console import utf8_stdio
        utf8_stdio()
    except ImportError:
        pass
    ap = argparse.ArgumentParser(prog="python -m prayoga_negf", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", help="job spec (JSON)")
    ap.add_argument("-o", "--out", default="negf_results", help="output folder (default negf_results)")
    ap.add_argument("--check", action="store_true", help="validate the spec and report the device size only")
    a = ap.parse_args(argv)
    from .jobs import device_orbitals, load_model, run_job, validate_spec
    with open(a.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    s, errs = validate_spec(spec)
    if errs:
        print("Invalid spec:\n  " + "\n  ".join(errs), file=sys.stderr)
        return 2
    if a.check:
        print(f"OK: {s['calculation']}, {device_orbitals(load_model(s), s)} orbitals in the scattering region")
        return 0

    def progress(done, total):
        print(f"\r  {done}/{total}", end="", flush=True)
    r = run_job(s, a.out, progress=progress)
    print(f"\n{r['out_dir']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
