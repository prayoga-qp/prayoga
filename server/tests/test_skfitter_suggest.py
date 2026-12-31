# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase C1: "Suggest orbitals" - SKFitter's suggest_orbitals with its command line's glue (window, Fermi weights,
electrons per state, projected shells, symmetry groups, parameters per candidate) as the skfitter.suggest job."""
import pytest


def submit(client, h, project, kind, params):
    r = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})
    return r.json() if r.status_code < 300 else {"status": "refused", "code": r.status_code, "error": r.json().get("detail")}


def open_example(client, h, example_id):
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    return p, mem, dft


@pytest.fixture
def adv(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


def by_channel(res):
    return {c["channel"]: c for c in res["channels"]}


def test_hbn_pz_model_gets_the_missing_families(client, adv):
    p, mem, dft = open_example(client, adv, "hbn-valley")
    meta = dft["result"]["meta"]
    cfg = dict(mem["cfg"], orbital_config={"B": ["pz"], "N": ["pz"]}, n_bands_below=3, n_bands_above=2)
    job = submit(client, adv, p["id"], "skfitter.suggest",
                 {"dft": dft["result"]["dft"], "elements": meta["elements"], "cfg": cfg,
                  "opts": {"add_weight_at_fermi_bands": True, "fermi_weight": 10, "fermi_window": 1.0}})
    assert job["status"] == "succeeded", job
    r = job["result"]
    ch = by_channel(r)
    assert ch["B p"]["in_model"] and ch["N p"]["in_model"]            # pz counts as the p family
    assert sorted(r["model_channels"]) == ["B p", "N p"]
    missing = [c for c in r["candidates"] if max(ch[c]["absolute"], ch[c]["weighted"]) >= r["cutoff"]]
    assert missing, r["channels"]                                   # the sigma bands in the window need s
    assert set(missing) <= {"B s", "N s", "B d", "N d"}
    for c in missing:
        assert isinstance(ch[c]["extra_parameters"], int) and ch[c]["extra_parameters"] > 0
    for m, add in r["suggested"].items():                           # the set-up each method suggests
        new = r["suggested_config"][m]
        for c in add:
            el, f = c.split()
            assert f in new[el] and "pz" in new[el]
    assert r["weights"] == {"fermi_weight": 10.0, "fermi_window": 1.0} and r["electrons_per_state"] == 2.0
    assert r["band_numbers"][0] >= 1 and r["model_parameters"] > 0
    assert ch["B p"]["symmetry"]["groups"]                          # the split the crystal symmetry allows


def test_extra_site_is_kept_apart(client, adv):
    p, mem, dft = open_example(client, adv, "MnTe-altermagnet")
    meta = dft["result"]["meta"]
    cfg = dict(mem["cfg"], extra_sites={"X": [[0.5, 0.5, 0.5]]},
               orbital_config={**mem["cfg"]["orbital_config"], "X": ["s"]})
    job = submit(client, adv, p["id"], "skfitter.suggest",
                 {"dft": dft["result"]["dft"], "elements": meta["elements"], "cfg": cfg})
    assert job["status"] == "succeeded", job
    r = job["result"]
    assert r["extra_sites"] == {"X": ["s"]}
    assert not any(c["element"] == "X" for c in r["channels"])     # no DFT projections on a site that is not an atom
    assert r["electrons_per_state"] == 1.0                          # spin-split bands: one electron per state
    for new in r["suggested_config"].values():
        assert new["X"] == ["s"]


def test_bad_requests_are_refused(client, adv):
    p, mem, dft = open_example(client, adv, "hbn-valley")
    base = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": mem["cfg"]}
    for extra, msg in (({"cutoff": 1.5}, "cut-off"), ({"opts": {"fermi_weight": 0}}, "Fermi weight"),
                       ({"bogus": 1}, "unknown field")):
        r = submit(client, adv, p["id"], "skfitter.suggest", dict(base, **extra))
        assert r["status"] == "refused" and msg in str(r["error"]), r
    bad = dict(base, cfg=dict(mem["cfg"], orbital_config={"B": ["pz"]}))
    r = submit(client, adv, p["id"], "skfitter.suggest", bad)
    assert r["status"] == "refused" and "orbital" in str(r["error"])


def test_cancel_stops_a_running_suggestion(client, adv, monkeypatch):
    """SKFitter 1.1.4's workflow.suggest builds every candidate's model in one call; Cancel is seen at the next line
    SKFitter prints (its builds print), raised as SKFitter's Cancelled through its per-candidate guards: the job ends
    cancelled, without finishing the candidates."""
    from prayoga_server import jobs as JB
    from prayoga_server.products import skfitter as K
    p, mem, dft = open_example(client, adv, "hbn-valley")
    meta = dft["result"]["meta"]
    cfg = dict(mem["cfg"], orbital_config={"B": ["pz"], "N": ["pz"]}, n_bands_below=3, n_bands_above=2)
    seen = {"lines": 0, "calls": 0}
    real_suggest = K._J().suggest

    def counting_suggest(*a, **kw):                     # count SKFitter's lines; Cancel is pressed after the first
        log = kw["log"]

        def counted(line):
            seen["lines"] += 1
            log(line)
        return real_suggest(*a, **dict(kw, log=counted))
    monkeypatch.setattr(K._Engine, "suggest", staticmethod(counting_suggest), raising=False)
    orig_cancelled = JB.JobContext.cancelled

    def cancelled(self):
        seen["calls"] += 1
        return seen["lines"] >= 1 or orig_cancelled(self)
    monkeypatch.setattr(JB.JobContext, "cancelled", cancelled)
    job = submit(client, adv, p["id"], "skfitter.suggest",
                 {"dft": dft["result"]["dft"], "elements": meta["elements"], "cfg": cfg,
                  "opts": {"add_weight_at_fermi_bands": True, "fermi_weight": 10, "fermi_window": 1.0}})
    assert job["status"] == "cancelled", job
    assert seen["lines"] == 1 and job.get("result") in (None, {})     # stopped at SKFitter's first line
