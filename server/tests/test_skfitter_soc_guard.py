# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Spin-orbit coupling only on a DFT run that can carry it (testing-log issue 23, skfitter-open-issues S1): a run
without spin-orbit coupling whose bands are spin-degenerate - non-magnetic (hBN) or collinear spin-polarised with
identical up and down bands (a compensated antiferromagnet) - is refused: by SKFitter 1.1.3 in the model /
fit / load jobs (its SOC_WITHOUT_SOC_DATA error), and by PRAYOGA's own message on the set-up page before a job runs.
SKFitter 1.1.2 counted its band window wrongly (empty conduction bands for hBN, no bands for a compensated magnet).
Runs with spin-orbit coupling and collinear magnets with spin-split bands keep it (warned)."""
import os
import shutil
import tempfile

import pytest

from conftest import ROOT, upload
from prayoga_server.products import skfitter as K

MSG = ("Spin-orbit needs a DFT run with spin-orbit (noncollinear). This run has none; turn spin-orbit off or use an "
       "SOC run.")
HBN = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
HBN_FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_projwfc": "qe_projwfc_up"}
HBN_CFG = {"orbital_config": {"B": ["pz"], "N": ["pz"]}, "magnetic_orbitals": {}, "n_bands_below": 1,
           "n_bands_above": 1, "n_neighbors": 3, "include_soc": True}


@pytest.mark.parametrize("meta, soc, refused", [
    ({"soc": False, "magnetic": False}, True, True),        # non-magnetic, or up = down (hBN, a compensated AFM)
    ({"soc": False, "magnetic": False}, False, False),      # spin-orbit off: nothing to refuse
    ({"soc": True, "magnetic": False}, True, False),        # a noncollinear run with spin-orbit (graphene-soc, Pt)
    ({"soc": False, "magnetic": True}, True, False),        # spin-split collinear bands (Iron-Magnetic adds λ)
])
def test_rule(meta, soc, refused):
    cfg = {"include_soc": soc}
    assert K.soc_error(meta, cfg) == (MSG if refused else "")
    assert not hasattr(K, "check_soc")                        # the jobs leave the refusal to SKFitter 1.1.3


WARN = "λ is not determined by this DFT run (no spin-orbit)"
IRON = os.path.join(ROOT, "examples", "skfitter", "iron-magnetic")


@pytest.mark.parametrize("meta, soc, warned", [
    ({"soc": False, "magnetic": True}, True, True),         # collinear magnet without spin-orbit: allowed, warned
    ({"soc": False, "magnetic": True}, False, False),
    ({"soc": True, "magnetic": False}, True, False),        # a run with spin-orbit coupling determines λ
    ({"soc": False, "magnetic": False}, True, False),       # refused (the error), not warned
])
def test_warning_rule(meta, soc, warned):
    cfg = {"include_soc": soc}
    assert K.soc_warning(meta, cfg) == (WARN if warned else "")


@pytest.mark.skipif(not os.path.isfile(os.path.join(IRON, "vasprun.xml")), reason="no Iron-Magnetic data")
def test_iron_magnetic_is_warned_not_refused():
    """Iron-Magnetic: VASP collinear spin-polarised, no spin-orbit (no LSORBIT), spin-split bands; its set-up adds
    spin-orbit coupling with λ(Fe, d) fixed at 60 meV. The window is right (up and down merged) - warned, allowed."""
    import json
    ex = json.load(open(os.path.join(IRON, "example.json")))
    tmp = tempfile.mkdtemp(prefix="iron-")
    try:
        for f in os.listdir(IRON):
            shutil.copy(os.path.join(IRON, f), tmp)
        J = K._J()
        dft = J.prepare_project(tmp, ex["code"], {r: os.path.join(tmp, n) for r, n in ex["files"].items()},
                                lambda *_: None, lambda *_: None)
        m = dft["meta"]
        assert not m["soc"] and m["magnetic"]
        cfg = K.normalize_cfg(dict(ex["cfg"]), m["elements"],
                              len(m["sites"]))
        assert cfg["include_soc"]
        view = K.setup_view(dft, cfg)
        assert view["soc_error"] == "" and view["soc_warning"] == WARN and view["window"]["count"] > 0
        J = K._J()
        with J.captured(lambda *_: None), pytest.warns(UserWarning, match="λ is not determined"):
            J.build_fitter(cfg, tmp)                         # SKFitter 1.1.3: warned, not refused
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


@pytest.mark.skipif(not os.path.isdir(HBN), reason="no hBN-Valley data")
def test_hbn_set_up_and_jobs_refuse_spin_orbit(client, alice):
    project = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "hBN SOC"}).json()["id"]
    ids = {}
    for role, name in HBN_FILES.items():
        with open(os.path.join(HBN, name), "rb") as fh:
            ids[role] = upload(client, alice, project, name=name, data=fh.read()).json()["id"]
    dft = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "espresso", "files": ids}, "seed": "hbn"})
    assert dft["status"] == "succeeded", dft
    meta = dft["result"]["meta"]
    assert not meta["soc"] and not meta["magnetic"]
    # the set-up check: the message, no band window (before: bands 7-10 at +5.8 ... +15.9 eV, all empty)
    view = client.post("/api/skfitter/setup", headers=alice, json={"job_id": dft["id"], "cfg": HBN_CFG}).json()
    assert view["soc_error"] == MSG and view["window"] is None
    view = client.post("/api/skfitter/setup", headers=alice,
                       json={"job_id": dft["id"], "cfg": dict(HBN_CFG, include_soc=False)}).json()
    assert view["soc_error"] == "" and (view["window"]["first"], view["window"]["last"]) == (3, 4)
    # the model job: SKFitter 1.1.3 refuses it (a set-up sent past the page)
    model = submit(client, alice, project, "skfitter.model",
                   {"dft": dft["result"]["dft"], "elements": meta["elements"], "cfg": HBN_CFG})
    assert model["status"] == "failed" and "spin-orbit needs a DFT run with spin-orbit" in (model["error"] or "")
    ok = submit(client, alice, project, "skfitter.model",
                {"dft": dft["result"]["dft"], "elements": meta["elements"], "cfg": dict(HBN_CFG, include_soc=False)})
    assert ok["status"] == "succeeded", ok
