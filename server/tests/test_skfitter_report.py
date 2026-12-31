# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase C2: the fit report panel (audit bug 7) - report_extra of the fit and load jobs: gaps near E_F, the smallest
overlap eigenvalue, the parameters at a bound, stopped, wall time (off-path k-points and the spin texture:
test_skfitter_side_data); and audit bug 11: a cancelled job leaves no project lock behind."""
import os

import pytest

from prayoga_server.products import skfitter as K

SMALL = {"method": "ls", "n_starts": 1, "refine_max_nfev": 20, "seed": 0}


def submit(client, h, project, kind, params):
    r = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})
    assert r.status_code < 300, r.text
    return r.json()


@pytest.fixture
def hbn(client, alice):
    p = client.post("/api/examples/hbn-valley/open", headers=alice).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, alice, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": "hbn"})
    assert dft["status"] == "succeeded", dft
    return p["id"], {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": mem["cfg"]}


def test_report_of_a_non_orthogonal_fit(client, alice, hbn):
    project, ref = hbn
    assert ref["cfg"]["non_orthogonal"]
    fit = submit(client, alice, project, "skfitter.fit", dict(ref, opts=SMALL, initial={}, bounds={}, seed="hbn"))
    assert fit["status"] == "succeeded", fit
    res = fit["result"]
    rx = res["report_extra"]
    assert rx["n_params"] == len(res["rows"]) and rx["stopped"] is False and rx["wall_s"] > 0
    assert rx["at_bounds"] == [r["key"] for r in res["rows"] if r["at_bound"]]
    assert set(rx["overlap_min_eig"]) == {"path", "bz"} and 0 < rx["overlap_min_eig"]["bz"] <= 1.0
    g = rx["gaps_near_fermi"]
    assert set(g) == {"rms_meV", "median_relative", "n_pairs"} and g["n_pairs"] >= 0
    assert rx["extra_kpoints"] is None and rx["spin_texture"] is None
    assert res["spin_bands"] is None                                     # a spinless model: no spin view (C5)

    # "Use saved parameters": the same report, no wall time of a fit
    load = submit(client, alice, project, "skfitter.load", dict(ref, param_file=res["param_file"], seed="hbn"))
    assert load["status"] == "succeeded", load
    lx = load["result"]["report_extra"]
    assert lx["wall_s"] is None and lx["overlap_min_eig"] == rx["overlap_min_eig"] and lx["stopped"] is False


def test_stopped_fit_is_reported(client, alice, hbn, monkeypatch):
    from prayoga_server import jobs as JB
    project, ref = hbn
    calls = {"n": 0}

    def cancelled(self):
        calls["n"] += 1
        return calls["n"] > 25

    monkeypatch.setattr(JB.JobContext, "cancelled", cancelled)
    fit = submit(client, alice, project, "skfitter.fit", dict(ref, opts=dict(SMALL, n_starts=8, refine_max_nfev=300),
                                                              initial={}, bounds={}, seed="hbn"))
    assert fit["status"] == "succeeded", fit
    assert fit["result"]["report_extra"]["stopped"] is True and fit["result"]["cancelled"] is True


def test_a_cancelled_job_leaves_no_project_lock(tmp_path):
    """Audit bug 11: SKFitter's project_lock (held while the DFT inputs are copied and read) is released when the job is
    cancelled inside it (the engine's Cancelled is a BaseException)."""
    J = K._J()
    lock = tmp_path / ".skfitter.lock"
    with pytest.raises(J.Cancelled):
        with J.project_lock(str(tmp_path)):
            assert lock.exists()
            raise J.Cancelled()
    assert not lock.exists()
    with J.project_lock(str(tmp_path)):                 # and the next job takes it at once
        assert os.path.exists(lock)
    assert not lock.exists()


def test_report_parts_never_fail_the_fit():
    class Broken:
        non_orthogonal = True

        def _get_param_keys(self):
            return ["a", "b"]

        def gap_error_report(self):
            raise ValueError("no gaps")

        extra_error_report = spin_error_report = overlap_conditioning = gap_error_report

    rx = K.fit_report(Broken(), {"cancelled": True, "wall_s": 1.5}, ["a"])
    assert rx == {"n_params": 2, "at_bounds": ["a"], "stopped": True, "wall_s": 1.5, "gaps_near_fermi": None,
                  "extra_kpoints": None, "spin_texture": None, "overlap_min_eig": None}
    assert K._rounded({"x": float("nan"), "n": 3, "y": 0.123456}) == {"x": None, "n": 3, "y": 0.123}
