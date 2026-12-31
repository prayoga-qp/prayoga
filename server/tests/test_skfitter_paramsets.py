# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""SKFitter starting values from parameter sets: the fit set-up's list and "apply", and the admin page (review,
import, edit, switch off, history, revert)."""
import base64
import os

import pytest

import test_skfitter_web as W
from test_skfitter_web import CFG, dft_job, fit_params, project, submit  # noqa: F401  (fixtures)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def skf(n=200, dr=0.02) -> bytes:
    import math
    lines = [f"{dr}, {n}", "0.0 -0.2 -0.5 0.0 0.3 0.3 0.3 0.0 2.0 2.0", "12.0, 19*0.0"]
    for i in range(1, n + 1):
        e = math.exp(-i * dr / 2)
        H = [0, 0, 0, 0, 0, 0.3 * e, -0.1 * e, 0, 0.25 * e, -0.3 * e]
        S = [0, 0, 0, 0, 0, -0.3 * e, 0.1 * e, 0, -0.25 * e, 0.3 * e]
        lines.append(" ".join(f"{x:.8e}" for x in H + S))
    return ("\n".join(lines) + "\nSpline\n").encode()


# -- the fit set-up ---------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not os.path.isfile(os.path.join(W.DATA, "vasprun.xml")), reason="no SKFitter sample data")
def test_start_values_for_graphene(client, alice, project, dft_job):  # noqa: F811
    import skfitter.workflow as J
    import skfitter.params as SP
    lst = client.get("/api/skfitter/paramsets?elements=C", headers=alice).json()
    ids = [s["id"] for s in lst]
    assert ids[:1] == ["dftb-3ob"] and "harrison" in ids and "nist" in ids
    cov = {s["id"]: s["coverage"] for s in lst}
    assert cov["dftb-mio"]["covered"] == ["C"] and cov["dftb-matsci"]["missing"] == []

    model = submit(client, alice, project, "skfitter.model", fit_params(dft_job)).json()
    assert model["status"] == "succeeded", model
    env = model["result"]["env"]
    assert env["symbols"] == ["C", "C"] and abs(env["d0"] - 1.42) < 0.02 and "e_orbit0_C_pz" in env["centres"]

    r = client.post("/api/skfitter/startvalues", headers=alice,
                    json={"model_job_id": model["id"], "set_id": "dftb-3ob"})
    assert r.status_code == 200, r.text
    sv = r.json()
    # one on-site energy: the shift puts it exactly on the DFT band centre
    assert sv["initial"]["e_orbit0_C_pz"] == pytest.approx(env["centres"]["e_orbit0_C_pz"], abs=1e-4)
    assert sv["alignment"] == "dft" and sv["source"]["v_C_pz-C_pz_ppp_0"] == "set"
    ps = SP.ParamSet(SP.bundled_sets()["dftb-3ob"])
    d0 = env["d0"]
    assert sv["initial"]["v_C_pz-C_pz_ppp_0"] == pytest.approx(ps.integral("C", "C", "ppp", round(d0, 3)), abs=1e-3)
    assert -4 < sv["initial"]["v_C_pz-C_pz_ppp_0"] < -2
    assert sv["citation"] and "CC BY-SA" in sv["licence"]

    # the desktop gets the same numbers from the same files
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        dft = J.prepare_project(tmp, "vasp", {"vasprun": os.path.join(W.DATA, "vasprun.xml"),
                                              "kpoints": os.path.join(W.DATA, "KPOINTS")}, lambda *a: None, lambda *a: None)
        fitter = J.build_fitter(CFG, tmp)
        direct = J.starting_values(fitter, CFG, SP.bundled_sets()["dftb-3ob"], dft)
    assert direct["initial"] == pytest.approx(sv["initial"])
    assert {k: list(v) for k, v in direct["bounds"].items()} == sv["bounds"]

    # and they are a usable start: the fit runs from them
    fit = submit(client, alice, project, "skfitter.fit", fit_params(dft_job, opts=W.OPTS, initial=sv["initial"],
                                                                     bounds=sv["bounds"], seed="graphene")).json()
    assert fit["status"] == "succeeded", fit

    # errors
    assert client.post("/api/skfitter/startvalues", headers=alice,
                       json={"model_job_id": model["id"], "set_id": "nope"}).status_code == 404
    assert client.post("/api/skfitter/startvalues", headers=alice,
                       json={"model_job_id": dft_job["id"], "set_id": "nist"}).status_code == 404


def test_start_values_need_a_model(client, alice, admin):
    assert client.post("/api/skfitter/startvalues", headers=alice,
                       json={"model_job_id": "nope", "set_id": "nist"}).status_code == 404
    assert client.get("/api/skfitter/paramsets", headers=alice).status_code == 200


# -- the admin page ---------------------------------------------------------------------------------------------------
def test_admin_only(client, alice):
    assert client.get("/api/admin/paramsets", headers=alice).status_code == 403
    assert client.post("/api/admin/paramsets/nist/import", headers=alice, json={"files": []}).status_code == 403


def test_review_and_preview(client, admin):
    lst = client.get("/api/admin/paramsets", headers=admin).json()
    assert {s["id"]: s["origin"] for s in lst}["dftb-matsci"] == "shipped"
    d = client.get("/api/admin/paramsets/dftb-matsci", headers=admin).json()
    assert "Ti-Ti" in d["pairs"] and d["onsite"]["Ti"]["d"] < 0 and d["history"] == []
    p = client.get("/api/admin/paramsets/dftb-matsci/preview?a=Ti&b=Ti&r=2.9", headers=admin).json()
    rows = {x["integral"]: x for x in p["integrals"]}
    assert rows["dds"]["H"] < 0 and rows["dds"]["S"] is not None
    assert p["onsite"]["Ti"]["d"] == pytest.approx(d["onsite"]["Ti"]["d"])
    h = client.get("/api/admin/paramsets/harrison", headers=admin).json()
    assert h["harrison"]["eta"]["sss"] == -1.32 and h["configurations"]["Fe"] == "[Ar] 3d^6 4s^2"
    assert client.get("/api/admin/paramsets/harrison/preview?a=Si&b=Si&r=0.1", headers=admin).status_code == 422
    assert client.get("/api/admin/paramsets/nope", headers=admin).status_code == 404


def test_edit_switch_off_history_and_revert(client, admin, alice):
    r = client.patch("/api/admin/paramsets/nist", headers=admin,
                     json={"onsite": {"Si": {"s": -9.5}}, "notes": "checked by the admin"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["onsite"]["Si"]["s"] == -9.5 and d["origin"] == "shipped" and d["modified"] is True
    assert d["updated_by"] == "admin@example.org"
    assert client.patch("/api/admin/paramsets/nist", headers=admin,
                        json={"onsite": {"Si": {"q": 1}}}).status_code == 422

    # switched off: gone from the fit set-up's list
    client.patch("/api/admin/paramsets/nist", headers=admin, json={"enabled": False})
    assert "nist" not in [s["id"] for s in client.get("/api/skfitter/paramsets", headers=alice).json()]
    d = client.get("/api/admin/paramsets/nist", headers=admin).json()
    assert len(d["history"]) == 1                                  # the first edited version
    v = d["history"][0]["version"]

    # restore that version (switched on again, Si s still edited)
    d = client.post("/api/admin/paramsets/nist/restore", headers=admin, json={"version": v}).json()
    assert d["enabled"] is True and d["onsite"]["Si"]["s"] == -9.5
    assert client.post("/api/admin/paramsets/nist/restore", headers=admin, json={"version": "../x"}).status_code == 422

    # back to the shipped version
    d = client.post("/api/admin/paramsets/nist/revert", headers=admin).json()
    assert d["modified"] is False and d["onsite"]["Si"]["s"] != -9.5

    log = client.get("/api/admin/audit", headers=admin).json()
    actions = [e["action"] for e in (log["items"] if isinstance(log, dict) else log)]
    assert "admin.paramset_updated" in actions and "admin.paramset_reverted" in actions


def test_new_set_import_and_remove(client, admin, alice):
    assert client.post("/api/admin/paramsets", headers=admin,
                       json={"id": "Bad id", "kind": "dftb", "name": "x"}).status_code == 422
    assert client.post("/api/admin/paramsets", headers=admin,
                       json={"id": "nist", "kind": "nist", "name": "x"}).status_code == 409
    d = client.post("/api/admin/paramsets", headers=admin,
                    json={"id": "my-skf", "kind": "dftb", "name": "My SKF files"}).json()
    assert d["origin"] == "admin" and d["elements"] == []
    r = client.post("/api/admin/paramsets/my-skf/import", headers=admin,
                    json={"files": [{"name": "C-C.skf", "data": b64(skf())}]})
    assert r.status_code == 200, r.text
    assert r.json()["pairs"] == ["C-C"] and r.json()["elements"] == ["C"]
    bad = client.post("/api/admin/paramsets/my-skf/import", headers=admin,
                      json={"files": [{"name": "C-C.skf", "data": b64(b"hello\n")}]})
    assert bad.status_code == 422 and "C-C.skf" in bad.json()["detail"]
    assert client.post("/api/admin/paramsets/my-skf/import", headers=admin,
                       json={"files": [{"name": "x", "data": "***"}]}).status_code == 422
    assert "my-skf" in [s["id"] for s in client.get("/api/skfitter/paramsets", headers=alice).json()]

    # Harrison: the r_d table enables the d couplings
    r = client.post("/api/admin/paramsets/harrison/import", headers=admin,
                    json={"files": [{"name": "rd.csv", "data": b64(b"element,r_d\nTi,1.08\n")}]})
    assert r.status_code == 200 and r.json()["harrison"]["rd"] == {"Ti": 1.08}
    p = client.get("/api/admin/paramsets/harrison/preview?a=Ti&b=Ti&r=2.9", headers=admin).json()
    assert any(x["integral"] == "dds" for x in p["integrals"])

    # an added set is removed by "revert"
    assert client.post("/api/admin/paramsets/my-skf/revert", headers=admin).json() == {"id": "my-skf", "removed": True}
    assert client.get("/api/admin/paramsets/my-skf", headers=admin).status_code == 404

    # a copy of another set
    d = client.post("/api/admin/paramsets", headers=admin,
                    json={"id": "mio-copy", "kind": "dftb", "name": "mio (mine)", "copy_of": "dftb-mio"}).json()
    assert "C-H" in d["pairs"]
    assert client.post("/api/admin/paramsets", headers=admin, json={"id": "x-2", "kind": "nist", "name": "x",
                       "copy_of": "dftb-mio"}).status_code == 422
