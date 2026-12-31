# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A restart (restart = wannierise) appends its run to the .wout: the geometry, the final state and the localisation
are read from the last run, the disentanglement from the run it restarts (a restart does not repeat it).

Before: the atoms were read twice (every atom with a copy 0 Å away), so the quality report's "shortest bond" was 0
and every spread and centre was flagged; the localisation was judged on the first run. Copper (d + s) example.
"""
import gzip
import os
import re
import sys

import numpy as np

import _paths

sys.path.insert(0, os.path.join(_paths.ROOT, "wannier"))
CU = os.path.join(_paths.ROOT, "examples", "wannier", "wannier-copper-ds", "wannier", "copper.wout.gz")
_NUM = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[EeDd][-+]?\d+)?"


def _restart_of(text):
    """What a restart appends: the header and the final state again, no disentanglement, a localisation that ends
    unconverged (every change 1e-3, no '<<<' line)."""
    lines = [ln for ln in text.splitlines(keepends=True) if "<-- DIS" not in ln and "<<<" not in ln]
    out = "".join(lines)
    return re.sub(rf"^(\s*\d+\s+)({_NUM})(\s+{_NUM}\s+{_NUM}\s+{_NUM}\s+<-- CONV)", r"\g<1>0.100E-02\3", out, flags=re.M)


def test_appended_restart_wout():
    from prayoga_tb.wannier90 import parse_wout, wout_runs
    from prayoga_wannier import files as F
    from prayoga_wannier.quality import shortest_bond
    first = gzip.open(CU, "rt").read()
    second = _restart_of(first)
    both = first + second
    assert len(wout_runs(first)) == 1 and len(wout_runs(both)) == 2 and wout_runs(both)[1].strip() == second.strip()
    g1, g2 = parse_wout(first), parse_wout(both)
    assert g2["species"] == g1["species"] == ["Cu"]                 # the atoms once, not twice
    assert shortest_bond(g2["lattice"], g2["cart"]) > 2.0           # fcc Cu: 2.5 Å (was 0)
    assert np.allclose(g2["centres"], g1["centres"])
    s1, s2 = F.parse_wout_summary(first), F.parse_wout_summary(both)
    assert s1["runs"] == 1 and not s1["dis_from_previous_run"] and s1["converged"] and s1["dis_converged"]
    assert s2["runs"] == 2 and s2["dis_from_previous_run"]
    assert s2["disentanglement"] == s1["disentanglement"] and s2["dis_converged"] is True
    assert len(s2["localisation"]) == len(s1["localisation"])        # the restart's iterations only
    assert s2["converged"] is False                                    # judged on the restart, not the first run
    assert len(s2["wannier"]) == len(s1["wannier"])


def test_restart_progress_reads_only_the_new_run(tmp_path):
    from prayoga_wannier import files as F
    p = tmp_path / "cu.wout"
    p.write_text(gzip.open(CU, "rt").read())
    old = F.WoutWatch(str(p), 0, 50)
    assert "localisation: iteration" in old.update()[1]              # the whole file: the first run's last iteration
    w = F.WoutWatch(str(p), 0, 50, from_end=True)
    assert w.update()[1] == "wannier90.x: starting"
    with open(p, "a") as fh:
        fh.write("      7     0.100E-02     0.200E-01       12.3456789     1.00  <-- CONV\n")
    assert w.update()[1] == "localisation: iteration 7, spread 12.3457"


def test_quality_report_of_a_restart():
    """The whole report on the appended .wout: no spread / centre warnings from a 0 Å 'bond'; a disentanglement that
    did not converge in the restarted run is reported as that run's, with advice a restart can follow."""
    from prayoga_tb.wannier90 import from_wannier, parse_wout
    from prayoga_wannier import files as F
    from prayoga_wannier.quality import quality_report
    d = os.path.dirname(CU)
    read = lambda n: gzip.open(os.path.join(d, n), "rt").read()  # noqa: E731
    first = read("copper.wout.gz")
    both = first + _restart_of(first)
    hr, ws = read("copper_hr.dat.gz"), read("copper_wsvec.dat.gz")
    model = from_wannier(hr, wout=both, wsvec=ws)
    geo = parse_wout(both)
    assert model.n_sites == 1
    st = {"lattice": geo["lattice"], "cart": geo["cart"]}
    rep = quality_report(model, hr_text=hr, wout_summary=F.parse_wout_summary(both), structure=st, wsvec_text=ws)
    once = quality_report(model, hr_text=hr, wout_summary=F.parse_wout_summary(first), structure=st, wsvec_text=ws)
    codes = [w["code"] for w in rep["warnings"]]
    assert rep["shortest_bond"] == once["shortest_bond"] > 2.0
    # the same spread / centre findings as the single run (copper's interstitial s functions), not all 18 functions
    assert [w for w in rep["warnings"] if w["code"] in ("spread.large", "centres.far")] == \
        [w for w in once["warnings"] if w["code"] in ("spread.large", "centres.far")]
    assert "loc.not_converged" in codes and "dis.not_converged" not in codes      # the restart's own localisation
    unconverged = first.replace("Disentanglement convergence criteria satisfied", "Disentanglement convergence criteria not satisfied")
    s = F.parse_wout_summary(unconverged + _restart_of(unconverged))
    rep = quality_report(model, hr_text=hr, wout_summary=s, structure=st, wsvec_text=ws)
    msg = next(w["message"] for w in rep["warnings"] if w["code"] == "dis.not_converged")
    assert "the run this one restarts" in msg and "run again with a larger iterations.disentangle" in msg
    rep = quality_report(model, hr_text=hr, wout_summary=F.parse_wout_summary(unconverged), structure=st, wsvec_text=ws)
    msg = next(w["message"] for w in rep["warnings"] if w["code"] == "dis.not_converged")
    assert "continues only the localisation" in msg and "keeps the DFT steps" not in msg
